import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, TypeVar

from app.agents.state import TravelState
from app.core.config import Settings
from app.core.logging import current_request_id
from app.i18n.messages import message
from app.integrations.base import ProviderBundle, provider_sources
from app.rag.retriever import DestinationKnowledgeRetriever, RetrievalResult
from app.schemas.common import DataSource, DataSourceReason
from app.schemas.transport import RouteLeg
from app.schemas.trip import DestinationTip, canonical_place_name_for_comparison

logger = logging.getLogger(__name__)
T = TypeVar("T")


def _mark_missing_route_data(sources: list[DataSource], legs: list[RouteLeg]) -> list[DataSource]:
    if legs and all(leg.duration_minutes is not None for leg in legs):
        return sources
    return [
        source.model_copy(update={"status": "degraded", "reason": "provider_error"})
        if source.name in {"osrm", "osrm+fuel_formula"} else source
        for source in sources
    ]


def build_research_node(
    provider_factory: Callable[[datetime], ProviderBundle],
    *,
    settings: Settings,
    rag_retriever: DestinationKnowledgeRetriever | None = None,
) -> Any:
    async def research_node(state: TravelState) -> dict[str, Any]:
        requirements = state["requirements"]
        fetched_at = state["fetched_at"]
        if requirements is None or fetched_at is None:
            raise ValueError("Research requires validated requirements and fetched_at")
        providers = provider_factory(fetched_at)
        timed_out: set[str] = set()
        timeout_seconds = min(15.0, settings.graph_timeout_seconds / 8)

        async def bounded(source: str, operation: Awaitable[list[T]]) -> list[T]:
            try:
                async with asyncio.timeout(timeout_seconds):
                    return await operation
            except TimeoutError:
                timed_out.add(source)
                return []

        def mark_timeouts(sources: list[DataSource]) -> list[DataSource]:
            return [
                source.model_copy(update={"status": "degraded", "reason": "timeout"})
                if source.name in timed_out else source
                for source in sources
            ]

        maps = bounded(providers.maps_source_name, providers.maps.route_legs(requirements))
        if state.get("response_focus") is not None:
            route_legs = await maps
            previous = state["previous_trip"]
            sources = [
                source for source in provider_sources(providers, fetched_at)
                if source.name == providers.maps_source_name
            ]
            return {
                "route_options": route_legs,
                "attractions": previous.attractions if previous else [],
                "destination_knowledge": previous.destination_tips if previous else [],
                "provider_sources": mark_timeouts(_mark_missing_route_data(sources, route_legs)),
            }
        route_legs, transport, hotels, attractions, rag_results = await asyncio.gather(
            maps,
            bounded(
                "osrm+fuel_formula" if providers.maps_source_name == "osrm" else "stub_transport",
                providers.transport.options(requirements),
            ),
            bounded("stub_hotels", providers.hotels.options(requirements)),
            bounded(providers.places_source_name, providers.places.attractions(requirements)),
            bounded("rag", _retrieve_destination_knowledge(
                settings=settings,
                retriever=rag_retriever,
                origin=requirements.origin,
                destinations=requirements.destinations,
            )),
        )
        raw_provider_warnings = list(
            getattr(providers.places, "degradation_warnings", ())
        )
        provider_warning_keys = {
            "Attraction research is temporarily limited by the Tavily daily budget.": (
                "notice.attraction_search_quota"
            ),
            "Attraction extraction is temporarily limited by the Groq daily budget.": (
                "notice.attraction_extraction_quota"
            ),
        }
        provider_warnings = [
            message(key, requirements.language)
            if (key := provider_warning_keys.get(warning)) is not None
            else warning
            for warning in raw_provider_warnings
        ]
        sources = _mark_missing_route_data(
            provider_sources(providers, fetched_at, attractions=attractions), route_legs,
        )
        destination_tips: list[DestinationTip] = []
        rag_queries = 0
        if settings.rag_enabled:
            rag_queries = len(rag_results)
            rag_degraded = rag_retriever is None
            rag_reason: DataSourceReason = (
                "not_enabled" if rag_retriever is None else "ok"
            )
            updated_dates = []
            for result in rag_results:
                rag_degraded = rag_degraded or result.degraded
                if (
                    result.reason not in {"ok", "no_document_for_destination"}
                    or rag_reason == "ok"
                    and result.reason == "no_document_for_destination"
                ):
                    rag_reason = result.reason
                for item in result.items[: settings.rag_top_k]:
                    tip = item.to_tip()
                    destination_tips.append(tip)
                    updated_dates.append(tip.updated_at)
            sources.append(
                DataSource(
                    name="rag",
                    price_type="unknown",
                    fetched_at=fetched_at,
                    updated_at=max(updated_dates) if updated_dates else None,
                    status="degraded" if rag_degraded else "ok",
                    reason=rag_reason,
                )
            )
        external_call_counts = dict(state["external_call_counts"])
        external_call_counts["rag_queries"] = rag_queries
        logger.info(
            "Trip external call counts",
            extra={
                "request_id": current_request_id(),
                "rag_queries": rag_queries,
            },
        )
        return {
            "route_options": route_legs,
            "transport_options": transport,
            "hotels": hotels,
            "attractions": attractions,
            "destination_knowledge": destination_tips,
            "external_call_counts": external_call_counts,
            "provider_sources": mark_timeouts(sources),
            "warnings": list(dict.fromkeys([*state["warnings"], *provider_warnings])),
        }

    return research_node


async def _retrieve_destination_knowledge(
    *,
    settings: Settings,
    retriever: DestinationKnowledgeRetriever | None,
    origin: str | None,
    destinations: list[str],
) -> list[RetrievalResult]:
    if not settings.rag_enabled or retriever is None:
        return []
    canonical_origin = (
        canonical_place_name_for_comparison(origin).casefold() if origin else None
    )
    unique_destinations = list(
        dict.fromkeys(
            canonical
            for destination in destinations
            if (canonical := canonical_place_name_for_comparison(destination))
            and canonical.casefold() != canonical_origin
        )
    )
    return list(
        await asyncio.gather(
            *(retriever.retrieve(destination) for destination in unique_destinations)
        )
    )

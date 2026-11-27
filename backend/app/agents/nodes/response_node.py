import asyncio
from typing import Any

from app.agents.state import TravelState
from app.core.config import Settings
from app.core.security import utc_now
from app.i18n.messages import (
    NOTICE_DEFINITIONS,
    Language,
    NoticeCode,
    message,
    notice_code_for_message,
)
from app.schemas.budget import empty_budget
from app.schemas.trip import (
    ModeComparison,
    Notice,
    TravelMode,
    TripFocusKind,
    TripRequirements,
    TripResponse,
    TripResponseFocus,
    TripStatus,
)
from app.services.booking_service import BookingService
from app.services.connecting_routes import build_connecting_routes
from app.services.price_engine import PriceEngine


def _notice(code: NoticeCode, language: Language, **params: object) -> Notice:
    severity, key = NOTICE_DEFINITIONS[code]
    return Notice(
        code=code,
        severity=severity,
        message=message(key, language, **params),
    )


def _notice_for_text(text: str, language: Language) -> Notice:
    code = notice_code_for_message(text, language) or "planning_caveat"
    severity, key = NOTICE_DEFINITIONS[code]
    return Notice(
        code=code,
        severity=severity,
        message=text if code != "planning_caveat" else message(key, language),
    )


def _followup_focus(
    kind: TripFocusKind | None,
    requirements: TripRequirements,
    comparisons: list[ModeComparison],
) -> TripResponseFocus | None:
    if kind is None:
        return None
    if kind == "mode":
        return TripResponseFocus(kind=kind, modes=requirements.preferred_modes)
    within_budget: list[TravelMode] = []
    possible: list[TravelMode] = []
    cap = requirements.budget
    if cap is not None:
        for comparison in comparisons:
            if requirements.preferred_modes and comparison.mode not in requirements.preferred_modes:
                continue
            if comparison.meets_deadline_estimate is False:
                continue
            quote = comparison.total_price
            low = quote.amount if quote.amount is not None else quote.amount_min
            high = quote.amount if quote.amount is not None else quote.amount_max
            if low is None or high is None:
                continue
            if high <= cap:
                within_budget.append(comparison.mode)
            elif low <= cap:
                possible.append(comparison.mode)
    return TripResponseFocus(kind=kind, modes=within_budget or possible)


def build_response_node(settings: Settings, *, price_engine: PriceEngine | None = None) -> Any:
    booking_service = BookingService(settings)

    async def response_node(state: TravelState) -> dict[str, Any]:
        requirements = state["requirements"]
        if requirements is None:
            raise ValueError("Response requires trip requirements")
        language = requirements.language
        notices = list(state["notices"])
        known_messages = {item.message for item in notices}
        for detail in [*state["validation_errors"], *state["warnings"]]:
            if detail not in known_messages:
                item = _notice_for_text(detail, language)
                notices.append(item)
                known_messages.add(item.message)
        if state["validation_errors"]:
            if not any(item.code == "infeasible" for item in notices):
                notices.append(_notice("infeasible", language))
            notices.append(_notice("other_travel_option", language))

        data_sources = [
            source.model_copy(
                update={"reason_text": message(f"data_source.reason.{source.reason}", language)}
            )
            for source in state["provider_sources"]
        ]
        status: TripStatus = "failed" if state["status"] == "failed" else "completed"
        connections = await build_connecting_routes(
            requirements, state["route_options"],
            fetched_at=state["fetched_at"] or utc_now(),
            geocode=price_engine.geocode if price_engine is not None else None,
            transport_options=state["transport_options"],
        )
        if price_engine is not None:
            alternatives = [item for route in connections for item in [*route.trains, *route.flights]]
            segments = [segment for item in alternatives for segment in item.segments]
            if segments:
                try:
                    async with asyncio.timeout(min(8, settings.graph_timeout_seconds / 4)):
                        enriched = await price_engine.enrich_connection_segments(
                            trip_id=state["trip_id"], requirements=requirements, segments=segments
                        )
                except TimeoutError:
                    pass  # Hub and road alternatives still work without provider enrichment.
                else:
                    results = iter(enriched)
                    for alternative in alternatives:
                        alternative.segments = [next(results) for _ in alternative.segments]
        response = TripResponse(
            trip_id=state["trip_id"],
            status=status,
            requirements=requirements,
            response_focus=_followup_focus(
                state.get("response_focus"), requirements, state["mode_comparison"]
            ),
            trip_type=requirements.trip_type,
            trip_type_reason=requirements.trip_type_reason,
            language=language,
            feasible=state["feasible"],
            notices=list(dict.fromkeys(notices)),
            warnings=list(dict.fromkeys(item.message for item in notices)),
            assumptions=state["assumptions"],
            suggested_followups=state["suggested_followups"],
            route_legs=state["route_options"],
            transport_options=state["transport_options"],
            connecting_routes=connections,
            hotels=state["hotels"],
            attractions=state["attractions"],
            itinerary_days=state["itinerary"],
            budget=state["budget_breakdown"] or empty_budget(),
            data_sources=data_sources,
            destination_tips=state["destination_knowledge"],
            booking_links=booking_service.build(
                requirements,
                state["route_options"],
                state["hotels"],
            ),
            mode_comparison=state["mode_comparison"],
            weather=state["weather"],
        )
        return {
            "status": response.status,
            "warnings": response.warnings,
            "notices": response.notices,
            "final_response": response,
        }

    return response_node

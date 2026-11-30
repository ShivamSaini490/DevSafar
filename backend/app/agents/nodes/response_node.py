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
    TripFocusKind,
    TripRequirements,
    TripResponse,
    TripResponseFocus,
    TripStatus,
)
from app.services.booking_service import BookingService
from app.services.budget_service import BudgetService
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
    modes = [
        row.mode for row in comparisons
        if row.budget_fit is not None
        and row.budget_fit.trip in {"within_budget", "possibly_within_budget"}
        and row.meets_deadline_estimate is not False
        and (not requirements.preferred_modes or row.mode in requirements.preferred_modes)
    ]
    return TripResponseFocus(kind=kind, modes=modes)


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
        focus_kind = state.get("response_focus")
        previous = state["previous_trip"]
        if focus_kind is None:
            connections = await build_connecting_routes(
                requirements, state["route_options"],
                fetched_at=state["fetched_at"] or utc_now(),
                geocode=price_engine.geocode if price_engine is not None else None,
                transport_options=state["transport_options"],
            )
        elif previous is not None and requirements.start_date == previous.requirements.start_date and (
            requirements.end_date == previous.requirements.end_date
        ):
            connections = previous.connecting_routes
        else:
            connections = []
        if focus_kind is None and price_engine is not None:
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
        comparisons = state["mode_comparison"]
        if requirements.budget is not None:
            comparisons = BudgetService.compare_modes(comparisons, requirements.budget)
        response = TripResponse(
            trip_id=state["trip_id"],
            status=status,
            requirements=requirements,
            response_focus=_followup_focus(focus_kind, requirements, comparisons),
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
            mode_comparison=comparisons,
            weather=state["weather"],
        )
        return {
            "status": response.status,
            "warnings": response.warnings,
            "notices": response.notices,
            "final_response": response,
        }

    return response_node

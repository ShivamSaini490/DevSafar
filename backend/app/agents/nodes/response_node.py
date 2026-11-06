from typing import Any

from app.agents.state import TravelState
from app.core.config import Settings
from app.i18n.messages import (
    NOTICE_DEFINITIONS,
    Language,
    NoticeCode,
    message,
    notice_code_for_message,
)
from app.schemas.budget import empty_budget
from app.schemas.trip import Notice, TripResponse, TripStatus
from app.services.booking_service import BookingService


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


def build_response_node(settings: Settings) -> Any:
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
                update={
                    "reason_text": message(
                        f"data_source.reason.{source.reason}", language
                    )
                }
            )
            for source in state["provider_sources"]
        ]
        status: TripStatus = "failed" if state["status"] == "failed" else "completed"
        response = TripResponse(
            trip_id=state["trip_id"],
            status=status,
            requirements=requirements,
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
        )
        return {
            "status": response.status,
            "warnings": response.warnings,
            "notices": response.notices,
            "final_response": response,
        }

    return response_node

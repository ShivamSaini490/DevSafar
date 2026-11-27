from decimal import Decimal
from typing import Any

from app.agents.state import TravelState
from app.i18n.messages import NOTICE_DEFINITIONS, Language, NoticeCode, message
from app.schemas.trip import Notice
from app.services.itinerary_service import ItineraryService
from app.services.route_service import ordered_route_stops
from app.utils.datetime_utils import INDIA_TIME_ZONE


def _notice(code: NoticeCode, language: Language, **params: object) -> Notice:
    severity, key = NOTICE_DEFINITIONS[code]
    return Notice(
        code=code,
        severity=severity,
        message=message(key, language, **params),
    )


def _has_verified_durations(state: TravelState) -> bool:
    legs = state["route_options"]
    requirements = state["requirements"]
    if not legs or requirements is None:
        return False
    stops = ordered_route_stops(requirements)
    if [(leg.origin, leg.destination) for leg in legs] != list(zip(stops, stops[1:], strict=False)):
        return False
    previous_arrival = None
    for leg in legs:
        departure, arrival = leg.departure_at, leg.arrival_at
        if (
            leg.mode != "road"
            or (leg.duration_source or "").casefold() != "osrm"
            or not leg.duration_minutes
            or departure is None
            or arrival is None
            or departure.utcoffset() is None
            or arrival.utcoffset() is None
            or departure >= arrival
            or (previous_arrival is not None and departure < previous_arrival)
        ):
            return False
        previous_arrival = arrival
    return True


async def validation_node(state: TravelState) -> dict[str, Any]:
    requirements = state["requirements"]
    budget = state["budget_breakdown"]
    if requirements is None or budget is None:
        raise ValueError("Validation requires a planned trip")
    errors: list[str] = []
    warnings = list(state["warnings"])
    notices = list(state["notices"])
    language = requirements.language
    if (
        requirements.start_date is not None
        and requirements.end_date is not None
        and requirements.end_date < requirements.start_date
    ):
        deadline_notice = _notice("infeasible", language)
        errors.append(deadline_notice.message)
        notices.append(deadline_notice)

    matches_requested_mode = not requirements.preferred_modes or all(
        leg.mode in requirements.preferred_modes for leg in state["route_options"]
    )
    return_arrival = (
        ItineraryService.planned_return_at(requirements, state["route_options"])
        if matches_requested_mode else None
    )
    if (
        return_arrival is not None
        and requirements.return_deadline is not None
        and return_arrival > requirements.return_deadline
    ):
        deadline_notice = _notice("deadline_missed", language)
        errors.append(deadline_notice.message)
        notices.append(deadline_notice)
    feasibility_subtotal = sum(
        (
            category.amount if category.amount is not None else category.amount_min or Decimal("0")
            for category in budget.categories
            if not category.name.casefold().startswith("attractions")
        ),
        start=Decimal("0"),
    )
    if requirements.budget is not None and feasibility_subtotal > requirements.budget:
        budget_notice = _notice("budget_exceeded", language)
        errors.append(budget_notice.message)
        notices.append(budget_notice)

    all_prices = [
        *(leg.price for leg in state["route_options"]),
        *(option.price for option in state["transport_options"]),
        *(hotel.nightly_price for hotel in state["hotels"]),
        *(hotel.total_price for hotel in state["hotels"]),
        *(place.entry_fee for place in state["attractions"]),
    ]
    if any(price.price_type == "unknown" for price in all_prices):
        unknown_notice = _notice("unknown_prices", language)
        warnings.append(unknown_notice.message)
        notices.append(unknown_notice)
    if any(
        price.price_type == "live_quote" and price.source.startswith("stub") for price in all_prices
    ):
        invalid_notice = _notice("provider_data_invalid", language)
        errors.append(invalid_notice.message)
        notices.append(invalid_notice)

    verified_durations = matches_requested_mode and _has_verified_durations(state)
    if errors:
        feasible: bool | None = False
    elif requirements.return_deadline is None:
        departure = state["route_options"][0].departure_at if verified_durations else None
        budget_supported = requirements.budget is None or (
            not budget.unknown_categories and not budget.omitted_categories
            and budget.estimated_total_max is not None
            and budget.estimated_total_max <= requirements.budget
        )
        feasible = True if (
            requirements.trip_type == "one_way"
            and departure is not None
            and departure.astimezone(INDIA_TIME_ZONE).date() == requirements.start_date
            and budget_supported
        ) else None
        if requirements.trip_type == "round_trip":
            no_deadline = _notice("no_return_deadline", language)
            warnings.append(no_deadline.message)
            notices.append(no_deadline)
        if not verified_durations:
            rough_notice = _notice("rough_estimate", language)
            warnings.append(rough_notice.message)
            notices.append(rough_notice)
    elif verified_durations and (
        return_arrival is not None and return_arrival <= requirements.return_deadline
    ):
        feasible = True
    else:
        feasible = None
        if not verified_durations:
            rough_notice = _notice("rough_estimate", language)
            warnings.append(rough_notice.message)
            notices.append(rough_notice)
    return {
        "validation_errors": list(dict.fromkeys(errors)),
        "feasible": feasible,
        "warnings": list(dict.fromkeys(warnings)),
        "notices": list(dict.fromkeys(notices)),
    }

from collections.abc import Awaitable, Callable
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.agents.state import TravelState
from app.core.config import Settings
from app.i18n.messages import Language, message
from app.integrations.base import ProviderBundle, StubMapsProvider
from app.schemas.budget import empty_budget
from app.schemas.common import PriceQuote
from app.schemas.transport import RouteLeg, TransportOption
from app.schemas.trip import TripResponse
from app.services.booking_service import BookingService
from app.services.fare_estimator import FareEstimator
from app.services.price_engine import PriceEngine
from app.utils.datetime_utils import as_india_time


def _amount(value: Decimal) -> str:
    return f"₹{value:,.0f}" if value == value.to_integral_value() else f"₹{value:,.2f}"


def _price(quote: PriceQuote, language: Language) -> str:
    if quote.price_type == "unknown":
        return quote.note or message("lookup.unavailable", language)
    if quote.amount_min is not None and quote.amount_max is not None:
        amount = _amount(quote.amount_min)
        if quote.amount_min != quote.amount_max:
            amount += f"–{_amount(quote.amount_max)}"
    elif quote.amount is not None:
        amount = _amount(quote.amount)
    else:
        return message("lookup.unavailable", language)
    status_key = (
        "lookup.search_result" if quote.price_type == "live_quote"
        else "lookup.previous" if quote.status in {"previous", "stale_snapshot"}
        else "lookup.estimate"
    )
    status = message(status_key, language)
    return f"{amount} ({quote.price_unit}, {status}, {quote.provider}, {quote.observed_at:%d %b %Y})"


def _transport_line(row: TransportOption, language: Language) -> str:
    date_text = f" · {row.travel_date:%d %b %Y}" if row.travel_date is not None else ""
    service = row.train_name or row.airline or row.operator
    service_text = f" · {service}" if service else ""
    timing = ""
    if row.time_source == "search_result" and row.departure_at and row.arrival_at:
        departure, arrival = as_india_time(row.departure_at), as_india_time(row.arrival_at)
        timing = f" · {departure:%d %b %H:%M}–{arrival:%d %b %H:%M} IST"
    return (
        f"{row.mode.title()} · {row.origin} → {row.destination}{date_text}{service_text}{timing}\n"
        f"{_price(row.price, language)}"
    )


def build_lookup_node(
    provider_factory: Callable[[datetime], ProviderBundle], *, settings: Settings,
    price_engine: PriceEngine | None,
) -> Callable[[TravelState], Awaitable[dict[str, Any]]]:
    booking_service = BookingService(settings)

    async def lookup_node(state: TravelState) -> dict[str, Any]:
        requirements, fetched_at = state["requirements"], state["fetched_at"]
        if requirements is None or fetched_at is None:
            raise ValueError("Lookup requires validated inputs and fetched_at")
        language = requirements.language
        kind = state["lookup_kind"]
        lines: list[str] = []
        route_legs: list[RouteLeg] = []
        if kind == "transport":
            maps = (
                provider_factory(fetched_at).maps
                if not requirements.preferred_modes or "road" in requirements.preferred_modes
                else StubMapsProvider(fetched_at)
            )
            legs = await maps.route_legs(requirements)
            rows = FareEstimator(settings).estimate_transport_lookup(
                requirements, legs, fetched_at=fetched_at,
            )
            if price_engine is not None:
                rows = await price_engine.lookup_transport(
                    trip_id=state["trip_id"], requirements=requirements, options=rows,
                )
            lines = [_transport_line(row, language) for row in rows]
            route_legs = [
                RouteLeg(
                    origin=row.origin, destination=row.destination, mode=row.mode,
                    travel_date=row.travel_date, price=row.price,
                )
                for row in rows
            ]
        elif kind == "hotels":
            hotels = FareEstimator(settings).estimate_hotel_lookup(requirements, fetched_at=fetched_at)
            if price_engine is not None:
                hotels = await price_engine.lookup_hotels(
                    trip_id=state["trip_id"], requirements=requirements, formulas=hotels,
                )
            lines = [
                f"{hotel.name} · {hotel.check_in:%d %b}–{hotel.check_out:%d %b}\n"
                f"{_price(hotel.total_price, language)}" for hotel in hotels
            ]
        elif kind == "weather" and price_engine is not None:
            forecasts = await price_engine.lookup_weather(requirements)
            for forecast in forecasts:
                details = forecast.note or forecast.summary
                if forecast.status != "unavailable":
                    details = f"{forecast.summary} ({forecast.source}, {forecast.observed_at:%d %b %Y})"
                    if forecast.note:
                        details += f". {forecast.note}"
                lines.append(f"{forecast.destination} · {forecast.date:%d %b %Y}\n{details}")
        elif kind == "attractions":
            attractions = await provider_factory(fetched_at).places.attractions(requirements)
            lines = [
                f"{item.name} · {item.destination}\n{item.description}"
                + (f" · {_price(item.entry_fee, language)}" if item.entry_fee.price_type != "unknown" else "")
                for item in attractions if item.source_url is not None
            ]

        caveat = ""
        if lines:
            content = "\n\n".join(lines)
            if kind in {"transport", "hotels"}:
                caveat = f"\n\n{message('lookup.booking_caveat', language)}"
        else:
            content = message(f"lookup.empty.{kind}", language)
        limit = 1200 - len(caveat)
        if len(content) > limit:
            content = content[:limit - 1].rstrip() + "…"
        response = TripResponse(
            trip_id=state["trip_id"], status="completed", requirements=requirements,
            assistant_reply=content + caveat,
            language=language, feasible=None, budget=empty_budget(),
            route_legs=route_legs,
            booking_links=booking_service.build(requirements, route_legs, [], focused_transport=True)
            if route_legs else [],
        )
        return {"final_response": response}

    return lookup_node

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.maps_provider import GeoPoint
from app.integrations.railradar_trains import TrainCandidate, TrainProviderResult
from app.integrations.serpapi_flights import FlightProviderResult
from app.schemas.common import PriceQuote
from app.schemas.transport import ConnectingRoutes, RouteLeg, TransportOption
from app.schemas.trip import TripRequirements
from app.services.connecting_routes import Geocoder, build_connecting_routes
from app.services.price_engine import PriceEngine

DAY = date(2026, 11, 28)
NOW = datetime(2026, 11, 27, tzinfo=UTC)


async def _routes(
    destination: str, *, geocode: Geocoder | None = None,
    transport_options: list[TransportOption] | None = None,
) -> list[ConnectingRoutes]:
    requirements = TripRequirements(origin="Hyderabad", destinations=[destination], start_date=DAY)
    leg = RouteLeg(
        origin="Hyderabad", destination=destination, travel_date=DAY,
        price=PriceQuote(price_type="unknown", source="test", fetched_at=NOW),
    )
    return await build_connecting_routes(
        requirements, [leg], fetched_at=NOW, geocode=geocode, transport_options=transport_options,
    )


@pytest.mark.asyncio
async def test_mathura_flights_are_ranked_and_connect_to_local_rail() -> None:
    route, = await _routes("Mathura (UP)")
    assert route.local_airport_code is None
    assert route.local_station_code == "MTJ"
    assert [item.hub_code for item in route.flights] == ["AGR", "DXN", "DEL"]
    assert [item.distance_to_destination_km for item in route.flights] == sorted(
        item.distance_to_destination_km for item in route.flights
    )
    assert not route.trains
    for item in route.flights:
        assert [segment.mode for segment in item.segments] == ["flight", "road", "train"]
        assert item.segments[-1].destination == "Mathura"
        assert item.road_fallback.destination == "Mathura (UP)"
        assert all(segment.price.price_type == "unknown" for segment in item.segments)


@pytest.mark.asyncio
async def test_unmapped_destination_uses_nearby_station_and_last_mile() -> None:
    async def geocode(place: str) -> GeoPoint:
        assert place == "Test destination"
        return GeoPoint(lat=Decimal("27.55"), lon=Decimal("77.58"))

    route, = await _routes("Test destination", geocode=geocode)
    assert route.local_station_code is None
    assert len(route.trains) == len(route.flights) == 3
    assert all(item.segments[-1].destination == "Test destination" for item in route.trains)
    assert all(item.segments[-1].mode == "road" for item in route.flights + route.trains)


@pytest.mark.asyncio
async def test_local_hubs_keep_existing_direct_modes_and_unknown_city_stays_unknown() -> None:
    assert await _routes("Delhi") == []
    route, = await _routes("Unmapped destination")
    assert route.local_station_code is None and route.local_airport_code is None
    assert not route.flights and not route.trains


@pytest.mark.asyncio
@pytest.mark.parametrize("destination", ["Goverdhan", "Govardhan (UP)"])
async def test_goverdhan_has_rail_fallback_until_direct_service_is_found(destination: str) -> None:
    direct = TransportOption(
        mode="train", origin="Hyderabad", destination=destination, travel_date=DAY,
        provider="test", availability="unavailable",
        price=PriceQuote(price_type="unknown", source="test", fetched_at=NOW),
    )
    route, = await _routes(destination, transport_options=[direct])
    assert route.local_station_code == "GDO"
    assert [item.hub_code for item in route.trains] == ["MTJ", "BTE"]
    for alternative in route.trains:
        train, last_mile = alternative.segments
        assert (train.mode, train.origin_hub_code) == ("train", "SC")
        assert train.destination_hub_code == alternative.hub_code
        assert (last_mile.mode, last_mile.destination) == ("road", destination)
    assert all(
        any(segment.destination_hub_code == "GDO" for segment in option.segments)
        for option in route.flights
    )

    verified = direct.model_copy(update={"availability": "unknown", "time_source": "search_result"})
    route, = await _routes(destination, transport_options=[verified])
    assert not route.trains


class FakeFlightProvider:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def search_one_way(self, **kwargs: object) -> FlightProviderResult:
        self.calls.append(kwargs)
        return FlightProviderResult(amount=Decimal("2000"), observed_at=NOW)


class FakeRailProvider:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def search_between(self, **kwargs: object) -> TrainProviderResult:
        self.calls.append(kwargs)
        return TrainProviderResult(
            observed_at=NOW,
            candidates=(TrainCandidate("12345", "Test express", None, 45, None, None, None),),
        )


@pytest.mark.asyncio
async def test_connection_enrichment_uses_hub_codes_and_preserves_segment_dates(
    app: FastAPI, client: AsyncClient, settings: Settings,
) -> None:
    configured = settings.model_copy(update={
        "serpapi_enabled": True,
        "google_serp_api_key": SecretStr("test-key"),
        "railradar_enabled": True,
        "rail_radar_api_key": SecretStr("test-key"),
    })
    flights, trains = FakeFlightProvider(), FakeRailProvider()
    engine = PriceEngine(
        configured, app.state.redis, app.state.db_session_factory,
        flights=flights, trains=trains, now_provider=lambda: NOW,  # type: ignore[arg-type]
    )
    route, = await _routes("Mathura")
    first = route.flights[0]
    segments = await engine.enrich_connection_segments(
        trip_id=uuid4(),
        requirements=TripRequirements(origin="Hyderabad", destinations=["Mathura"], start_date=NOW.date()),
        segments=[*first.segments, first.segments[0]],
    )
    assert len(flights.calls) == len(trains.calls) == 1
    assert flights.calls[0]["departure_id"] == "HYD"
    assert flights.calls[0]["arrival_id"] == "AGR"
    assert flights.calls[0]["outbound_date"] == DAY
    assert trains.calls[0] == {"source": "AGC", "destination": "MTJ", "journey_date": DAY}
    assert segments[0].price.price_type == "live_quote" and segments[0] == segments[3]
    assert segments[1].mode == "road" and segments[1].price.price_type == "unknown"
    assert segments[2].train_number == "12345"

import asyncio
import json
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import BaseModel, SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.core.logging import configure_logging
from app.integrations.apify_bus import (
    ApifyBusProvider,
    BusCandidate,
    BusProviderResult,
)
from app.integrations.base import ProviderFailure, SafeProviderHttpClient
from app.integrations.maps_provider import GeoPoint
from app.integrations.railradar_trains import RailRadarTrainsProvider, resolve_station_code
from app.integrations.weather import WeatherProvider, WeatherProviderResult
from app.models.price_history import PriceHistory
from app.schemas.common import PriceQuote
from app.schemas.transport import TransportOption
from app.schemas.trip import TripRequirements
from app.services.price_engine import (
    PriceEngine,
    PriceQuery,
    _stale_weather_from_cache,
    _weather_report_dates,
)


class _Ok(BaseModel):
    ok: bool


def _safe(
    client: httpx.AsyncClient,
    *,
    sleep: object | None = None,
    now: datetime = datetime(2026, 11, 6, tzinfo=UTC),
) -> SafeProviderHttpClient:
    kwargs = {}
    if sleep is not None:
        kwargs["sleep"] = sleep
    return SafeProviderHttpClient(
        client,
        timeout_seconds=1,
        max_retries=2,
        max_retry_wait_seconds=1,
        auth_circuit_minutes=10,
        now_provider=lambda: now,
        jitter=lambda: 0,
        **kwargs,  # type: ignore[arg-type]
    )


def _settings(settings: Settings, **updates: object) -> Settings:
    return settings.model_copy(update=updates)


@pytest.mark.asyncio
async def test_railradar_verified_between_contract_and_station_resolution(
    settings: Settings,
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.headers["Authorization"] == "Bearer rail-secret"
        assert request.url.path == "/v1/trains/between/SC/NDLS"
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "from": {"code": "SC"},
                    "to": {"code": "NDLS"},
                    "count": 1,
                    "trains": [
                        {
                            "train": {"number": "TEST1", "name": "Fixture Express", "type": "Express"},
                            "from": {"code": "SC", "departure": "06:00"},
                            "to": {"code": "NDLS", "arrival": "08:00"},
                            "distance": 100,
                            "duration": 120,
                        }
                    ],
                },
                "meta": {},
            },
        )

    configured = _settings(
        settings,
        railradar_enabled=True,
        rail_radar_api_key=SecretStr("rail-secret"),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await RailRadarTrainsProvider(configured, _safe(client)).search_between(
            source="SC", destination="NDLS", journey_date=date(2026, 11, 7)
        )
    assert calls == 1
    assert resolve_station_code("Secunderabad") == "SC"
    assert result.candidates[0].train_number == "TEST1"
    assert result.candidates[0].duration_minutes == 120


@pytest.mark.asyncio
async def test_railradar_valid_empty_is_not_a_failure(settings: Settings) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {"count": 0, "trains": []},
            },
        )

    configured = _settings(
        settings,
        railradar_enabled=True,
        rail_radar_api_key=SecretStr("rail-secret"),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await RailRadarTrainsProvider(configured, _safe(client)).search_between(
            source="SC", destination="NDLS", journey_date=date(2026, 11, 7)
        )
    assert result.empty


@pytest.mark.asyncio
async def test_apify_bus_contract_cheapest_null_fare_and_bearer_header(
    settings: Settings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer apify-secret"
        assert request.url.path.endswith(
            "/actors/maximedupre~redbus/run-sync-get-dataset-items"
        )
        assert json.loads(request.content)["market"] == "in"
        return httpx.Response(
            200,
            json=[
                {
                    "service": {"operator": "Fixture Bus", "busType": "AC Sleeper"},
                    "schedule": {"departureTime": "22:00", "arrivalTime": "06:00"},
                    "durationMinutes": 480,
                    "fare": {"amount": None, "currency": "INR"},
                },
                {
                    "service": {"operator": "Fixture Bus", "busType": "AC Sleeper"},
                    "schedule": {"departureTime": "22:00", "arrivalTime": "06:00"},
                    "durationMinutes": 480,
                    "fare": {"amount": "1299", "currency": "INR"},
                    "seatAvailability": {"status": "available", "count": 3},
                },
            ],
        )

    configured = _settings(
        settings,
        bus_provider_enabled=True,
        apify_api_key=SecretStr("apify-secret"),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await ApifyBusProvider(configured, _safe(client)).search(
            origin="Hyderabad", destination="Delhi", travel_date=date(2026, 11, 7)
        )
    assert result.candidates[0].amount == Decimal("1299.00")
    assert result.candidates[0].seat_count == 3
    assert all(item.amount != 0 for item in result.candidates)


@pytest.mark.asyncio
async def test_apify_nonempty_rows_without_valid_fare_are_schema_failure(
    settings: Settings,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "service": {},
                    "schedule": {},
                    "fare": {"amount": None, "currency": "INR"},
                }
            ],
        )

    configured = _settings(
        settings,
        bus_provider_enabled=True,
        apify_api_key=SecretStr("apify-secret"),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ProviderFailure, match="valid INR fares") as raised:
            await ApifyBusProvider(configured, _safe(client)).search(
                origin="A", destination="B", travel_date=date(2026, 11, 7)
            )
    assert raised.value.code == "schema_mismatch"


@pytest.mark.asyncio
async def test_weatherapi_and_open_meteo_contracts(settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.weatherapi.com":
            assert request.url.params["key"] == "weather-secret"
            is_history = request.url.path.endswith("/history.json")
            if is_history:
                assert request.url.params["dt"] == "2026-11-06"
            else:
                assert request.url.params["days"] == "4"
            result_date = "2026-11-06" if is_history else "2026-11-07"
            return httpx.Response(
                200,
                json={
                    "current": {
                        "last_updated_epoch": 1793923200,
                        "temp_c": 28,
                        "precip_mm": 0,
                        "condition": {"code": 1000},
                    },
                    "forecast": {
                        "forecastday": [
                            {
                                "date": result_date,
                                "day": {
                                    "maxtemp_c": 31,
                                    "mintemp_c": 20,
                                    "totalprecip_mm": 2,
                                    "daily_chance_of_rain": 40,
                                    "condition": {"code": 1183},
                                },
                            }
                        ]
                    },
                },
            )
        assert request.url.params["start_date"] == request.url.params["end_date"] == "2026-11-07"
        return httpx.Response(
            200,
            json={
                "daily": {
                    "time": ["2026-11-07"],
                    "temperature_2m_max": [30],
                    "temperature_2m_min": [19],
                    "precipitation_sum": [1.5],
                    "precipitation_probability_max": [35],
                    "weather_code": [61],
                }
            },
        )

    configured = _settings(
        settings,
        weather_enabled=True,
        weather_api_key=SecretStr("weather-secret"),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = WeatherProvider(configured, _safe(client), _safe(client))
        primary = await provider.weatherapi_forecast(
            destination="Delhi", travel_date=date(2026, 11, 7)
        )
        history = await provider.weatherapi_history(
            destination="Delhi", travel_date=date(2026, 11, 6)
        )
        fallback = await provider.open_meteo_forecast(
            latitude=Decimal("28.61"),
            longitude=Decimal("77.21"),
            travel_date=date(2026, 11, 7),
        )
    assert primary.condition_key == "rain"
    assert primary.current_temperature_c == Decimal("28")
    assert history.condition_key == "rain"
    assert history.current_temperature_c is None
    assert fallback.source == "Open-Meteo"
    assert fallback.attribution and "CC BY 4.0" in fallback.attribution


@pytest.mark.parametrize("trip_days", [1, 3, 7])
def test_weather_report_dates_cover_four_days_from_departure(trip_days: int) -> None:
    start = date(2026, 12, 30)
    trip = TripRequirements(
        destinations=["Delhi"], start_date=start, end_date=start + timedelta(days=trip_days - 1)
    )
    expected = [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]
    assert _weather_report_dates(trip) == expected
    assert _weather_report_dates(trip, respect_end_date=True) == expected[:trip_days]


def test_stale_snapshot_is_never_older_than_sixty_minutes() -> None:
    now = datetime(2026, 11, 6, 10, 0, tzinfo=UTC)
    payload = {
        "source": "WeatherAPI",
        "observed_at": (now - timedelta(minutes=60)).isoformat(),
        "condition_key": "clear",
        "temperature_c": "25",
        "precipitation_mm": "0",
    }
    accepted = _stale_weather_from_cache(
        payload,
        destination="Delhi",
        travel_date=now.date(),
        now=now,
        language="en",
    )
    payload["observed_at"] = (now - timedelta(minutes=61)).isoformat()
    rejected = _stale_weather_from_cache(
        payload,
        destination="Delhi",
        travel_date=now.date(),
        now=now,
        language="en",
    )
    assert accepted is not None and accepted.status == "stale_snapshot"
    assert rejected is None


def test_train_and_bus_history_contexts_do_not_cross_class_or_type() -> None:
    common = {
        "origin_code": "SC",
        "destination_code": "NDLS",
        "travel_date": date(2026, 11, 7),
        "passengers": 1,
        "nights": None,
        "price_unit": "one traveller one-way",
    }
    sleeper = PriceQuery(mode="train", cabin_or_class="TEST1|SL|GN", **common)
    third_ac = PriceQuery(mode="train", cabin_or_class="TEST1|3A|GN", **common)
    ac_bus = PriceQuery(mode="bus", cabin_or_class="ac sleeper", **common)
    seater = PriceQuery(mode="bus", cabin_or_class="seater", **common)
    assert sleeper.context() != third_ac.context()
    assert ac_bus.context() != seater.context()


@pytest.mark.asyncio
async def test_shared_http_401_no_retry_circuit_and_429_bounded_wait() -> None:
    auth_calls = 0

    def auth_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        auth_calls += 1
        return httpx.Response(401)

    async with httpx.AsyncClient(transport=httpx.MockTransport(auth_handler)) as client:
        safe = _safe(client)
        with pytest.raises(ProviderFailure) as first:
            await safe.get_json(provider="fixture", url="https://example.com", params={}, response_model=_Ok)
        with pytest.raises(ProviderFailure) as second:
            await safe.get_json(provider="fixture", url="https://example.com", params={}, response_model=_Ok)
    assert first.value.code == "auth_failed"
    assert second.value.code == "circuit_open"
    assert auth_calls == 1

    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(429, headers={"Retry-After": "99"}))
    ) as client:
        with pytest.raises(ProviderFailure) as raised:
            await _safe(client, sleep=fake_sleep).get_json(
                provider="quota", url="https://example.com", params={}, response_model=_Ok
            )
    assert raised.value.code == "quota"
    assert waits == [1]


@pytest.mark.asyncio
async def test_shared_http_timeout_retries_are_bounded_to_two() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("fixture timeout", request=request)

    async def no_sleep(_seconds: float) -> None:
        return None

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ProviderFailure) as raised:
            await _safe(client, sleep=no_sleep).get_json(
                provider="timeout", url="https://example.com", params={}, response_model=_Ok
            )
    assert raised.value.code == "timeout"
    assert calls == 3


def test_real_logging_pipeline_redacts_query_and_bearer_secrets(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging("INFO")
    caplog.set_level(logging.INFO)
    logging.getLogger("httpx").warning(
        "failed https://api.weatherapi.com/v1/forecast.json?key=weather-secret "
        "Authorization: Bearer apify-secret"
    )
    rendered = caplog.text
    assert "weather-secret" not in rendered
    assert "apify-secret" not in rendered
    assert "[REDACTED]" in rendered


class _FakeBuses:
    def __init__(self, result: BusProviderResult | ProviderFailure) -> None:
        self.result = result
        self.calls = 0

    async def search(self, **_kwargs: object) -> BusProviderResult:
        self.calls += 1
        if isinstance(self.result, ProviderFailure):
            raise self.result
        return self.result


def _bus_formula(now: datetime) -> TransportOption:
    return TransportOption(
        origin="Hyderabad",
        destination="Delhi",
        mode="bus",
        provider="distance_formula",
        duration_minutes_min=600,
        duration_minutes_max=900,
        price=PriceQuote(
            amount_min=Decimal("1000"),
            amount_max=Decimal("2000"),
            price_type="estimate",
            source="distance_formula",
            fetched_at=now,
            status="formula_estimate",
            provider="distance_formula",
            observed_at=now,
            price_unit="one traveller one-way",
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("persist_history", [True, False])
async def test_bus_engine_live_history_and_temporary_no_persistence(
    app: FastAPI,
    client: AsyncClient,
    settings: Settings,
    persist_history: bool,
) -> None:
    del client
    now = datetime(2026, 11, 6, 6, 0, tzinfo=UTC)
    provider = _FakeBuses(
        BusProviderResult(
            observed_at=now,
            candidates=(
                BusCandidate(
                    amount=Decimal("1299"),
                    operator="Fixture Bus",
                    service_name=None,
                    bus_type="AC Sleeper",
                    duration_minutes=600,
                    departure_time="20:00",
                    arrival_time="06:00",
                    seat_status=None,
                    seat_count=None,
                ),
            ),
        )
    )
    configured = _settings(
        settings,
        bus_provider_enabled=True,
        apify_api_key=SecretStr("fake"),
    )
    engine = PriceEngine(
        configured,
        app.state.redis,
        app.state.db_session_factory,
        buses=provider,  # type: ignore[arg-type]
        now_provider=lambda: now,
    )
    options, _tried, warnings = await engine._enrich_buses(
        trip_id=uuid4(),
        requirements=TripRequirements(
            origin="Hyderabad",
            destinations=["Delhi"],
            start_date=now.date(),
            travelers=1,
            return_to_origin=False,
        ),
        options=[_bus_formula(now)],
        persist_history=persist_history,
    )
    assert options[0].price.status == "live_search_result"
    assert options[0].price.amount == Decimal("1299")
    assert warnings
    async with app.state.db_session_factory() as session:
        row = await session.scalar(select(PriceHistory))
    assert (row is not None) is persist_history


@pytest.mark.asyncio
async def test_bus_engine_valid_empty_never_uses_formula(
    app: FastAPI,
    client: AsyncClient,
    settings: Settings,
) -> None:
    del client
    now = datetime(2026, 11, 6, 6, 0, tzinfo=UTC)
    provider = _FakeBuses(BusProviderResult(observed_at=now, candidates=()))
    configured = _settings(
        settings,
        bus_provider_enabled=True,
        apify_api_key=SecretStr("fake"),
    )
    engine = PriceEngine(
        configured,
        app.state.redis,
        app.state.db_session_factory,
        buses=provider,  # type: ignore[arg-type]
        now_provider=lambda: now,
    )
    options, tried, _warnings = await engine._enrich_buses(
        trip_id=uuid4(),
        requirements=TripRequirements(
            origin="Hyderabad",
            destinations=["Delhi"],
            start_date=now.date(),
            travelers=1,
        ),
        options=[_bus_formula(now)],
        persist_history=True,
    )
    assert options[0].price.status == "unavailable"
    assert options[0].price.amount is None
    assert "live_empty:no_results" in tried


@pytest.mark.asyncio
async def test_bus_monthly_budget_blocks_call_and_uses_formula(
    app: FastAPI,
    client: AsyncClient,
    settings: Settings,
) -> None:
    del client
    now = datetime(2026, 11, 6, 6, 0, tzinfo=UTC)
    provider = _FakeBuses(BusProviderResult(observed_at=now, candidates=()))
    configured = _settings(
        settings,
        bus_provider_enabled=True,
        apify_api_key=SecretStr("fake"),
        apify_monthly_run_budget=0,
    )
    engine = PriceEngine(
        configured,
        app.state.redis,
        app.state.db_session_factory,
        buses=provider,  # type: ignore[arg-type]
        now_provider=lambda: now,
    )
    options, tried, warnings = await engine._enrich_buses(
        trip_id=uuid4(),
        requirements=TripRequirements(
            origin="Hyderabad", destinations=["Delhi"], start_date=now.date()
        ),
        options=[_bus_formula(now)],
        persist_history=True,
    )
    assert provider.calls == 0
    assert options[0].price.status == "formula_estimate"
    assert "live_failed:quota" in tried
    assert warnings == ["Live fare search budget reached; showing previous or estimated values."]


class _FallbackWeather:
    def __init__(self) -> None:
        self.primary_requests: list[list[date]] = []
        self.fallback_requests: list[list[date]] = []

    async def weatherapi_forecasts(
        self, *, dates: list[date], **_kwargs: object,
    ) -> dict[date, WeatherProviderResult]:
        self.primary_requests.append(dates)
        raise ProviderFailure("timeout", "fixture timeout")

    async def open_meteo_forecasts(
        self, *, dates: list[date], **_kwargs: object,
    ) -> dict[date, WeatherProviderResult]:
        self.fallback_requests.append(dates)
        row = WeatherProviderResult(
            source="Open-Meteo",
            observed_at=datetime(2026, 11, 6, tzinfo=UTC),
            condition_key="clear",
            temperature_min_c=Decimal("20"),
            temperature_max_c=Decimal("30"),
            rain_chance_percent=10,
            precipitation_mm=Decimal("0"),
            attribution="Weather data by Open-Meteo.com (CC BY 4.0)",
        )
        return dict.fromkeys(dates, row)


@pytest.mark.asyncio
async def test_weather_engine_uses_trip_dates_with_open_meteo_fallback(
    app: FastAPI,
    client: AsyncClient,
    settings: Settings,
) -> None:
    del client
    now = datetime(2026, 11, 6, 19, tzinfo=UTC)  # Already November 7 in India.

    async def geocode(_destination: str) -> GeoPoint:
        return GeoPoint(lat=Decimal("28.61"), lon=Decimal("77.21"))

    configured = _settings(
        settings,
        weather_enabled=True,
        weather_api_key=SecretStr("fake"),
    )
    provider = _FallbackWeather()
    engine = PriceEngine(
        configured,
        app.state.redis,
        app.state.db_session_factory,
        weather=provider,  # type: ignore[arg-type]
        geocode=geocode,
        now_provider=lambda: now,
    )
    trip_dates = [date(2026, 11, day) for day in (7, 8, 9, 10)]
    rows, tried, _warnings = await engine._enrich_weather(TripRequirements(
        destinations=["Delhi"], start_date=trip_dates[0], end_date=trip_dates[0],
    ))
    assert [row.date for row in rows] == trip_dates
    assert provider.primary_requests == [trip_dates]
    assert provider.fallback_requests == [trip_dates]
    assert all(row.source == "Open-Meteo" for row in rows)
    assert all(row.status == "live_search_result" for row in rows)
    assert tried[-1] == "Open-Meteo"


@pytest.mark.asyncio
async def test_long_range_trip_weather_requests_exact_dates_from_open_meteo(
    app: FastAPI, client: AsyncClient, settings: Settings,
) -> None:
    del client
    requests: list[tuple[str, str]] = []

    async def geocode(destination: str) -> GeoPoint:
        assert destination == "Mau"
        return GeoPoint(lat=Decimal("25.94"), lon=Decimal("83.56"))

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.open-meteo.com"
        requests.append((request.url.params["start_date"], request.url.params["end_date"]))
        return httpx.Response(200, json={"daily": {
            "time": ["2026-12-16", "2026-12-17"],
            "temperature_2m_max": [25, 24],
            "temperature_2m_min": [13, 12],
            "precipitation_sum": [0, 0],
            "precipitation_probability_max": [None, None],
            "weather_code": [0, 0],
        }})

    configured = _settings(settings, weather_enabled=True, weather_api_key=SecretStr("fake"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        engine = PriceEngine(
            configured,
            app.state.redis,
            app.state.db_session_factory,
            weather=WeatherProvider(configured, _safe(http_client), _safe(http_client)),
            geocode=geocode,
            now_provider=lambda: datetime(2026, 12, 2, 6, tzinfo=UTC),
        )
        rows, tried, warnings = await engine._enrich_weather(TripRequirements(
            destinations=["Mau"], start_date=date(2026, 12, 16), end_date=date(2026, 12, 16),
        ))

    assert requests == [("2026-12-16", "2026-12-17")]
    assert [row.date.isoformat() for row in rows] == [
        "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19",
    ]
    assert all(row.source == "Open-Meteo" and row.status == "live_search_result" for row in rows[:2])
    assert all(row.status == "unavailable" for row in rows[2:])
    assert all(row.rain_chance_percent is None for row in rows)
    assert "WeatherAPI" not in tried
    assert warnings and all(note == "Forecast not available that far ahead." for note in warnings)


@pytest.mark.asyncio
async def test_parallel_weather_runs_batch_once_per_provider_and_bound_slow_requests(
    app: FastAPI, client: AsyncClient, settings: Settings,
) -> None:
    del client
    primary_started: set[str] = set()
    both_started = asyncio.Event()
    requested_fallbacks: list[str] = []
    provider = _FallbackWeather()

    async def slow_primary(
        *, destination: str, dates: list[date],
    ) -> dict[date, WeatherProviderResult]:
        assert destination not in primary_started
        primary_started.add(destination)
        provider.primary_requests.append(dates)
        if len(primary_started) == 2:
            both_started.set()
        await asyncio.Future()
        return {}

    async def geocode(destination: str) -> GeoPoint:
        assert both_started.is_set()
        requested_fallbacks.append(destination)
        return GeoPoint(lat=Decimal("28.61"), lon=Decimal("77.21"))

    provider.weatherapi_forecasts = slow_primary  # type: ignore[method-assign,assignment]
    departure = date(2026, 12, 2)
    engine = PriceEngine(
        _settings(settings, weather_enabled=True, weather_api_key=SecretStr("fake"),
                  weather_timeout_seconds=0.1),
        app.state.redis, app.state.db_session_factory,
        weather=provider,  # type: ignore[arg-type]
        geocode=geocode,
        now_provider=lambda: datetime(2026, 12, 2, 6, tzinfo=UTC),
    )
    requirements = [TripRequirements(destinations=[city], start_date=departure)
                    for city in ("Delhi", "Mau")]
    async with asyncio.timeout(3):
        results = await asyncio.gather(*(engine._enrich_weather(trip) for trip in requirements))
        cached = await engine._enrich_weather(requirements[0])

    days = [departure + timedelta(days=offset) for offset in range(4)]
    assert provider.primary_requests == provider.fallback_requests == [days, days]
    assert sorted(requested_fallbacks) == ["Delhi", "Mau"]
    for rows, _, warnings in [*results, cached]:
        assert [row.date for row in rows] == days
        assert all(row.source == "Open-Meteo" and row.status == "live_search_result" for row in rows)
        assert warnings == []
    assert cached[1] == ["redis_cache"]


@pytest.mark.asyncio
async def test_trip_beyond_forecast_window_keeps_its_weather_date(settings: Settings) -> None:
    provider = Mock(spec=WeatherProvider)
    engine = PriceEngine(
        _settings(settings, weather_enabled=True, weather_api_key=SecretStr("fake")),
        Mock(),
        Mock(),
        weather=provider,
        now_provider=lambda: datetime(2026, 12, 2, 6, tzinfo=UTC),
    )
    departure = date(2026, 12, 18)

    rows, _, warnings = await engine._enrich_weather(
        TripRequirements(destinations=["Mau"], start_date=departure),
    )

    assert [(row.date, row.status) for row in rows] == [
        (departure + timedelta(days=offset), "unavailable") for offset in range(4)
    ]
    assert rows[0].temperature_min_c is None
    assert rows[0].note == warnings[0] == "Forecast not available that far ahead."
    assert provider.mock_calls == []


def test_old_trip_json_loads_with_empty_weather(settings: Settings) -> None:
    from app.schemas.budget import empty_budget
    from app.schemas.trip import TripResponse

    old = {
        "trip_id": str(uuid4()),
        "status": "completed",
        "requirements": {"destinations": ["Delhi"]},
        "feasible": None,
        "budget": empty_budget().model_dump(mode="json"),
    }
    assert TripResponse.model_validate(old).weather == []

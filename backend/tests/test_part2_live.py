import os
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest

from app.core.config import Settings
from app.integrations.apify_bus import ApifyBusProvider
from app.integrations.base import SafeProviderHttpClient
from app.integrations.railradar_trains import RailRadarTrainsProvider
from app.integrations.weather import WeatherProvider

pytestmark = pytest.mark.live


def _http(client: httpx.AsyncClient, timeout: float) -> SafeProviderHttpClient:
    return SafeProviderHttpClient(
        client,
        timeout_seconds=timeout,
        max_retries=0,
        max_retry_wait_seconds=1,
        auth_circuit_minutes=10,
    )


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_RAILRADAR_TESTS") != "1",
    reason="Set RUN_LIVE_RAILRADAR_TESTS=1 for one RailRadar call.",
)
async def test_live_railradar_one_call() -> None:
    key = os.environ.get("RAIL_RADAR_API_KEY")
    if not key:
        pytest.skip("RAIL_RADAR_API_KEY is not configured")
    configured = Settings(
        _env_file=None,
        environment="test",
        secret_key="live-smoke-test-only",
        railradar_enabled=True,
        rail_radar_api_key=key,
    )
    async with httpx.AsyncClient() as client:
        result = await RailRadarTrainsProvider(configured, _http(client, 10)).search_between(
            source="SC",
            destination="BZA",
            journey_date=date.today() + timedelta(days=1),
        )
    assert result.observed_at


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_APIFY_TESTS") != "1",
    reason="Set RUN_LIVE_APIFY_TESTS=1 for one paid Apify actor run.",
)
async def test_live_apify_one_call() -> None:
    key = os.environ.get("APIFY_API_KEY")
    if not key:
        pytest.skip("APIFY_API_KEY is not configured")
    configured = Settings(
        _env_file=None,
        environment="test",
        secret_key="live-smoke-test-only",
        bus_provider_enabled=True,
        apify_api_key=key,
    )
    async with httpx.AsyncClient() as client:
        result = await ApifyBusProvider(configured, _http(client, 60)).search(
            origin="Hyderabad",
            destination="Vijayawada",
            travel_date=date.today() + timedelta(days=1),
        )
    assert result.observed_at


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_WEATHER_TESTS") != "1",
    reason="Set RUN_LIVE_WEATHER_TESTS=1 for one WeatherAPI call.",
)
async def test_live_weatherapi_one_call() -> None:
    key = os.environ.get("WEATHER_API_KEY")
    if not key:
        pytest.skip("WEATHER_API_KEY is not configured")
    configured = Settings(
        _env_file=None,
        environment="test",
        secret_key="live-smoke-test-only",
        weather_enabled=True,
        weather_api_key=key,
    )
    async with httpx.AsyncClient() as client:
        safe = _http(client, 10)
        result = await WeatherProvider(configured, safe, safe).weatherapi_forecast(
            destination="Delhi",
            travel_date=date.today() + timedelta(days=1),
        )
    assert result.temperature_max_c > Decimal("-100")

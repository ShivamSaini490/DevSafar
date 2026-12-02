import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Any, Literal, TypeVar
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.i18n.messages import Language, message
from app.integrations.apify_bus import ApifyBusProvider, BusCandidate, BusProviderResult
from app.integrations.base import ProviderFailure
from app.integrations.maps_provider import GeoPoint
from app.integrations.railradar_trains import (
    RailRadarTrainsProvider,
    TrainCandidate,
    TrainProviderResult,
    resolve_station_code,
)
from app.integrations.serpapi_flights import FlightProviderResult, SerpApiFlightsProvider
from app.integrations.serpapi_hotels import SerpApiHotelsProvider
from app.integrations.weather import (
    OPEN_METEO_FORECAST_DAYS,
    WEATHERAPI_FORECAST_DAYS,
    WeatherProvider,
    WeatherProviderResult,
)
from app.repositories.price_history_repository import (
    PriceHistoryRepository,
    PriceHistoryWrite,
)
from app.schemas.common import DataSource, DataSourceReason, PriceQuote
from app.schemas.hotel import HotelOption
from app.schemas.transport import RouteLeg, SurfaceSearchAlternative, TransportOption
from app.schemas.trip import ModeComparison, TripRequirements, WeatherForecast
from app.services.connecting_routes import local_hub_code
from app.services.fare_estimator import FareEstimatePlan, FareEstimator
from app.utils.datetime_utils import INDIA_TIME_ZONE

logger = logging.getLogger(__name__)
BookingBucket = Literal["same_day", "1_7_days", "8_30_days", "31_plus"]
QUOTA_WARNING = message("notice.live_search_quota", "en")
NO_MATCH_NOTE = message("price.no_matching_service", "en")
T = TypeVar("T")
PriceEnrichment = tuple[FareEstimatePlan, list[DataSource], list[str], list[WeatherForecast]]


@dataclass(frozen=True, slots=True)
class PriceQuery:
    mode: str
    origin_code: str | None
    destination_code: str
    travel_date: date
    cabin_or_class: str
    passengers: int
    nights: int | None
    price_unit: str

    def booking_bucket(self, observed_at: datetime) -> BookingBucket:
        days = max(0, (self.travel_date - observed_at.date()).days)
        if days == 0:
            return "same_day"
        if days <= 7:
            return "1_7_days"
        if days <= 30:
            return "8_30_days"
        return "31_plus"

    def context(self) -> str:
        date_dimension = (
            ("weekend" if self.travel_date.weekday() >= 5 else "weekday")
            if self.mode == "flight"
            else (
                self.travel_date.isoformat()
                if self.mode == "hotel"
                else (
                    f"{self.travel_date.isocalendar().year}-"
                    f"W{self.travel_date.isocalendar().week:02d}"
                )
            )
        )
        raw = json.dumps(
            {
                "mode": self.mode,
                "origin": self.origin_code,
                "destination": self.destination_code,
                "class": self.cabin_or_class,
                "passengers": self.passengers,
                "nights": self.nights,
                "date_dimension": date_dimension,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class ResolvedPrice:
    quote: PriceQuote
    tried: tuple[str, ...]
    warning: str | None = None
    reason: DataSourceReason = "ok"


class SerpApiQuota:
    _SCRIPT = """
local monthly = tonumber(redis.call('GET', KEYS[1]) or '0')
local trip = tonumber(redis.call('GET', KEYS[2]) or '0')
if monthly >= tonumber(ARGV[1]) then return 0 end
if trip >= tonumber(ARGV[2]) then return 1 end
redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[4]))
return 2
"""

    def __init__(self, redis: Redis, settings: Settings) -> None:
        self.redis = redis
        self.settings = settings

    async def reserve(self, trip_id: UUID, *, now: datetime) -> Literal["ok", "monthly", "trip"]:
        month_key = f"price:serpapi:month:{now:%Y-%m}"
        trip_key = f"price:serpapi:trip:{trip_id}"
        result = int(
            await self.redis.eval(
                self._SCRIPT,
                2,
                month_key,
                trip_key,
                self.settings.serpapi_monthly_budget,
                self.settings.serpapi_max_searches_per_trip,
                40 * 24 * 3600,
                24 * 3600,
            )
        )
        logger.info("SerpApi search counter checked", extra={"quota_result": result})
        return "monthly" if result == 0 else "trip" if result == 1 else "ok"


class ProviderCallQuota:
    _SCRIPT = """
local monthly = tonumber(redis.call('GET', KEYS[1]) or '0')
local trip = tonumber(redis.call('GET', KEYS[2]) or '0')
local minute = tonumber(redis.call('GET', KEYS[3]) or '0')
if monthly >= tonumber(ARGV[1]) then return 0 end
if trip >= tonumber(ARGV[2]) then return 1 end
if tonumber(ARGV[3]) >= 0 and minute >= tonumber(ARGV[3]) then return 2 end
redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], 3456000)
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], 86400)
if tonumber(ARGV[3]) >= 0 then
  redis.call('INCR', KEYS[3])
  redis.call('EXPIRE', KEYS[3], 120)
end
return 3
"""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def reserve(
        self,
        provider: str,
        trip_id: UUID,
        *,
        now: datetime,
        monthly_budget: int,
        trip_budget: int,
        per_minute: int | None = None,
    ) -> Literal["ok", "monthly", "trip", "minute"]:
        result = int(
            await self.redis.eval(
                self._SCRIPT,
                3,
                f"price:{provider}:month:{now:%Y-%m}",
                f"price:{provider}:trip:{trip_id}",
                f"price:{provider}:minute:{now:%Y-%m-%dT%H:%M}",
                monthly_budget,
                trip_budget,
                per_minute if per_minute is not None else -1,
            )
        )
        logger.info(
            "Provider call counter checked",
            extra={"provider": provider, "quota_result": result},
        )
        return ("monthly", "trip", "minute", "ok")[result]


class PriceEngine:
    def __init__(
        self,
        settings: Settings,
        redis: Redis,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        flights: SerpApiFlightsProvider | None = None,
        hotels: SerpApiHotelsProvider | None = None,
        trains: RailRadarTrainsProvider | None = None,
        buses: ApifyBusProvider | None = None,
        weather: WeatherProvider | None = None,
        geocode: Callable[[str], Awaitable[GeoPoint | None]] | None = None,
        now_provider: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.settings = settings
        self.redis = redis
        self.session_factory = session_factory
        self.flights = flights
        self.hotels = hotels
        self.trains = trains
        self.buses = buses
        self.weather = weather
        self.geocode = geocode
        self.quota = SerpApiQuota(redis, settings)
        self.provider_quota = ProviderCallQuota(redis)
        self.now_provider = now_provider

    async def lookup_transport(
        self, *, trip_id: UUID, requirements: TripRequirements, options: list[TransportOption],
    ) -> list[TransportOption]:
        async def resolve(mode: str, selected: list[TransportOption]) -> list[TransportOption]:
            if mode == "road":
                return selected
            lookup = {
                "flight": self._enrich_flights,
                "train": self._enrich_trains,
                "bus": self._enrich_buses,
            }[mode]
            rows, _, _ = await lookup(
                trip_id=trip_id, requirements=requirements, options=selected, persist_history=False,
            )
            return rows

        by_mode: dict[str, list[TransportOption]] = {}
        for option in options:
            by_mode.setdefault(option.mode, []).append(option)
        rows = await asyncio.gather(*(resolve(mode, selected) for mode, selected in by_mode.items()))
        return [option for group in rows for option in group]

    async def lookup_hotels(
        self, *, trip_id: UUID, requirements: TripRequirements, formulas: list[HotelOption],
    ) -> list[HotelOption]:
        hotels, _, _ = await self._enrich_hotels(
            trip_id=trip_id, requirements=requirements, formulas=formulas, persist_history=False,
        )
        return hotels

    async def lookup_weather(self, requirements: TripRequirements) -> list[WeatherForecast]:
        rows, _, _ = await self._enrich_weather(requirements, respect_end_date=True)
        return rows

    async def enrich_plan(
        self,
        *,
        trip_id: UUID,
        requirements: TripRequirements,
        plan: FareEstimatePlan,
        persist_history: bool = True,
        include_weather: bool = True,
        previous_hotels: list[HotelOption] | None = None,
        transport_modes: list[str] | None = None,
    ) -> PriceEnrichment:
        flight_options = [item for item in plan.transport_options if item.mode == "flight"]
        train_options = [item for item in plan.transport_options if item.mode == "train"]
        bus_options = [item for item in plan.transport_options if item.mode == "bus"]
        other_options = [
            item for item in plan.transport_options if item.mode not in {"flight", "train", "bus"}
        ]
        async def reuse_rows(rows: list[T]) -> tuple[list[T], list[str], list[str]]:
            return rows, [], []

        flights_enabled = transport_modes is None or "flight" in transport_modes
        trains_enabled = transport_modes is None or "train" in transport_modes
        buses_enabled = transport_modes is None or "bus" in transport_modes
        flight_task = self._timed(
            "flights",
            self._enrich_flights(
                trip_id=trip_id,
                requirements=requirements,
                options=flight_options,
                persist_history=persist_history,
            ) if flights_enabled else reuse_rows(flight_options),
            fallback=lambda: flight_options,
        )
        train_task = self._timed(
            "trains",
            self._enrich_trains(
                trip_id=trip_id,
                requirements=requirements,
                options=train_options,
                persist_history=persist_history,
            ) if trains_enabled else reuse_rows(train_options),
            fallback=lambda: train_options,
        )
        bus_task = self._timed(
            "buses",
            self._enrich_buses(
                trip_id=trip_id,
                requirements=requirements,
                options=bus_options,
                persist_history=persist_history,
            ) if buses_enabled else reuse_rows(bus_options),
            fallback=lambda: bus_options,
        )
        hotel_task = self._timed(
            "hotels",
            reuse_rows(previous_hotels) if previous_hotels is not None else self._enrich_hotels(
                trip_id=trip_id,
                requirements=requirements,
                formulas=plan.hotels,
                persist_history=persist_history,
            ),
            fallback=lambda: plan.hotels,
        )
        weather_task = self._timed(
            "weather", self._enrich_weather(requirements) if include_weather else reuse_rows([]),
            fallback=lambda: [
                _unavailable_weather(city, day, self.now_provider(), requirements.language)
                for city in requirements.destinations for day in _weather_report_dates(requirements)
            ] if include_weather and self.settings.weather_enabled else [],
        )
        (
            (enriched_flights, flight_tried, warnings),
            (
                enriched_trains,
                train_tried,
                train_warnings,
            ),
            (
                enriched_buses,
                bus_tried,
                bus_warnings,
            ),
            (
                enriched_hotels,
                hotel_tried,
                hotel_warnings,
            ),
            (
                weather_rows,
                weather_tried,
                weather_warnings,
            ),
        ) = await asyncio.gather(flight_task, train_task, bus_task, hotel_task, weather_task)
        warnings.extend(train_warnings)
        warnings.extend(bus_warnings)
        warnings.extend(hotel_warnings)
        warnings.extend(weather_warnings)
        hotel_min, hotel_max = _hotel_bounds(enriched_hotels, plan)
        comparisons = [
            self._flight_comparison(
                item,
                enriched_flights,
                requirements=requirements,
                hotel_min=hotel_min,
                hotel_max=hotel_max,
                plan=plan,
            )
            if item.mode == "flight"
            else self._surface_comparison(
                item,
                enriched_trains if item.mode == "train" else enriched_buses,
                requirements=requirements,
                hotel_min=hotel_min,
                hotel_max=hotel_max,
                plan=plan,
            )
            if item.mode in {"train", "bus"}
            else item
            for item in plan.mode_comparison
        ]
        route_legs = self._replace_selected_transport_legs(
            plan.route_legs,
            [*enriched_flights, *enriched_trains, *enriched_buses],
        )
        enriched_plan = replace(
            plan,
            route_legs=route_legs,
            transport_options=[
                *other_options,
                *enriched_trains,
                *enriched_buses,
                *enriched_flights,
            ],
            hotels=enriched_hotels,
            mode_comparison=comparisons,
            hotel_total_min=hotel_min,
            hotel_total_max=hotel_max,
        )
        sources = [
            DataSource(
                name="serpapi_flights",
                price_type=_source_price_type(enriched_flights),
                fetched_at=self.now_provider(),
                status=(
                    "ok"
                    if any(x.price.status == "live_search_result" for x in enriched_flights)
                    else "degraded"
                ),
                reason=_reason_from_tried(flight_tried),
                providers_tried=list(dict.fromkeys(flight_tried)),
            ),
        ]
        if hotel_tried or any(item.check_out > item.check_in for item in plan.hotels):
            sources.append(
                DataSource(
                    name="serpapi_hotels",
                    price_type=_hotel_source_price_type(enriched_hotels),
                    fetched_at=self.now_provider(),
                    status=(
                        "ok"
                        if any(
                            x.nightly_price.status == "live_search_result" for x in enriched_hotels
                        )
                        else "degraded"
                    ),
                    reason=_reason_from_tried(hotel_tried),
                    providers_tried=list(dict.fromkeys(hotel_tried)),
                )
            )
        sources.extend(
            [
                self._transport_source("railradar_trains", enriched_trains, train_tried),
                self._transport_source("apify_redbus", enriched_buses, bus_tried),
                DataSource(
                    name="weather",
                    price_type="unknown",
                    fetched_at=self.now_provider(),
                    status="ok"
                    if weather_rows and any(x.status != "unavailable" for x in weather_rows)
                    else "degraded",
                    reason=_reason_from_tried(weather_tried),
                    providers_tried=list(dict.fromkeys(weather_tried)),
                ),
            ]
        )
        skipped = {
            name for name, included in (
                ("serpapi_flights", flights_enabled), ("railradar_trains", trains_enabled),
                ("apify_redbus", buses_enabled), ("weather", include_weather),
                ("serpapi_hotels", previous_hotels is None),
            ) if not included
        }
        return (
            enriched_plan,
            [source for source in sources if source.name not in skipped],
            list(dict.fromkeys(warnings)),
            weather_rows,
        )

    async def _timed(
        self, stage: str, operation: Awaitable[tuple[list[T], list[str], list[str]]],
        *, fallback: Callable[[], list[T]],
    ) -> tuple[list[T], list[str], list[str]]:
        started = time.perf_counter()
        try:
            # Providers keep their own request/retry policy. The optional full-plan
            # lookup has a shorter wall-clock budget, including queue and retry time.
            async with asyncio.timeout(min(18.0, self.settings.graph_timeout_seconds * 0.15)):
                return await operation
        except TimeoutError:
            return fallback(), ["live_failed:timeout"], []
        finally:
            logger.info(
                "Price provider stage finished",
                extra={
                    "provider_stage": stage,
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )

    async def _enrich_flights(
        self,
        *,
        trip_id: UUID,
        requirements: TripRequirements,
        options: list[TransportOption],
        persist_history: bool,
        use_segment_dates: bool = False,
    ) -> tuple[list[TransportOption], list[str], list[str]]:
        if not options:
            return [], [], []
        dates = _price_leg_dates(requirements, len(options))

        async def enrich_one(
            option: TransportOption, travel_date: date
        ) -> tuple[TransportOption, tuple[str, ...], str | None]:
            query = PriceQuery(
                mode="flight",
                origin_code=option.origin_hub_code
                or local_hub_code("flight", option.origin)
                or FareEstimator.airport_code(option.origin),
                destination_code=option.destination_hub_code
                or local_hub_code("flight", option.destination)
                or FareEstimator.airport_code(option.destination)
                or option.destination,
                travel_date=travel_date,
                cabin_or_class="economy",
                passengers=requirements.travelers,
                nights=None,
                price_unit="one adult one-way",
            )
            resolved, provider_result = await self._resolve_flight(
                trip_id=trip_id,
                query=query,
                formula=option.price,
                persist_history=persist_history,
                language=requirements.language,
            )
            enriched = option.model_copy(
                update={
                    "provider": resolved.quote.provider,
                    "duration_minutes": (
                        provider_result.total_duration_minutes
                        if provider_result is not None
                        else option.duration_minutes
                    ),
                    "duration_minutes_min": (
                        provider_result.total_duration_minutes
                        if provider_result is not None
                        and provider_result.total_duration_minutes is not None
                        else option.duration_minutes_min
                    ),
                    "duration_minutes_max": (
                        provider_result.total_duration_minutes
                        if provider_result is not None
                        and provider_result.total_duration_minutes is not None
                        else option.duration_minutes_max
                    ),
                    "price": resolved.quote,
                    "travel_date": travel_date,
                    "departure_at": provider_result.departure_at if provider_result else None,
                    "arrival_at": provider_result.arrival_at if provider_result else None,
                    "time_source": (
                        "search_result"
                        if provider_result is not None
                        and provider_result.departure_at is not None
                        and provider_result.arrival_at is not None
                        else None
                    ),
                    "airline": provider_result.airline if provider_result else None,
                    "stops": provider_result.stops if provider_result else None,
                    "availability": (
                        "unavailable"
                        if resolved.quote.status == "unavailable"
                        else "listed_in_search"
                        if resolved.quote.status == "live_search_result"
                        else "unknown"
                    ),
                    "note": resolved.quote.note,
                    "alternatives": list(provider_result.alternatives) if provider_result else [],
                }
            )
            return enriched, resolved.tried, resolved.warning

        resolved_rows = await asyncio.gather(
            *(
                enrich_one(option, (option.travel_date if use_segment_dates else None) or travel_date)
                for option, travel_date in zip(options, dates, strict=True)
            )
        )
        enriched = [row[0] for row in resolved_rows]
        all_tried = [item for row in resolved_rows for item in row[1]]
        warnings = [row[2] for row in resolved_rows if row[2]]
        return enriched, all_tried, warnings

    async def enrich_connection_segments(
        self,
        *,
        trip_id: UUID,
        requirements: TripRequirements,
        segments: list[TransportOption],
    ) -> list[TransportOption]:
        def key(option: TransportOption) -> tuple[str, str, str, date | None]:
            return (
                option.mode, option.origin_hub_code or option.origin,
                option.destination_hub_code or option.destination, option.travel_date,
            )

        distinct = {key(option): option for option in segments}
        flights = [option for option in distinct.values() if option.mode == "flight"]
        trains = [option for option in distinct.values() if option.mode == "train"]
        flight_result, train_result = await asyncio.gather(
            self._enrich_flights(
                trip_id=trip_id, requirements=requirements, options=flights,
                persist_history=False, use_segment_dates=True,
            ),
            self._enrich_trains(
                trip_id=trip_id, requirements=requirements, options=trains,
                persist_history=False, use_segment_dates=True,
            ),
        )
        enriched = {
            key(original): result
            for original, result in zip(
                flights + trains, flight_result[0] + train_result[0], strict=True
            )
        }
        return [enriched.get(key(option), option) for option in segments]

    async def _resolve_flight(
        self,
        *,
        trip_id: UUID,
        query: PriceQuery,
        formula: PriceQuote,
        persist_history: bool = True,
        language: Language = "en",
    ) -> tuple[ResolvedPrice, FlightProviderResult | None]:
        tried: list[str] = ["redis_cache"]
        cache_key = _cache_key("flight", query)
        cached = await self._read_cache(cache_key)
        if cached is not None:
            result = FlightProviderResult(
                amount=Decimal(cached["amount"]),
                observed_at=datetime.fromisoformat(cached["observed_at"]),
                total_duration_minutes=cached.get("total_duration_minutes"),
                alternatives=(),
                departure_at=_optional_datetime(cached.get("departure_at")),
                arrival_at=_optional_datetime(cached.get("arrival_at")),
                airline=cached.get("airline"),
                stops=cached.get("stops"),
            )
            return (
                ResolvedPrice(
                    quote=_previous_quote(
                        amount=result.amount,
                        provider="SerpApi Google Flights",
                        observed_at=result.observed_at,
                        price_unit=query.price_unit,
                        note=message("price.cached_search_result", language),
                    ),
                    tried=tuple(tried),
                ),
                result,
            )
        provider_failure: str | None = None
        if query.origin_code is None or len(query.destination_code) != 3:
            provider_failure = "unknown_airport"
        elif self.flights is None or not self.settings.serpapi_configured:
            provider_failure = "disabled_or_missing_key"
        else:
            quota = await self.quota.reserve(trip_id, now=self.now_provider())
            if quota != "ok":
                provider_failure = "quota"
            else:
                tried.append("SerpApi Google Flights")
                try:
                    async with asyncio.timeout(self.settings.serpapi_timeout_seconds):
                        result = await self.flights.search_one_way(
                            departure_id=query.origin_code,
                            arrival_id=query.destination_code,
                            outbound_date=query.travel_date,
                            adults=1,
                        )
                    if result.empty:
                        quote = _unavailable_quote(
                            provider="SerpApi Google Flights",
                            observed_at=result.observed_at,
                            price_unit=query.price_unit,
                            note=message("price.no_matching_service", language),
                        )
                        return ResolvedPrice(quote=quote, tried=tuple(tried)), result
                    assert result.amount is not None
                    quote = _live_quote(
                        amount=result.amount,
                        provider="SerpApi Google Flights",
                        observed_at=result.observed_at,
                        price_unit=query.price_unit,
                        note=message("price.search_result", language),
                    )
                    await self._write_cache(
                        cache_key,
                        {
                            "amount": str(result.amount),
                            "observed_at": result.observed_at.isoformat(),
                            "total_duration_minutes": result.total_duration_minutes,
                            "departure_at": result.departure_at.isoformat()
                            if result.departure_at
                            else None,
                            "arrival_at": result.arrival_at.isoformat()
                            if result.arrival_at
                            else None,
                            "airline": result.airline,
                            "stops": result.stops,
                        },
                        ttl=self.settings.flight_cache_ttl_seconds,
                    )
                    if persist_history:
                        await self._store_history(query, quote)
                    return ResolvedPrice(quote=quote, tried=tuple(tried)), result
                except ProviderFailure as exc:
                    provider_failure = exc.code
                except TimeoutError:
                    provider_failure = "timeout"
        tried.append(f"live_failed:{provider_failure}")
        fallback = await self._history_or_formula(
            query,
            formula=formula,
            tried=tried,
            language=language,
        )
        warning = (
            message("notice.live_search_quota", language) if provider_failure == "quota" else None
        )
        return replace(
            fallback,
            warning=warning,
            reason=_failure_reason(provider_failure),
        ), None

    async def _enrich_trains(
        self,
        *,
        trip_id: UUID,
        requirements: TripRequirements,
        options: list[TransportOption],
        persist_history: bool,
        use_segment_dates: bool = False,
    ) -> tuple[list[TransportOption], list[str], list[str]]:
        del persist_history  # No verified RailRadar fare contract exists to persist.
        if not options:
            return [], [], []
        dates = _price_leg_dates(requirements, len(options))
        default_class = self.settings.train_default_classes.split(",")[0]

        async def enrich_one(
            option: TransportOption, travel_date: date
        ) -> tuple[TransportOption, list[str], str | None]:
            source = (
                option.origin_hub_code or resolve_station_code(option.origin)
                or local_hub_code("train", option.origin)
            )
            destination = (
                option.destination_hub_code or resolve_station_code(option.destination)
                or local_hub_code("train", option.destination)
            )
            query = PriceQuery(
                mode="train",
                origin_code=source,
                destination_code=destination or option.destination.casefold(),
                travel_date=travel_date,
                cabin_or_class=f"unresolved|{default_class}|{self.settings.train_default_quota}",
                passengers=requirements.travelers,
                nights=None,
                price_unit="one traveller one-way",
            )
            tried = ["redis_cache"]
            if source is None or destination is None:
                tried.append("live_failed:unknown_station")
                resolved = await self._history_or_formula(
                    query, formula=option.price, tried=tried, language=requirements.language
                )
                return option.model_copy(update={"price": resolved.quote}), tried, None
            cache_key = _cache_key("train", query)
            cached = await self._read_cache(cache_key)
            if cached is not None:
                result = _train_result_from_cache(cached)
            else:
                failure: str | None = None
                if self.trains is None or not self.settings.railradar_configured:
                    failure = "disabled_or_missing_key"
                else:
                    quota = await self.provider_quota.reserve(
                        "railradar",
                        trip_id,
                        now=self.now_provider(),
                        monthly_budget=self.settings.railradar_monthly_budget,
                        trip_budget=self.settings.railradar_max_calls_per_trip,
                        per_minute=self.settings.railradar_per_minute,
                    )
                    if quota != "ok":
                        failure = "quota"
                    else:
                        tried.append("RailRadar")
                        try:
                            result = await self.trains.search_between(
                                source=source,
                                destination=destination,
                                journey_date=travel_date,
                            )
                        except ProviderFailure as exc:
                            failure = exc.code
                        else:
                            await self._write_cache(
                                cache_key,
                                _train_result_to_cache(result),
                                ttl=self.settings.train_cache_ttl_seconds,
                            )
                if failure is not None:
                    tried.append(f"live_failed:{failure}")
                    resolved = await self._history_or_formula(
                        query,
                        formula=option.price,
                        tried=tried,
                        language=requirements.language,
                    )
                    warning = (
                        message("notice.live_search_quota", requirements.language)
                        if failure == "quota"
                        else None
                    )
                    return option.model_copy(update={"price": resolved.quote}), tried, warning
            if result.empty:
                tried.append("live_empty:no_results")
                unavailable = _unavailable_quote(
                    provider="RailRadar",
                    observed_at=result.observed_at,
                    price_unit=query.price_unit,
                    note=message("price.no_matching_service", requirements.language),
                )
                return (
                    option.model_copy(
                        update={
                            "provider": "RailRadar",
                            "travel_date": travel_date,
                            "price": unavailable,
                            "availability": "unavailable",
                            "note": unavailable.note,
                        }
                    ),
                    tried,
                    None,
                )
            candidates = sorted(
                result.candidates,
                key=lambda item: (item.duration_minutes, item.distance_km or Decimal("Infinity")),
            )[: self.settings.railradar_max_calls_per_trip]
            selected = candidates[0]
            note = message("price.train_calculated", requirements.language)
            formula = option.price.model_copy(
                update={"note": note, "observed_at": result.observed_at}
            )
            alternatives = [
                SurfaceSearchAlternative(
                    provider="RailRadar",
                    train_number=item.train_number,
                    train_name=item.train_name,
                    duration_minutes=item.duration_minutes,
                    departure_time=item.departure_at.isoformat() if item.departure_at else None,
                    arrival_time=item.arrival_at.isoformat() if item.arrival_at else None,
                    note=note,
                )
                for item in candidates
            ]
            return (
                option.model_copy(
                    update={
                        "provider": "RailRadar schedule + distance_formula",
                        "duration_minutes": selected.duration_minutes,
                        "duration_minutes_min": selected.duration_minutes,
                        "duration_minutes_max": selected.duration_minutes,
                        "travel_date": travel_date,
                        "departure_at": selected.departure_at,
                        "arrival_at": selected.arrival_at,
                        "time_source": "search_result",
                        "train_number": selected.train_number,
                        "train_name": selected.train_name,
                        "travel_class": default_class,
                        "quota_code": self.settings.train_default_quota,
                        "price": formula,
                        "availability": "unknown",
                        "note": note,
                        "service_alternatives": alternatives,
                    }
                ),
                tried,
                message("notice.train_numbers_needed", requirements.language),
            )

        rows = await asyncio.gather(
            *(
                enrich_one(option, (option.travel_date if use_segment_dates else None) or travel_date)
                for option, travel_date in zip(options, dates, strict=True)
            )
        )
        return (
            [row[0] for row in rows],
            [item for row in rows for item in row[1]],
            [row[2] for row in rows if row[2]],
        )

    async def _enrich_buses(
        self,
        *,
        trip_id: UUID,
        requirements: TripRequirements,
        options: list[TransportOption],
        persist_history: bool,
    ) -> tuple[list[TransportOption], list[str], list[str]]:
        if not options:
            return [], [], []
        dates = _price_leg_dates(requirements, len(options))

        async def enrich_one(
            option: TransportOption, travel_date: date
        ) -> tuple[TransportOption, list[str], str | None]:
            base_query = PriceQuery(
                mode="bus",
                origin_code=option.origin.casefold(),
                destination_code=option.destination.casefold(),
                travel_date=travel_date,
                cabin_or_class="all_bus_types",
                passengers=requirements.travelers,
                nights=None,
                price_unit="one seat one-way",
            )
            tried = ["redis_cache"]
            cache_key = _cache_key("bus", base_query)
            cached = await self._read_cache(cache_key)
            if cached is not None:
                result = _bus_result_from_cache(cached)
                selected = result.candidates[0]
                quote = _previous_quote(
                    amount=selected.amount,
                    provider="Apify redBus (unofficial)",
                    observed_at=result.observed_at,
                    price_unit=base_query.price_unit,
                    note=message("price.bus_unofficial", requirements.language),
                )
                return (
                    _bus_option(
                        option, selected, result, quote, travel_date, requirements.language
                    ),
                    tried,
                    None,
                )
            failure: str | None = None
            if self.buses is None or not self.settings.apify_bus_configured:
                failure = "disabled_or_missing_key"
            else:
                quota = await self.provider_quota.reserve(
                    "apify_bus",
                    trip_id,
                    now=self.now_provider(),
                    monthly_budget=self.settings.apify_monthly_run_budget,
                    trip_budget=self.settings.bus_max_runs_per_trip,
                )
                if quota != "ok":
                    failure = "quota"
                else:
                    tried.append("Apify redBus (unofficial)")
                    try:
                        result = await self.buses.search(
                            origin=option.origin,
                            destination=option.destination,
                            travel_date=travel_date,
                        )
                    except ProviderFailure as exc:
                        failure = exc.code
            if failure is not None:
                tried.append(f"live_failed:{failure}")
                resolved = await self._history_or_formula(
                    base_query,
                    formula=option.price,
                    tried=tried,
                    language=requirements.language,
                )
                return (
                    option.model_copy(update={"price": resolved.quote}),
                    tried,
                    (
                        message("notice.live_search_quota", requirements.language)
                        if failure == "quota"
                        else None
                    ),
                )
            if result.empty:
                tried.append("live_empty:no_results")
                unavailable = _unavailable_quote(
                    provider="Apify redBus (unofficial)",
                    observed_at=result.observed_at,
                    price_unit=base_query.price_unit,
                    note=message("price.no_matching_service", requirements.language),
                )
                return (
                    option.model_copy(
                        update={
                            "provider": "Apify redBus (unofficial)",
                            "travel_date": travel_date,
                            "price": unavailable,
                            "availability": "unavailable",
                            "note": unavailable.note,
                        }
                    ),
                    tried,
                    None,
                )
            selected = result.candidates[0]
            note = message("price.bus_unofficial", requirements.language)
            quote = _live_quote(
                amount=selected.amount,
                provider="Apify redBus (unofficial)",
                observed_at=result.observed_at,
                price_unit=base_query.price_unit,
                note=note,
            )
            history_query = replace(
                base_query,
                cabin_or_class=(selected.bus_type or "unknown_bus_type").casefold(),
            )
            if persist_history:
                await self._store_history(history_query, quote)
            await self._write_cache(
                cache_key,
                _bus_result_to_cache(result),
                ttl=self.settings.bus_cache_ttl_seconds,
            )
            return (
                _bus_option(option, selected, result, quote, travel_date, requirements.language),
                tried,
                message("notice.unofficial_bus_source", requirements.language),
            )

        rows = await asyncio.gather(
            *(
                enrich_one(option, travel_date)
                for option, travel_date in zip(options, dates, strict=True)
            )
        )
        return (
            [row[0] for row in rows],
            [item for row in rows for item in row[1]],
            [row[2] for row in rows if row[2]],
        )

    async def _enrich_weather(
        self, requirements: TripRequirements, *, respect_end_date: bool = False,
    ) -> tuple[list[WeatherForecast], list[str], list[str]]:
        if not requirements.destinations or requirements.start_date is None:
            return [], [], []
        if not self.settings.weather_enabled:
            return [], ["live_failed:disabled_or_missing_key"], []

        now = self.now_provider()
        today = now.astimezone(INDIA_TIME_ZONE).date()
        language = requirements.language
        dates = _weather_report_dates(requirements, respect_end_date=respect_end_date)
        eligible = [day for day in dates if 0 <= (day - today).days < OPEN_METEO_FORECAST_DAYS]

        async def resolve(destination: str) -> tuple[list[WeatherForecast], list[str], list[str]]:
            keys = {day: _weather_cache_key(destination, day) for day in eligible}
            cache = await asyncio.gather(*(self._read_cache(key) for key in keys.values()))
            forecasts = {
                day: _weather_from_cache(cached, destination, day, language)
                for day, cached in zip(keys, cache, strict=True) if cached is not None
            }
            tried = ["redis_cache"] if eligible else []
            warnings: list[str] = []
            failure = "provider_error"
            live: dict[date, WeatherProviderResult] = {}
            near = [day for day in eligible if day not in forecasts
                    and (day - today).days < WEATHERAPI_FORECAST_DAYS]
            if near and self.weather is not None and self.settings.weather_configured:
                tried.append("WeatherAPI")
                try:
                    async with asyncio.timeout(self.settings.weather_timeout_seconds):
                        live = await self.weather.weatherapi_forecasts(
                            destination=destination, dates=near,
                        )
                except ProviderFailure as exc:
                    failure = exc.code
                except TimeoutError:
                    failure = "timeout"
                else:
                    if len(live) < len(near):
                        failure = "schema_mismatch"
            elif self.weather is None or not self.settings.weather_configured:
                failure = "disabled_or_missing_key"

            missing = [day for day in eligible if day not in forecasts and day not in live]
            if missing and self.weather is not None and self.geocode is not None:
                try:
                    async with asyncio.timeout(self.settings.weather_timeout_seconds):
                        point = await self.geocode(destination)
                        if point is not None:
                            tried.append("Open-Meteo")
                            fallback = await self.weather.open_meteo_forecasts(
                                latitude=point.lat, longitude=point.lon, dates=missing,
                            )
                            live.update(fallback)
                            if len(fallback) < len(missing):
                                failure = "schema_mismatch"
                except ProviderFailure as exc:
                    failure = exc.code
                except TimeoutError:
                    failure = "timeout"

            forecasts.update({
                day: _weather_row(result, destination, day, language) for day, result in live.items()
            })
            writes = [
                self._write_cache(keys[day], _weather_to_cache(result),
                                  ttl=self.settings.weather_cache_ttl_seconds)
                for day, result in live.items()
            ]
            current = next((result for result in live.values()
                            if result.current_temperature_c is not None), None)
            if current is not None:
                writes.append(self._write_cache(
                    _weather_current_cache_key(destination), _current_weather_to_cache(current),
                    ttl=3600,
                ))
            await asyncio.gather(*writes)

            if today in keys and today not in forecasts:
                snapshot = await self._read_cache(_weather_current_cache_key(destination))
                stale = _stale_weather_from_cache(
                    snapshot, destination=destination, travel_date=today, now=now, language=language,
                )
                if stale is not None:
                    forecasts[today] = stale
                    warnings.append(message("notice.weather_stale", language))

            if any(day not in forecasts for day in eligible):
                tried.append(f"live_failed:{failure}")
            if len(eligible) < len(dates):
                tried.append("live_empty:no_results")
                note = message("notice.weather_too_far", language)
                warnings.append(note)
                for day in dates:
                    if day not in keys:
                        forecasts[day] = _unavailable_weather(
                            destination, day, now, language, note=note,
                        )
            return (
                [forecasts[day] if day in forecasts else
                 _unavailable_weather(destination, day, now, language) for day in dates],
                tried, warnings,
            )

        rows = await asyncio.gather(*(resolve(destination) for destination in requirements.destinations))
        return (
            [item for row in rows for item in row[0]],
            [item for row in rows for item in row[1]],
            [item for row in rows for item in row[2]],
        )

    async def _enrich_hotels(
        self,
        *,
        trip_id: UUID,
        requirements: TripRequirements,
        formulas: list[HotelOption],
        persist_history: bool,
    ) -> tuple[list[HotelOption], list[str], list[str]]:
        if not formulas:
            return [], [], []
        grouped: dict[tuple[str, date, date], list[HotelOption]] = {}
        for item in formulas:
            grouped.setdefault((item.destination, item.check_in, item.check_out), []).append(item)
        results: list[HotelOption] = []
        tried_all: list[str] = []
        warnings: list[str] = []

        async def resolve_group(
            key: tuple[str, date, date], formula_group: list[HotelOption]
        ) -> tuple[list[HotelOption], list[str], str | None]:
            destination, check_in, check_out = key
            reference_only = check_out <= check_in
            if reference_only:
                today = self.now_provider().astimezone(INDIA_TIME_ZONE).date()
                if (
                    self.hotels is None
                    or not self.settings.serpapi_configured
                    or not today <= check_in < date.max
                    or destination.casefold() == "en route"
                ):
                    return formula_group, [], None
            search_check_out = check_in + timedelta(days=1) if reference_only else check_out
            options, tried, warning = await self._resolve_hotel_group(
                trip_id=trip_id,
                destination=destination,
                check_in=check_in,
                check_out=search_check_out,
                travelers=requirements.travelers,
                formulas=[
                    item.model_copy(update={"total_price": item.nightly_price})
                    for item in formula_group
                ] if reference_only else formula_group,
                persist_history=persist_history and not reference_only,
                language=requirements.language,
            )
            if reference_only:
                options = [
                    option.model_copy(update={
                        "check_out": check_out, "total_price": formula_group[0].total_price,
                    })
                    for option in options
                ]
            return options, tried, warning

        resolved_groups = await asyncio.gather(
            *(resolve_group(key, group) for key, group in grouped.items())
        )
        for group, tried, warning in resolved_groups:
            results.extend(group)
            tried_all.extend(tried)
            if warning:
                warnings.append(warning)
        return results, tried_all, warnings

    async def _resolve_hotel_group(
        self,
        *,
        trip_id: UUID,
        destination: str,
        check_in: date,
        check_out: date,
        travelers: int,
        formulas: list[HotelOption],
        persist_history: bool,
        language: Language,
    ) -> tuple[list[HotelOption], list[str], str | None]:
        nights = max(1, (check_out - check_in).days)
        cache_query = PriceQuery(
            mode="hotel",
            origin_code=None,
            destination_code=destination.casefold(),
            travel_date=check_in,
            cabin_or_class="all_tiers",
            passengers=travelers,
            nights=nights,
            price_unit="one room, full stay",
        )
        tried = ["redis_cache"]
        cached = await self._read_cache(_cache_key("hotel", cache_query))
        if cached is not None:
            observed_at = datetime.fromisoformat(str(cached["observed_at"]))
            cached_options: list[HotelOption] = []
            for item in cached.get("options", []):
                note = message("price.cached_search_result", language)
                cached_options.append(
                    HotelOption(
                        destination=destination,
                        name=str(item["name"]),
                        check_in=check_in,
                        check_out=check_out,
                        nightly_price=_previous_quote(
                            amount=Decimal(str(item["nightly_amount"])),
                            provider="SerpApi Google Hotels",
                            observed_at=observed_at,
                            price_unit="one room per night",
                            note=note,
                        ),
                        total_price=_previous_quote(
                            amount=Decimal(str(item["total_amount"])),
                            provider="SerpApi Google Hotels",
                            observed_at=observed_at,
                            price_unit="one room, full stay",
                            note=note,
                        ),
                        availability="unknown",
                        tier=item.get("tier"),
                        tier_method=item.get("tier_method"),
                        tier_percentile=item.get("tier_percentile"),
                        property_type=item.get("property_type"),
                        note=note,
                    )
                )
            if cached_options:
                return cached_options, tried, None
        provider_failure: str | None = None
        if self.hotels is None or not self.settings.serpapi_configured:
            provider_failure = "disabled_or_missing_key"
        else:
            quota = await self.quota.reserve(trip_id, now=self.now_provider())
            if quota != "ok":
                provider_failure = "quota"
            else:
                tried.append("SerpApi Google Hotels")
                try:
                    async with asyncio.timeout(self.settings.serpapi_timeout_seconds):
                        provider_result = await self.hotels.search(
                            city=destination,
                            check_in=check_in,
                            check_out=check_out,
                            adults=travelers,
                        )
                    if provider_result.empty:
                        unavailable = _unavailable_quote(
                            provider="SerpApi Google Hotels",
                            observed_at=provider_result.observed_at,
                            price_unit="one room, full stay",
                            note=message("price.no_matching_service", language),
                        )
                        return (
                            [
                                HotelOption(
                                    destination=destination,
                                    name=message("price.no_matching_property", language),
                                    check_in=check_in,
                                    check_out=check_out,
                                    nightly_price=unavailable.model_copy(
                                        update={"price_unit": "one room per night"}
                                    ),
                                    total_price=unavailable,
                                    availability="unavailable",
                                    note=message("price.no_matching_service", language),
                                )
                            ],
                            tried,
                            None,
                        )
                    live_options: list[HotelOption] = []
                    for option in provider_result.options:
                        note = message("price.hotel_listing", language)
                        if not option.includes_taxes_fees:
                            note += f"; {message('price.tax_fee_caveat', language)}"
                        total_quote = _live_quote(
                            amount=option.total_amount,
                            provider="SerpApi Google Hotels",
                            observed_at=provider_result.observed_at,
                            price_unit="one room, full stay",
                            note=note,
                        )
                        nightly_quote = _live_quote(
                            amount=option.nightly_amount,
                            provider="SerpApi Google Hotels",
                            observed_at=provider_result.observed_at,
                            price_unit="one room per night",
                            note=note,
                        )
                        live_options.append(
                            HotelOption(
                                destination=destination,
                                name=option.name,
                                check_in=check_in,
                                check_out=check_out,
                                nightly_price=nightly_quote,
                                total_price=total_quote,
                                availability="listed_in_search",
                                tier=option.tier,
                                tier_method=option.tier_method,
                                tier_percentile=option.tier_percentile,
                                property_type=option.property_type,
                                note=note,
                            )
                        )
                        history_query = replace(
                            cache_query,
                            cabin_or_class=option.tier or "unclassified",
                        )
                        if persist_history:
                            await self._store_history(history_query, total_quote)
                    await self._write_cache(
                        _cache_key("hotel", cache_query),
                        {
                            "observed_at": provider_result.observed_at.isoformat(),
                            "options": [
                                {
                                    "name": item.name,
                                    "total_amount": str(item.total_amount),
                                    "nightly_amount": str(item.nightly_amount),
                                    "tier": item.tier,
                                    "tier_method": item.tier_method,
                                    "tier_percentile": item.tier_percentile,
                                    "property_type": item.property_type,
                                }
                                for item in provider_result.options
                            ],
                        },
                        ttl=self.settings.hotel_cache_ttl_seconds,
                    )
                    return live_options, tried, None
                except ProviderFailure as exc:
                    provider_failure = exc.code
                except TimeoutError:
                    provider_failure = "timeout"
        tried.append(f"live_failed:{provider_failure}")
        fallbacks = await self._hotel_fallbacks(
            destination=destination,
            check_in=check_in,
            check_out=check_out,
            travelers=travelers,
            formulas=formulas,
            tried=tried,
            language=language,
        )
        return (
            fallbacks,
            tried,
            message("notice.live_search_quota", language) if provider_failure == "quota" else None,
        )

    async def _hotel_fallbacks(
        self,
        *,
        destination: str,
        check_in: date,
        check_out: date,
        travelers: int,
        formulas: list[HotelOption],
        tried: list[str],
        language: Language,
    ) -> list[HotelOption]:
        nights = max(1, (check_out - check_in).days)
        output: list[HotelOption] = []
        for formula in formulas:
            query = PriceQuery(
                mode="hotel",
                origin_code=None,
                destination_code=destination.casefold(),
                travel_date=check_in,
                cabin_or_class=formula.tier or "unclassified",
                passengers=travelers,
                nights=nights,
                price_unit="one room, full stay",
            )
            resolved = await self._history_or_formula(
                query,
                formula=formula.total_price,
                tried=tried,
                language=language,
            )
            total = resolved.quote
            nightly = _nightly_from_total(total, nights=nights)
            output.append(
                formula.model_copy(
                    update={
                        "total_price": total,
                        "nightly_price": nightly,
                        "availability": "unknown",
                        "note": total.note,
                    }
                )
            )
        return output

    @staticmethod
    def _surface_comparison(
        original: ModeComparison,
        options: list[TransportOption],
        *,
        requirements: TripRequirements,
        hotel_min: Decimal,
        hotel_max: Decimal,
        plan: FareEstimatePlan,
    ) -> ModeComparison:
        if not options or any(item.price.status == "unavailable" for item in options):
            quote = _unavailable_quote(
                provider="price_engine",
                observed_at=options[0].price.observed_at
                if options
                else original.transport_price.observed_at,
                price_unit="trip transport total",
                note=message("price.no_matching_service", requirements.language),
            )
            return original.model_copy(
                update={
                    "transport_price": quote,
                    "total_price": quote.model_copy(update={"price_unit": "trip total"}),
                    "notes": list(dict.fromkeys([*original.notes, quote.note])),
                    "mixed_confidence": False,
                }
            )
        bounds = [_price_bounds(item.price) for item in options]
        if any(low is None or high is None for low, high in bounds):
            return original
        low = (
            sum((item[0] or Decimal("0") for item in bounds), Decimal("0")) * requirements.travelers
        )
        high = (
            sum((item[1] or Decimal("0") for item in bounds), Decimal("0")) * requirements.travelers
        )
        live_only = all(item.price.status == "live_search_result" for item in options)
        if len(options) == 1 and requirements.travelers == 1:
            transport = options[0].price
        elif live_only and low == high:
            transport = _live_quote(
                amount=low,
                provider=options[0].price.provider,
                observed_at=max(item.price.observed_at for item in options),
                price_unit=f"{requirements.travelers} traveller trip total",
                note=message("price.provider_transport_total", requirements.language),
            )
        else:
            transport = PriceQuote(
                amount_min=low,
                amount_max=high,
                price_type="estimate",
                source="price_engine",
                fetched_at=options[0].price.fetched_at,
                status="formula_estimate",
                provider="price_engine",
                observed_at=max(item.price.observed_at for item in options),
                price_unit=f"{requirements.travelers} traveller trip total",
                note=message("price.per_leg_total", requirements.language),
            )
        total = PriceQuote(
            amount_min=low + hotel_min + plan.food_total_min + plan.local_transport_total_min,
            amount_max=high + hotel_max + plan.food_total_max + plan.local_transport_total_max,
            price_type="estimate",
            source="price_engine",
            fetched_at=transport.fetched_at,
            status="formula_estimate",
            provider="price_engine",
            observed_at=transport.observed_at,
            price_unit="trip total",
            note=message("price.mixed_total", requirements.language),
        )
        durations = [item.duration_minutes for item in options]
        return original.model_copy(
            update={
                "duration_minutes_min": sum(x or 0 for x in durations)
                if all(x is not None for x in durations)
                else original.duration_minutes_min,
                "duration_minutes_max": sum(x or 0 for x in durations)
                if all(x is not None for x in durations)
                else original.duration_minutes_max,
                "transport_price": transport,
                "total_price": total,
                # Provider display times never upgrade feasibility.
                "meets_deadline_estimate": original.meets_deadline_estimate,
                "mixed_confidence": live_only,
                "notes": list(
                    dict.fromkeys([*original.notes, *(x.note for x in options if x.note)])
                ),
            }
        )

    def _transport_source(
        self,
        name: str,
        options: list[TransportOption],
        tried: list[str],
    ) -> DataSource:
        reason = _reason_from_tried(tried)
        return DataSource(
            name=name,
            price_type=_source_price_type(options),
            fetched_at=self.now_provider(),
            status="ok" if reason == "ok" else "degraded",
            reason=reason,
            providers_tried=list(dict.fromkeys(tried)),
        )

    async def _history_or_formula(
        self,
        query: PriceQuery,
        *,
        formula: PriceQuote,
        tried: list[str],
        language: Language = "en",
    ) -> ResolvedPrice:
        tried.append("price_history")
        now = self.now_provider()
        async with self.session_factory() as session:
            rows = await PriceHistoryRepository(session).comparable(
                context=query.context(),
                booking_bucket=query.booking_bucket(now),
                observed_after=now - timedelta(days=self.settings.price_history_max_age_days),
                now=now,
                allow_demo=self.settings.allow_demo_price_data,
            )
        if rows:
            values = [row.price for row in rows]
            if len(rows) <= 2:
                latest = rows[0]
                quote = _previous_quote(
                    amount=latest.price,
                    provider=latest.provider,
                    observed_at=latest.observed_at,
                    price_unit=latest.price_unit,
                    note=message(
                        "price.previous_comparable",
                        language,
                        observed_at=latest.observed_at.isoformat(),
                    ),
                    sample_count=len(rows),
                )
            else:
                quote = PriceQuote(
                    amount=Decimal(median(values)).quantize(Decimal("0.01")),
                    amount_min=min(values),
                    amount_max=max(values),
                    price_type="estimate",
                    source="price_history",
                    fetched_at=now,
                    status="estimated",
                    provider="price_history",
                    observed_at=max(row.observed_at for row in rows),
                    price_unit=query.price_unit,
                    sample_count=len(rows),
                    bookable=False,
                    note=message("price.historical_median", language),
                )
            return ResolvedPrice(quote=quote, tried=tuple(tried))
        tried.append("formula_estimate")
        if _quote_has_number(formula):
            return ResolvedPrice(
                quote=formula.model_copy(
                    update={
                        "status": "formula_estimate",
                        "price_type": "estimate",
                        "provider": formula.provider or formula.source,
                        "observed_at": now,
                        "bookable": False,
                        "sample_count": None,
                    }
                ),
                tried=tuple(tried),
            )
        return ResolvedPrice(
            quote=_unavailable_quote(
                provider="price_engine",
                observed_at=now,
                price_unit=query.price_unit,
                note=message("price.no_usable_value", language),
            ),
            tried=tuple(tried),
        )

    async def _store_history(self, query: PriceQuery, quote: PriceQuote) -> None:
        if not self.settings.price_history_enabled or quote.status != "live_search_result":
            return
        if quote.amount is None or quote.currency != "INR":
            return
        observed_at = quote.observed_at
        async with self.session_factory() as session:
            await PriceHistoryRepository(session).add(
                PriceHistoryWrite(
                    context=query.context(),
                    mode=query.mode,
                    origin_code=query.origin_code,
                    destination_code=query.destination_code,
                    travel_date=query.travel_date,
                    observed_at=observed_at,
                    booking_bucket=query.booking_bucket(observed_at),
                    price=quote.amount,
                    currency=quote.currency,
                    provider=quote.provider,
                    price_unit=quote.price_unit,
                    cabin_or_class=query.cabin_or_class,
                    passengers=query.passengers,
                    nights=query.nights,
                    is_demo=False,
                    expires_at=observed_at
                    + timedelta(days=self.settings.price_history_retention_days),
                )
            )
            await session.commit()

    async def _read_cache(self, key: str) -> dict[str, Any] | None:
        try:
            raw = await self.redis.get(key)
            return json.loads(raw) if raw else None
        except Exception:
            logger.warning("Price cache read failed", extra={"cache_key_hash": key[-16:]})
            return None

    async def _write_cache(self, key: str, value: dict[str, Any], *, ttl: int) -> None:
        try:
            await self.redis.set(key, json.dumps(value, separators=(",", ":")), ex=ttl)
        except Exception:
            logger.warning("Price cache write failed", extra={"cache_key_hash": key[-16:]})

    @staticmethod
    def _replace_selected_transport_legs(
        legs: list[RouteLeg], options: list[TransportOption]
    ) -> list[RouteLeg]:
        lookup = {(item.origin, item.destination, item.mode): item for item in options}
        output: list[RouteLeg] = []
        for leg in legs:
            option = lookup.get((leg.origin, leg.destination, leg.mode))
            if leg.mode in {"flight", "train", "bus"} and option is not None:
                output.append(
                    leg.model_copy(
                        update={
                            "duration_minutes": option.duration_minutes,
                            "duration_minutes_min": option.duration_minutes_min,
                            "duration_minutes_max": option.duration_minutes_max,
                            "duration_source": option.provider,
                            "travel_date": option.travel_date,
                            "departure_at": option.departure_at,
                            "arrival_at": option.arrival_at,
                            "time_source": option.time_source,
                            "airline": option.airline,
                            "stops": option.stops,
                            "price": option.price,
                        }
                    )
                )
            else:
                output.append(leg)
        return output

    @staticmethod
    def _flight_comparison(
        original: ModeComparison,
        options: list[TransportOption],
        *,
        requirements: TripRequirements,
        hotel_min: Decimal,
        hotel_max: Decimal,
        plan: FareEstimatePlan,
    ) -> ModeComparison:
        bounds = [_price_bounds(item.price) for item in options]
        durations = [
            (
                item.duration_minutes_min
                if item.duration_minutes_min is not None
                else item.duration_minutes,
                item.duration_minutes_max
                if item.duration_minutes_max is not None
                else item.duration_minutes,
            )
            for item in options
        ]
        if not bounds or any(low is None or high is None for low, high in bounds):
            unknown = _unavailable_quote(
                provider="price_engine", observed_at=original.transport_price.observed_at,
                price_unit="trip transport total",
                note=message("price.inputs_unavailable", requirements.language),
            )
            return original.model_copy(
                update={
                    "transport_price": unknown,
                    "total_price": unknown.model_copy(update={"price_unit": "trip total"}),
                    "mixed_confidence": False,
                    "notes": list(
                        dict.fromkeys([*original.notes, *(x.note for x in options if x.note)])
                    ),
                }
            )
        low = sum((item[0] or Decimal("0") for item in bounds), Decimal("0"))
        high = sum((item[1] or Decimal("0") for item in bounds), Decimal("0"))
        low *= requirements.travelers
        high *= requirements.travelers
        duration_min = (
            sum(item[0] or 0 for item in durations)
            if all(x[0] is not None for x in durations)
            else None
        )
        duration_max = (
            sum(item[1] or 0 for item in durations)
            if all(x[1] is not None for x in durations)
            else None
        )
        live_only = all(item.price.status == "live_search_result" for item in options)
        provider_arrivals = [item.arrival_at for item in options]
        last_provider_arrival = provider_arrivals[-1] if provider_arrivals else None
        meets_deadline_estimate = (
            last_provider_arrival <= requirements.return_deadline
            if requirements.return_deadline is not None and last_provider_arrival is not None
            else None
        )
        if len(options) == 1 and requirements.travelers == 1:
            transport_quote = options[0].price
        else:
            transport_quote = PriceQuote(
                amount_min=low,
                amount_max=high,
                price_type="estimate",
                source="price_engine",
                fetched_at=options[0].price.fetched_at,
                status="formula_estimate",
                provider="price_engine",
                observed_at=max(item.price.observed_at for item in options),
                price_unit=f"{requirements.travelers} traveller trip total",
                note=message("price.per_leg_total", requirements.language),
            )
        total = PriceQuote(
            amount_min=low + hotel_min + plan.food_total_min + plan.local_transport_total_min,
            amount_max=high + hotel_max + plan.food_total_max + plan.local_transport_total_max,
            price_type="estimate",
            source="price_engine",
            fetched_at=transport_quote.fetched_at,
            status="formula_estimate",
            provider="price_engine",
            observed_at=transport_quote.observed_at,
            price_unit="trip total",
            note=message("price.mixed_total", requirements.language),
        )
        return original.model_copy(
            update={
                "duration_minutes_min": duration_min,
                "duration_minutes_max": duration_max,
                "transport_price": transport_quote,
                "total_price": total,
                "mixed_confidence": live_only,
                "meets_deadline_estimate": meets_deadline_estimate,
                "notes": list(
                    dict.fromkeys([*original.notes, *(x.note for x in options if x.note)])
                ),
            }
        )


def _weather_report_dates(
    requirements: TripRequirements, *, respect_end_date: bool = False,
) -> list[date]:
    start = requirements.start_date
    if start is None:
        return []
    # A trip report always covers departure and the next three calendar days.
    # Standalone weather lookups use the explicitly requested range instead.
    end = (requirements.end_date or start) if respect_end_date else date.max
    days = max(1, min(4, (end - start).days + 1))
    return [start + timedelta(days=offset) for offset in range(days)]


def _price_leg_dates(requirements: TripRequirements, leg_count: int) -> list[date]:
    dates = FareEstimator.approximate_leg_dates(requirements, leg_count)
    if dates:
        return dates
    if requirements.start_date is not None:
        return [requirements.start_date] * leg_count
    return []


def _train_result_to_cache(result: TrainProviderResult) -> dict[str, Any]:
    return {
        "observed_at": result.observed_at.isoformat(),
        "candidates": [
            {
                "train_number": item.train_number,
                "train_name": item.train_name,
                "train_type": item.train_type,
                "duration_minutes": item.duration_minutes,
                "distance_km": str(item.distance_km) if item.distance_km is not None else None,
                "departure_at": item.departure_at.isoformat() if item.departure_at else None,
                "arrival_at": item.arrival_at.isoformat() if item.arrival_at else None,
            }
            for item in result.candidates
        ],
    }


def _train_result_from_cache(value: dict[str, Any]) -> TrainProviderResult:
    return TrainProviderResult(
        observed_at=datetime.fromisoformat(str(value["observed_at"])),
        candidates=tuple(
            TrainCandidate(
                train_number=str(item["train_number"]),
                train_name=str(item["train_name"]),
                train_type=item.get("train_type"),
                duration_minutes=int(item["duration_minutes"]),
                distance_km=Decimal(str(item["distance_km"]))
                if item.get("distance_km") is not None
                else None,
                departure_at=_optional_datetime(item.get("departure_at")),
                arrival_at=_optional_datetime(item.get("arrival_at")),
            )
            for item in value.get("candidates", [])
        ),
    )


def _bus_result_to_cache(result: BusProviderResult) -> dict[str, Any]:
    return {
        "observed_at": result.observed_at.isoformat(),
        "candidates": [
            {
                "amount": str(item.amount),
                "operator": item.operator,
                "service_name": item.service_name,
                "bus_type": item.bus_type,
                "duration_minutes": item.duration_minutes,
                "departure_time": item.departure_time,
                "arrival_time": item.arrival_time,
                "seat_status": item.seat_status,
                "seat_count": item.seat_count,
            }
            for item in result.candidates
        ],
    }


def _bus_result_from_cache(value: dict[str, Any]) -> BusProviderResult:
    return BusProviderResult(
        observed_at=datetime.fromisoformat(str(value["observed_at"])),
        candidates=tuple(
            BusCandidate(
                amount=Decimal(str(item["amount"])),
                operator=item.get("operator"),
                service_name=item.get("service_name"),
                bus_type=item.get("bus_type"),
                duration_minutes=item.get("duration_minutes"),
                departure_time=item.get("departure_time"),
                arrival_time=item.get("arrival_time"),
                seat_status=item.get("seat_status"),
                seat_count=item.get("seat_count"),
            )
            for item in value.get("candidates", [])
        ),
    )


def _bus_option(
    formula: TransportOption,
    selected: BusCandidate,
    result: BusProviderResult,
    quote: PriceQuote,
    travel_date: date,
    language: Language,
) -> TransportOption:
    departure = _service_datetime(selected.departure_time, travel_date)
    arrival = _service_datetime(selected.arrival_time, travel_date)
    if departure is not None and arrival is not None and arrival < departure:
        arrival += timedelta(days=1)
    alternatives = [
        SurfaceSearchAlternative(
            provider="Apify redBus (unofficial)",
            amount=item.amount,
            operator=item.operator,
            service_name=item.service_name,
            service_type=item.bus_type,
            duration_minutes=item.duration_minutes,
            departure_time=item.departure_time,
            arrival_time=item.arrival_time,
            seat_status=item.seat_status,
            seat_count=item.seat_count,
            note=message("price.bus_unofficial", language),
        )
        for item in result.candidates[:4]
    ]
    return formula.model_copy(
        update={
            "provider": "Apify redBus (unofficial)",
            "duration_minutes": selected.duration_minutes,
            "duration_minutes_min": selected.duration_minutes,
            "duration_minutes_max": selected.duration_minutes,
            "travel_date": travel_date,
            "departure_at": departure,
            "arrival_at": arrival,
            "time_source": "search_result"
            if departure is not None or arrival is not None
            else None,
            "operator": selected.operator,
            "service_name": selected.service_name,
            "service_type": selected.bus_type,
            "seat_status": selected.seat_status,
            "seat_count": selected.seat_count,
            "price": quote,
            "availability": "listed_in_search"
            if quote.status == "live_search_result"
            else "unknown",
            "note": quote.note,
            "service_alternatives": alternatives,
        }
    )


def _service_datetime(value: str | None, travel_date: date) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=INDIA_TIME_ZONE)
        return parsed
    except ValueError:
        try:
            clock = datetime.strptime(value, "%H:%M").time()
        except ValueError:
            return None
        return datetime.combine(travel_date, clock, tzinfo=INDIA_TIME_ZONE)


def _weather_to_cache(result: WeatherProviderResult) -> dict[str, Any]:
    return {
        "source": result.source,
        "observed_at": result.observed_at.isoformat(),
        "condition_key": result.condition_key,
        "temperature_min_c": str(result.temperature_min_c),
        "temperature_max_c": str(result.temperature_max_c),
        "rain_chance_percent": result.rain_chance_percent,
        "precipitation_mm": str(result.precipitation_mm)
        if result.precipitation_mm is not None
        else None,
        "attribution": result.attribution,
    }


def _weather_from_cache(
    value: dict[str, Any], destination: str, travel_date: date, language: Language
) -> WeatherForecast:
    return _weather_row(
        WeatherProviderResult(
            source=str(value["source"]),
            observed_at=datetime.fromisoformat(str(value["observed_at"])),
            condition_key=str(value["condition_key"]),
            temperature_min_c=Decimal(str(value["temperature_min_c"])),
            temperature_max_c=Decimal(str(value["temperature_max_c"])),
            rain_chance_percent=value.get("rain_chance_percent"),
            precipitation_mm=Decimal(str(value["precipitation_mm"]))
            if value.get("precipitation_mm") is not None
            else None,
            attribution=value.get("attribution"),
        ),
        destination,
        travel_date,
        language,
    )


def _weather_row(
    result: WeatherProviderResult,
    destination: str,
    travel_date: date,
    language: Language,
) -> WeatherForecast:
    condition = message(f"weather.condition.{result.condition_key}", language)
    return WeatherForecast(
        destination=destination,
        date=travel_date,
        summary=message(
            "weather.summary",
            language,
            condition=condition,
            minimum=f"{result.temperature_min_c:f}",
            maximum=f"{result.temperature_max_c:f}",
        ),
        temperature_min_c=result.temperature_min_c,
        temperature_max_c=result.temperature_max_c,
        rain_chance_percent=result.rain_chance_percent,
        precipitation_mm=result.precipitation_mm,
        source=result.source,
        observed_at=result.observed_at,
        status="live_search_result",
        note=result.attribution,
    )


def _unavailable_weather(
    destination: str,
    travel_date: date,
    observed_at: datetime,
    language: Language,
    *,
    note: str | None = None,
) -> WeatherForecast:
    return WeatherForecast(
        destination=destination,
        date=travel_date,
        summary=message("weather.unavailable", language),
        source="weather",
        observed_at=observed_at,
        status="unavailable",
        note=note,
    )


def _weather_cache_key(destination: str, travel_date: date) -> str:
    digest = hashlib.sha256(
        f"{destination.casefold()}|{travel_date.isoformat()}".encode()
    ).hexdigest()
    return f"weather:forecast:v1:{digest}"


def _weather_current_cache_key(destination: str) -> str:
    digest = hashlib.sha256(destination.casefold().encode()).hexdigest()
    return f"weather:current:v1:{digest}"


def _current_weather_to_cache(result: WeatherProviderResult) -> dict[str, Any]:
    return {
        "source": result.source,
        "observed_at": result.observed_at.isoformat(),
        "condition_key": result.current_condition_key or result.condition_key,
        "temperature_c": str(result.current_temperature_c),
        "precipitation_mm": (
            str(result.current_precipitation_mm)
            if result.current_precipitation_mm is not None
            else None
        ),
    }


def _stale_weather_from_cache(
    value: dict[str, Any] | None,
    *,
    destination: str,
    travel_date: date,
    now: datetime,
    language: Language,
) -> WeatherForecast | None:
    if value is None:
        return None
    observed_at = datetime.fromisoformat(str(value["observed_at"]))
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=UTC)
    age = now.astimezone(UTC) - observed_at.astimezone(UTC)
    if age < timedelta(0) or age > timedelta(minutes=60):
        return None
    temperature = Decimal(str(value["temperature_c"]))
    condition_key = str(value.get("condition_key") or "variable")
    condition = message(f"weather.condition.{condition_key}", language)
    return WeatherForecast(
        destination=destination,
        date=travel_date,
        summary=message(
            "weather.summary",
            language,
            condition=condition,
            minimum=f"{temperature:f}",
            maximum=f"{temperature:f}",
        ),
        temperature_min_c=temperature,
        temperature_max_c=temperature,
        precipitation_mm=(
            Decimal(str(value["precipitation_mm"]))
            if value.get("precipitation_mm") is not None
            else None
        ),
        source=str(value.get("source") or "WeatherAPI"),
        observed_at=observed_at,
        status="stale_snapshot",
        note=message("notice.weather_stale", language),
    )


def _cache_key(kind: str, query: PriceQuery) -> str:
    digest = hashlib.sha256(
        json.dumps(
            {
                "kind": kind,
                "context": query.context(),
                "date": query.travel_date.isoformat(),
                "unit": query.price_unit,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return f"price:{kind}:v1:{digest}"


def _optional_datetime(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _failure_reason(code: str | None) -> DataSourceReason:
    if code is None:
        return "ok"
    normalized = code.casefold()
    if normalized in {"disabled_or_missing_key", "not_enabled"}:
        return "not_enabled"
    if normalized in {"quota", "credits_exhausted", "quota_exhausted"}:
        return "quota_exhausted"
    if normalized == "timeout":
        return "timeout"
    if normalized == "circuit_open":
        return "circuit_open"
    if normalized == "auth_failed":
        return "auth_failed"
    if normalized == "no_results":
        return "no_results"
    return "provider_error"


def _reason_from_tried(tried: list[str]) -> DataSourceReason:
    empty = [item.partition(":")[2] for item in tried if item.startswith("live_empty:")]
    if empty:
        return _failure_reason(empty[-1])
    failures = [item.partition(":")[2] for item in tried if item.startswith("live_failed:")]
    return _failure_reason(failures[-1]) if failures else "ok"


def _live_quote(
    *,
    amount: Decimal,
    provider: str,
    observed_at: datetime,
    price_unit: str,
    note: str = message("price.search_result", "en"),
) -> PriceQuote:
    disclaimers = {
        message("price.search_result", "en").casefold(),
        message("price.search_result", "hinglish").casefold(),
    }
    if not any(item in note.casefold() for item in disclaimers):
        note = f"{note}; {message('price.search_result', 'en')}"
    return PriceQuote(
        amount=amount,
        price_type="live_quote",
        source=provider,
        fetched_at=observed_at,
        status="live_search_result",
        provider=provider,
        observed_at=observed_at,
        price_unit=price_unit,
        bookable=False,
        note=note,
    )


def _previous_quote(
    *,
    amount: Decimal | None,
    provider: str,
    observed_at: datetime,
    price_unit: str,
    note: str,
    sample_count: int | None = None,
) -> PriceQuote:
    assert amount is not None
    return PriceQuote(
        amount=amount,
        price_type="estimate",
        source="price_history",
        fetched_at=datetime.now(UTC),
        status="previous",
        provider=provider,
        observed_at=observed_at,
        price_unit=price_unit,
        sample_count=sample_count,
        bookable=False,
        note=note,
    )


def _unavailable_quote(
    *,
    provider: str,
    observed_at: datetime,
    price_unit: str,
    note: str = NO_MATCH_NOTE,
) -> PriceQuote:
    return PriceQuote(
        amount=None,
        price_type="unknown",
        source=provider,
        fetched_at=observed_at,
        status="unavailable",
        provider=provider,
        observed_at=observed_at,
        price_unit=price_unit,
        bookable=False,
        note=note,
    )


def _quote_has_number(quote: PriceQuote) -> bool:
    return quote.amount is not None or (
        quote.amount_min is not None and quote.amount_max is not None
    )


def _price_bounds(quote: PriceQuote) -> tuple[Decimal | None, Decimal | None]:
    if quote.amount_min is not None and quote.amount_max is not None:
        return quote.amount_min, quote.amount_max
    return quote.amount, quote.amount


def _nightly_from_total(total: PriceQuote, *, nights: int) -> PriceQuote:
    amount = total.amount / nights if total.amount is not None else None
    minimum = total.amount_min / nights if total.amount_min is not None else None
    maximum = total.amount_max / nights if total.amount_max is not None else None
    return total.model_copy(
        update={
            "amount": amount,
            "amount_min": minimum,
            "amount_max": maximum,
            "price_unit": "one room per night",
        }
    )


def _hotel_bounds(hotels: list[HotelOption], plan: FareEstimatePlan) -> tuple[Decimal, Decimal]:
    bounds = [_price_bounds(item.total_price) for item in hotels]
    known = [(low, high) for low, high in bounds if low is not None and high is not None]
    if not known:
        return plan.hotel_total_min, plan.hotel_total_max
    return min(item[0] for item in known), max(item[1] for item in known)


def _source_price_type(
    options: list[TransportOption],
) -> Literal["live_quote", "estimate", "unknown"]:
    return (
        "live_quote"
        if any(item.price.price_type == "live_quote" for item in options)
        else "estimate"
        if any(item.price.price_type == "estimate" for item in options)
        else "unknown"
    )


def _hotel_source_price_type(
    options: list[HotelOption],
) -> Literal["live_quote", "estimate", "unknown"]:
    return (
        "live_quote"
        if any(item.nightly_price.price_type == "live_quote" for item in options)
        else "estimate"
        if any(item.nightly_price.price_type == "estimate" for item in options)
        else "unknown"
    )

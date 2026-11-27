import asyncio
import csv
import json
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache
from heapq import nsmallest
from pathlib import Path
from typing import Literal

from app.integrations.maps_provider import GeoPoint
from app.schemas.common import PriceQuote
from app.schemas.transport import ConnectingRoutes, ConnectionAlternative, RouteLeg, TransportOption
from app.schemas.trip import TripRequirements

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
Point = tuple[float, float]
Geocoder = Callable[[str], Awaitable[GeoPoint | None]]


@dataclass(frozen=True, slots=True)
class Hub:
    city: str
    name: str
    code: str
    aliases: frozenset[str]
    point: Point | None
    rail_transfer_city: str | None = None
    rail_fallback_codes: tuple[str, ...] = ()
    curated: bool = False


def _city_key(value: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", value.split(",", 1)[0]).strip().casefold()


@lru_cache(maxsize=2)
def _hubs(mode: Literal["flight", "train"]) -> tuple[Hub, ...]:
    is_air = mode == "flight"
    filename = "city_airports.json" if is_air else "city_stations.json"
    rows = json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))
    snapshot_file = "connection_airports.csv" if is_air else "connection_stations.csv"
    with (DATA_DIR / snapshot_file).open(encoding="utf-8", newline="") as stream:
        snapshot = {row["code"]: row for row in csv.DictReader(stream)}
    output = []
    for row in rows:
        city = row["city"]
        code = row["iata_code" if is_air else "station_code"]
        # Legacy nearest_airport_for aliases can describe a different city.
        aliases = row.get("local_aliases", []) if is_air else row["station_available_for"]
        record = snapshot.pop(code, None)
        point = (
            (float(row["latitude"]), float(row["longitude"]))
            if row.get("latitude") is not None and row.get("longitude") is not None
            else (float(record["latitude"]), float(record["longitude"])) if record else None
        )
        output.append(
            Hub(
                city=city,
                code=code,
                name=row.get("name", f"{city} {'Airport' if is_air else 'Railway Station'}"),
                aliases=frozenset(_city_key(item) for item in [city, code, *aliases]),
                point=point,
                rail_transfer_city=row.get("rail_transfer_city"),
                rail_fallback_codes=tuple(row.get("rail_fallback_codes", ())),
                curated=True,
            )
        )
    for code, record in snapshot.items():
        city, name = record["city"], record["name"]
        if not is_air:
            city = re.sub(r"\s+(?:JN\.?|JUNCTION|RAILWAY STATION)$", "", city, flags=re.I)
        output.append(Hub(
            city=city,
            name=name,
            code=code,
            aliases=frozenset(_city_key(item) for item in (city, name, code)),
            point=(float(record["latitude"]), float(record["longitude"])),
        ))
    return tuple(output)


def _local(hubs: tuple[Hub, ...], city: str) -> Hub | None:
    key = _city_key(city)
    matches = [hub for hub in hubs if key in hub.aliases]
    preferred = next((hub for hub in matches if hub.curated or hub.code.casefold() == key), None)
    return preferred or (matches[0] if len(matches) == 1 else None)


def local_hub_code(mode: Literal["flight", "train"], city: str) -> str | None:
    hub = _local(_hubs(mode), city)
    return hub.code if hub else None


def _distance(a: Point, b: Point) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = math.sin((lat2 - lat1) / 2) ** 2
    h += math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1.0, h)))


def _nearby(
    hubs: tuple[Hub, ...], point: Point | None, *, radius: int, omit: str | None = None
) -> list[tuple[Hub, Decimal]]:
    if point is None:
        return []
    distances = (
        (_distance(point, hub.point), hub)
        for hub in hubs
        if hub.point is not None and hub.code != omit
    )
    ranked = nsmallest(3, distances, key=lambda item: (item[0], item[1].code))
    return [
        (hub, Decimal(str(round(distance, 1)))) for distance, hub in ranked
        if distance <= radius
    ]


async def build_connecting_routes(
    requirements: TripRequirements,
    legs: list[RouteLeg],
    *,
    fetched_at: datetime,
    geocode: Geocoder | None = None,
    transport_options: list[TransportOption] | None = None,
) -> list[ConnectingRoutes]:
    airports, stations = _hubs("flight"), _hubs("train")
    point_tasks: dict[str, asyncio.Task[GeoPoint | None]] = {}

    async def lookup(city: str) -> GeoPoint | None:
        if geocode is None:
            return None
        try:
            async with asyncio.timeout(3):
                return await geocode(city)
        except TimeoutError:
            return None

    async def point_for(city: str, airport: Hub | None, station: Hub | None) -> Point | None:
        mapped = (station.point if station else None) or (airport.point if airport else None)
        if mapped is not None or geocode is None:
            return mapped
        key = city.strip().casefold()
        if key not in point_tasks:
            point_tasks[key] = asyncio.create_task(lookup(city))
        point = await point_tasks[key]
        return (float(point.lat), float(point.lon)) if point is not None else None

    def segment(
        mode: Literal["flight", "train", "road"], origin: str, destination: str, day: date,
        *, origin_code: str | None = None, destination_code: str | None = None,
    ) -> TransportOption:
        return TransportOption(
            origin=origin,
            destination=destination,
            origin_hub_code=origin_code,
            destination_hub_code=destination_code,
            travel_date=day,
            mode=mode,
            provider="hub_catalog",
            price=PriceQuote(
                price_type="unknown",
                status="unavailable",
                source="hub_catalog",
                provider="hub_catalog",
                fetched_at=fetched_at,
                observed_at=fetched_at,
                price_unit="one route segment",
            ),
        )

    async def build_leg(leg: RouteLeg) -> ConnectingRoutes | None:
        origin, destination = leg.origin, leg.destination
        day = leg.travel_date or (leg.departure_at.date() if leg.departure_at else None)
        day = day or requirements.start_date
        if day is None:
            return None
        airport, station = _local(airports, destination), _local(stations, destination)
        start_air, start_rail = _local(airports, origin), _local(stations, origin)
        has_origin_airport, has_origin_station = start_air is not None, start_rail is not None
        direct_trains = [
            option for option in transport_options or []
            if option.mode == "train" and option.origin == origin and option.destination == destination
            and option.travel_date in (None, day)
        ]
        direct_train_found = any(
            option.availability != "unavailable"
            and (option.train_number or option.time_source == "search_result"
                 or option.availability == "listed_in_search")
            for option in direct_trains
        )
        try_rail_fallback = bool(station and not direct_train_found and (
            station.rail_fallback_codes
            or (transport_options is not None and not direct_trains)
            or any(option.availability == "unavailable" for option in direct_trains)
        ))
        if airport and station and start_air and start_rail and not try_rail_fallback:
            return None
        start_point, end_point = await asyncio.gather(
            point_for(origin, start_air, start_rail) if not (start_air and start_rail)
            else asyncio.sleep(0, result=None),
            point_for(destination, airport, station),
        )
        if not start_air:
            nearby = _nearby(airports, start_point, radius=350)
            start_air = nearby[0][0] if nearby else None
        if not start_rail:
            nearby = _nearby(stations, start_point, radius=150)
            start_rail = nearby[0][0] if nearby else None
        rail_candidates = _nearby(stations, end_point, radius=150)
        result = ConnectingRoutes(
            origin=origin, destination=destination,
            local_airport_code=airport.code if airport else None,
            local_station_code=station.code if station else None,
        )

        if start_air and (not airport or not has_origin_airport):
            candidates = _nearby(
                (airport,) if airport else airports, end_point, radius=350, omit=start_air.code,
            )
            for hub, distance in candidates:
                segments = []
                if _city_key(origin) not in start_air.aliases:
                    segments.append(segment("road", origin, start_air.name, day))
                segments.append(segment(
                    "flight", start_air.city, hub.city, day,
                    origin_code=start_air.code, destination_code=hub.code,
                ))
                transfer = _local(stations, hub.rail_transfer_city or hub.city)
                if transfer is None:
                    nearby = _nearby(stations, hub.point, radius=50)
                    transfer = nearby[0][0] if nearby else None
                target = station or (rail_candidates[0][0] if rail_candidates else None)
                fallback = segment("road", hub.name, destination, day)
                if not airport and transfer and target and transfer != target:
                    segments.extend((
                        segment("road", hub.name, transfer.name, day),
                        segment("train", transfer.city, target.city, day,
                                origin_code=transfer.code, destination_code=target.code),
                    ))
                    if not station:
                        segments.append(segment("road", target.name, destination, day))
                else:
                    segments.append(fallback)
                result.flights.append(ConnectionAlternative(
                    hub_code=hub.code, hub_name=hub.name, distance_to_destination_km=distance,
                    segments=segments, road_fallback=fallback,
                ))

        if start_rail and (not station or not has_origin_station or try_rail_fallback):
            if try_rail_fallback and station:
                fallback_hubs = (
                    tuple(hub for hub in stations if hub.code in station.rail_fallback_codes)
                    if station.rail_fallback_codes
                    else tuple(hub for hub in stations if hub.curated and hub.code != station.code)
                )
                candidates = _nearby(
                    fallback_hubs, end_point, radius=150, omit=start_rail.code,
                )
            else:
                candidates = _nearby(
                    (station,) if station else stations, end_point, radius=150, omit=start_rail.code,
                )
            for hub, distance in candidates:
                segments = []
                if _city_key(origin) not in start_rail.aliases:
                    segments.append(segment("road", origin, start_rail.name, day))
                fallback = segment("road", hub.name, destination, day)
                segments.extend((
                    segment("train", start_rail.city, hub.city, day,
                            origin_code=start_rail.code, destination_code=hub.code),
                    fallback,
                ))
                result.trains.append(ConnectionAlternative(
                    hub_code=hub.code, hub_name=hub.name, distance_to_destination_km=distance,
                    segments=segments, road_fallback=fallback,
                ))
        return result

    routes = await asyncio.gather(*(build_leg(leg) for leg in legs))
    return [route for route in routes if route is not None]

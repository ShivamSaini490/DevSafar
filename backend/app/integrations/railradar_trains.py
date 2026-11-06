import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.core.security import utc_now
from app.integrations.base import ProviderFailure, SafeProviderHttpClient
from app.utils.datetime_utils import INDIA_TIME_ZONE

_STATIONS_PATH = Path(__file__).resolve().parents[1] / "data" / "city_stations.json"


class _LooseModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _TrainIdentity(_LooseModel):
    number: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    type: str | None = None


class _TrainStop(_LooseModel):
    code: str
    departure: str | None = None
    arrival: str | None = None


class _TrainRow(_LooseModel):
    train: _TrainIdentity
    from_: _TrainStop = Field(alias="from")
    to: _TrainStop
    distance: Decimal | None = Field(default=None, ge=0)
    duration: int = Field(ge=0)


class _BetweenData(_LooseModel):
    trains: list[_TrainRow]
    count: int = Field(ge=0)


class _BetweenResponse(_LooseModel):
    success: bool
    data: _BetweenData


@dataclass(frozen=True, slots=True)
class TrainCandidate:
    train_number: str
    train_name: str
    train_type: str | None
    duration_minutes: int
    distance_km: Decimal | None
    departure_at: datetime | None
    arrival_at: datetime | None


@dataclass(frozen=True, slots=True)
class TrainProviderResult:
    observed_at: datetime
    candidates: tuple[TrainCandidate, ...]

    @property
    def empty(self) -> bool:
        return not self.candidates


@lru_cache(maxsize=1)
def station_codes() -> dict[str, str]:
    payload = json.loads(_STATIONS_PATH.read_text(encoding="utf-8"))
    return {
        str(alias).strip().casefold(): str(item["station_code"]).strip().upper()
        for item in payload
        for alias in item["station_available_for"]
        if item.get("station_code")
    }


def resolve_station_code(place: str) -> str | None:
    return station_codes().get(place.strip().casefold())


class RailRadarTrainsProvider:
    """Verified schedule discovery only; current public docs omit fare response fields."""

    name = "RailRadar"

    def __init__(self, settings: Settings, http: SafeProviderHttpClient) -> None:
        self.settings = settings
        self.http = http

    async def search_between(
        self,
        *,
        source: str,
        destination: str,
        journey_date: date,
    ) -> TrainProviderResult:
        if not self.settings.railradar_configured:
            raise ProviderFailure("request_error", "RailRadar is disabled or missing a key")
        assert self.settings.rail_radar_api_key is not None
        key = self.settings.rail_radar_api_key.get_secret_value()
        response = await self.http.get_json(
            provider=self.name,
            url=(f"{self.settings.railradar_base_url}/v1/trains/between/{source}/{destination}"),
            params={"date": journey_date.isoformat()},
            headers={"Authorization": f"Bearer {key}"},
            response_model=_BetweenResponse,
            secret_values=(key,),
        )
        if not response.success:
            raise ProviderFailure("schema_mismatch", "RailRadar returned unsuccessful data")
        if response.data.count != len(response.data.trains):
            raise ProviderFailure("schema_mismatch", "RailRadar count did not match rows")
        candidates = tuple(_candidate(row, journey_date) for row in response.data.trains)
        return TrainProviderResult(observed_at=utc_now(), candidates=candidates)


def _candidate(row: _TrainRow, journey_date: date) -> TrainCandidate:
    departure_at = _clock_on_date(row.from_.departure, journey_date)
    arrival_at = (
        departure_at + timedelta(minutes=row.duration) if departure_at is not None else None
    )
    return TrainCandidate(
        train_number=row.train.number,
        train_name=row.train.name,
        train_type=row.train.type,
        duration_minutes=row.duration,
        distance_km=row.distance,
        departure_at=departure_at,
        arrival_at=arrival_at,
    )


def _clock_on_date(value: str | None, day: date) -> datetime | None:
    if not value:
        return None
    try:
        parsed = time.fromisoformat(value)
    except ValueError:
        return None
    return datetime.combine(day, parsed, tzinfo=INDIA_TIME_ZONE)

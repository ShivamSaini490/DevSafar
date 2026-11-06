from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, RootModel

from app.core.config import Settings
from app.core.security import utc_now
from app.integrations.base import ProviderFailure, SafeProviderHttpClient


class _LooseModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Service(_LooseModel):
    operator: str | None = None
    serviceName: str | None = None
    busType: str | None = None


class _Schedule(_LooseModel):
    departureTime: str | None = None
    arrivalTime: str | None = None


class _Fare(_LooseModel):
    amount: Decimal | str | float | int | None = None
    currency: str | None = None


class _Seats(_LooseModel):
    status: str | None = None
    count: int | None = None


class _BusRow(_LooseModel):
    service: _Service
    schedule: _Schedule
    durationMinutes: int | None = None
    fare: _Fare
    seatAvailability: _Seats | None = None


class _BusRows(RootModel[list[_BusRow]]):
    pass


@dataclass(frozen=True, slots=True)
class BusCandidate:
    amount: Decimal
    operator: str | None
    service_name: str | None
    bus_type: str | None
    duration_minutes: int | None
    departure_time: str | None
    arrival_time: str | None
    seat_status: str | None
    seat_count: int | None


@dataclass(frozen=True, slots=True)
class BusProviderResult:
    observed_at: datetime
    candidates: tuple[BusCandidate, ...]

    @property
    def empty(self) -> bool:
        return not self.candidates


class ApifyBusProvider:
    name = "Apify redBus (unofficial)"
    actor_id = "maximedupre~redbus"

    def __init__(self, settings: Settings, http: SafeProviderHttpClient) -> None:
        self.settings = settings
        self.http = http

    async def search(
        self,
        *,
        origin: str,
        destination: str,
        travel_date: date,
    ) -> BusProviderResult:
        if not self.settings.apify_bus_configured:
            raise ProviderFailure(
                "request_error", "Apify bus provider is disabled or missing a key"
            )
        assert self.settings.apify_api_key is not None
        key = self.settings.apify_api_key.get_secret_value()
        rows = await self.http.post_json(
            provider=self.name,
            url=(
                f"{self.settings.apify_base_url}/v2/actors/{self.actor_id}/"
                "run-sync-get-dataset-items"
            ),
            params={"format": "json", "clean": "true", "maxItems": 20},
            headers={"Authorization": f"Bearer {key}"},
            json_body={
                "market": "in",
                "origin": origin,
                "destination": destination,
                "travelDate": travel_date.isoformat(),
            },
            response_model=_BusRows,
            secret_values=(key,),
        )
        candidates: list[BusCandidate] = []
        for row in rows.root:
            amount = _positive_decimal(row.fare.amount)
            if amount is None:
                continue
            if (row.fare.currency or "").upper() != "INR":
                continue
            seats = row.seatAvailability
            candidates.append(
                BusCandidate(
                    amount=amount,
                    operator=row.service.operator,
                    service_name=row.service.serviceName,
                    bus_type=row.service.busType,
                    duration_minutes=row.durationMinutes,
                    departure_time=row.schedule.departureTime,
                    arrival_time=row.schedule.arrivalTime,
                    seat_status=seats.status if seats else None,
                    seat_count=seats.count if seats else None,
                )
            )
        if rows.root and not candidates:
            raise ProviderFailure(
                "schema_mismatch", "Apify returned listings without valid INR fares"
            )
        candidates.sort(key=lambda item: item.amount)
        return BusProviderResult(observed_at=utc_now(), candidates=tuple(candidates))


def _positive_decimal(value: object) -> Decimal | None:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return amount.quantize(Decimal("0.01")) if amount > 0 else None

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import PriceQuote, StrictSchema

TransportMode = Literal["flight", "train", "bus", "road", "unknown"]
TimeSource = Literal["search_result", "osrm", "formula"]


class DrivingSegment(StrictSchema):
    starts_at: datetime
    ends_at: datetime


class FlightSearchAlternative(StrictSchema):
    airline: str | None = None
    amount: Decimal = Field(gt=0)
    total_duration_minutes: int | None = Field(default=None, ge=0)
    stops: int = Field(default=0, ge=0)
    departure_time: str | None = None
    arrival_time: str | None = None
    time_source: Literal["search_result"] = "search_result"
    note: str = "Provider display data from a search result, not a confirmed schedule."


class SurfaceSearchAlternative(StrictSchema):
    provider: str
    amount: Decimal | None = Field(default=None, ge=0)
    train_number: str | None = None
    train_name: str | None = None
    operator: str | None = None
    service_name: str | None = None
    service_type: str | None = None
    duration_minutes: int | None = Field(default=None, ge=0)
    departure_time: str | None = None
    arrival_time: str | None = None
    seat_status: str | None = None
    seat_count: int | None = Field(default=None, ge=0)
    note: str = "Provider display data from a search result, not a confirmed schedule."


class RouteLeg(StrictSchema):
    origin: str
    destination: str
    mode: TransportMode = "unknown"
    duration_minutes: int | None = Field(default=None, ge=0)
    duration_minutes_min: int | None = Field(default=None, ge=0)
    duration_minutes_max: int | None = Field(default=None, ge=0)
    duration_source: str | None = None
    travel_date: date | None = None
    time_source: TimeSource | None = None
    airline: str | None = None
    stops: int | None = Field(default=None, ge=0)
    distance_km: Decimal | None = Field(default=None, ge=0)
    great_circle_distance_km: Decimal | None = Field(default=None, ge=0)
    departure_at: datetime | None = None
    arrival_at: datetime | None = None
    overnight_stops: int = Field(default=0, ge=0)
    driving_segments: list[DrivingSegment] = Field(default_factory=list)
    price: PriceQuote

    @model_validator(mode="after")
    def validate_duration_range(self) -> "RouteLeg":
        _validate_duration_range(self.duration_minutes_min, self.duration_minutes_max)
        return self


class TransportOption(StrictSchema):
    origin: str
    destination: str
    origin_hub_code: str | None = Field(default=None, exclude_if=lambda value: value is None)
    destination_hub_code: str | None = Field(default=None, exclude_if=lambda value: value is None)
    mode: TransportMode
    provider: str
    duration_minutes: int | None = Field(default=None, ge=0)
    duration_minutes_min: int | None = Field(default=None, ge=0)
    duration_minutes_max: int | None = Field(default=None, ge=0)
    travel_date: date | None = None
    departure_at: datetime | None = None
    arrival_at: datetime | None = None
    time_source: TimeSource | None = None
    airline: str | None = None
    train_number: str | None = None
    train_name: str | None = None
    travel_class: str | None = None
    quota_code: str | None = None
    operator: str | None = None
    service_name: str | None = None
    service_type: str | None = None
    seat_status: str | None = None
    seat_count: int | None = Field(default=None, ge=0)
    stops: int | None = Field(default=None, ge=0)
    distance_km: Decimal | None = Field(default=None, ge=0)
    price: PriceQuote
    availability: Literal["listed_in_search", "unavailable", "unknown"] = "unknown"
    note: str | None = Field(default=None, min_length=1, max_length=300)
    alternatives: list[FlightSearchAlternative] = Field(default_factory=list)
    service_alternatives: list[SurfaceSearchAlternative] = Field(default_factory=list)


    @field_validator("availability", mode="before")
    @classmethod
    def normalize_legacy_availability(cls, value: object) -> object:
        return "listed_in_search" if value == "available" else value

    @model_validator(mode="after")
    def validate_duration_range(self) -> "TransportOption":
        _validate_duration_range(self.duration_minutes_min, self.duration_minutes_max)
        return self


class ConnectionAlternative(StrictSchema):
    hub_code: str
    hub_name: str
    distance_to_destination_km: Decimal = Field(ge=0)
    segments: list[TransportOption]
    road_fallback: TransportOption


class ConnectingRoutes(StrictSchema):
    origin: str
    destination: str
    local_airport_code: str | None = None
    local_station_code: str | None = None
    flights: list[ConnectionAlternative] = Field(default_factory=list)
    trains: list[ConnectionAlternative] = Field(default_factory=list)


def _validate_duration_range(minimum: int | None, maximum: int | None) -> None:
    if (minimum is None) != (maximum is None):
        raise ValueError("Duration ranges require both minimum and maximum")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError("Minimum duration cannot exceed maximum duration")

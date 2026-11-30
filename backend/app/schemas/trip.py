import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, HttpUrl, field_validator, model_validator

from app.i18n.messages import Language, NoticeCode, NoticeSeverity
from app.schemas.attraction import AttractionOption
from app.schemas.budget import BudgetBreakdown
from app.schemas.common import BookingLink, DataSource, PriceQuote, StrictSchema
from app.schemas.hotel import HotelOption, HotelPriceSummary, summarize_hotel_prices
from app.schemas.itinerary import ItineraryDay
from app.schemas.transport import ConnectingRoutes, RouteLeg, TransportOption
from app.utils.datetime_utils import INDIA_TIME_ZONE

TripStatus = Literal["needs_clarification", "completed", "failed"]
TripType = Literal["one_way", "round_trip"]
TripTypeReason = Literal[
    "explicit_return",
    "return_date",
    "return_deadline",
    "stay_duration",
    "explicit_one_way",
    "default_one_way",
]
TravelMode = Literal["train", "flight", "bus", "road"]
TravelPriority = Literal["cheapest", "fastest"]
TripFocusKind = Literal["budget", "mode"]
LookupKind = Literal["transport", "hotels", "weather", "attractions"]
BudgetFit = Literal["within_budget", "possibly_within_budget", "over_budget", "unknown"]


def canonical_place_name(value: str) -> str:
    cleaned = " ".join(value.split())
    if cleaned.casefold() == "pondicherry":
        return "Puducherry"
    return cleaned


def canonical_place_name_for_comparison(value: str) -> str:
    cleaned = " ".join(value.split())
    replacements = {
        "pondicherry": "Puducherry",
        "puducherry": "Puducherry",
        "rameshwaram": "Rameswaram",
        "rameswaram": "Rameswaram",
    }
    return re.sub(
        r"\b(?:pondicherry|puducherry|rameshwaram|rameswaram)\b",
        lambda match: replacements[match.group(0).casefold()],
        cleaned,
        flags=re.IGNORECASE,
    )


class TripRequirements(StrictSchema):
    origin: str | None = None
    destinations: list[str] = Field(default_factory=list)
    start_date: date | None = None
    end_date: date | None = None
    travelers: int = Field(default=1, ge=1, le=20)
    budget: Decimal | None = Field(default=None, ge=0)
    return_deadline: datetime | None = None
    return_to_origin: bool | None = None
    trip_type: TripType = "one_way"
    trip_type_reason: TripTypeReason = "default_one_way"
    language: Language = "en"
    preferred_modes: list[TravelMode] = Field(default_factory=list)
    priority: TravelPriority | None = None
    stay_nights: int | None = Field(default=None, ge=0, le=365)
    preferences: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def populate_smart_intent_defaults(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        if "trip_type" not in payload:
            return_to_origin = payload.get("return_to_origin")
            payload["trip_type"] = "round_trip" if return_to_origin is True else "one_way"
            payload["trip_type_reason"] = (
                "explicit_return"
                if return_to_origin is True
                else "explicit_one_way"
                if return_to_origin is False
                else "default_one_way"
            )
        payload.setdefault("language", "en")
        payload.setdefault("preferred_modes", [])
        payload.setdefault("priority", None)
        payload.setdefault("stay_nights", None)
        return payload

    @field_validator("origin")
    @classmethod
    def normalize_origin(cls, value: str | None) -> str | None:
        return canonical_place_name(value) if value is not None else None

    @field_validator("destinations")
    @classmethod
    def normalize_destinations(cls, values: list[str]) -> list[str]:
        return [canonical_place_name(value) for value in values]

    @field_validator("return_deadline")
    @classmethod
    def normalize_deadline(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=INDIA_TIME_ZONE)
        return value


class FocusedLookup(StrictSchema):
    kind: LookupKind
    requirements: TripRequirements


class DestinationTip(StrictSchema):
    title: str = Field(min_length=1, max_length=200)
    snippet: str = Field(min_length=1, max_length=300)
    source_url: HttpUrl
    updated_at: date


class Notice(StrictSchema):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: NoticeCode
    severity: NoticeSeverity
    message: str = Field(min_length=1, max_length=500)


class ModeBudgetFit(StrictSchema):
    transport: BudgetFit
    trip: BudgetFit
    remaining_after_transport_min: Decimal | None = Field(default=None, ge=0)
    remaining_after_transport_max: Decimal | None = Field(default=None, ge=0)


class ModeComparison(StrictSchema):
    mode: Literal["road", "train", "bus", "flight"]
    duration_minutes_min: int | None = Field(default=None, ge=0)
    duration_minutes_max: int | None = Field(default=None, ge=0)
    transport_price: PriceQuote
    total_price: PriceQuote
    meets_deadline_estimate: bool | None = None
    recommended: bool | None = None
    notes: list[str] = Field(default_factory=list)
    mixed_confidence: bool = False
    budget_fit: ModeBudgetFit | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def validate_duration_range(self) -> "ModeComparison":
        if (self.duration_minutes_min is None) != (self.duration_minutes_max is None):
            raise ValueError("Mode duration ranges require both minimum and maximum")
        if (
            self.duration_minutes_min is not None
            and self.duration_minutes_max is not None
            and self.duration_minutes_min > self.duration_minutes_max
        ):
            raise ValueError("Mode minimum duration cannot exceed maximum")
        return self


class WeatherForecast(StrictSchema):
    destination: str = Field(min_length=1, max_length=200)
    date: date
    summary: str = Field(min_length=1, max_length=300)
    temperature_min_c: Decimal | None = None
    temperature_max_c: Decimal | None = None
    rain_chance_percent: int | None = Field(default=None, ge=0, le=100)
    precipitation_mm: Decimal | None = Field(default=None, ge=0)
    source: str = Field(min_length=1, max_length=100)
    observed_at: datetime
    status: Literal["live_search_result", "unavailable", "stale_snapshot"]
    note: str | None = Field(default=None, min_length=1, max_length=300)


class TripResponseFocus(StrictSchema):
    kind: TripFocusKind
    modes: list[TravelMode]


class TripResponse(StrictSchema):
    trip_id: UUID
    status: TripStatus = Field(
        description=(
            "completed includes feasible and infeasible plans; failed is reserved for "
            "execution errors"
        )
    )
    requirements: TripRequirements
    assistant_reply: str | None = Field(
        default=None, min_length=1, max_length=1200, exclude_if=lambda value: value is None
    )
    pending_lookup: FocusedLookup | None = Field(default=None, exclude=True)
    response_focus: TripResponseFocus | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    trip_type: TripType = "one_way"
    trip_type_reason: TripTypeReason = "default_one_way"
    language: Language = "en"
    feasible: bool | None
    notices: list[Notice] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
    route_legs: list[RouteLeg] = Field(default_factory=list)
    transport_options: list[TransportOption] = Field(default_factory=list)
    connecting_routes: list[ConnectingRoutes] = Field(
        default_factory=list, exclude_if=lambda routes: not routes
    )
    hotels: list[HotelOption] = Field(default_factory=list)
    hotel_price_summaries: list[HotelPriceSummary] = Field(
        default_factory=list, exclude_if=lambda summaries: not summaries
    )
    attractions: list[AttractionOption] = Field(default_factory=list)
    itinerary_days: list[ItineraryDay] = Field(default_factory=list)
    budget: BudgetBreakdown
    data_sources: list[DataSource] = Field(default_factory=list)
    destination_tips: list[DestinationTip] = Field(default_factory=list)
    booking_links: list[BookingLink] = Field(default_factory=list)
    mode_comparison: list[ModeComparison] = Field(default_factory=list)
    weather: list[WeatherForecast] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def populate_backward_compatible_intent_fields(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        requirements = payload.get("requirements")
        if isinstance(requirements, TripRequirements):
            normalized = requirements
            payload.setdefault("trip_type", normalized.trip_type)
            payload.setdefault("trip_type_reason", normalized.trip_type_reason)
            payload.setdefault("language", normalized.language)
        elif isinstance(requirements, dict):
            normalized = TripRequirements.model_validate(requirements)
            payload["requirements"] = normalized.model_dump()
            payload.setdefault("trip_type", normalized.trip_type)
            payload.setdefault("trip_type_reason", normalized.trip_type_reason)
            payload.setdefault("language", normalized.language)
        payload.setdefault("notices", [])
        payload.setdefault("weather", [])
        return payload

    @model_validator(mode="after")
    def populate_hotel_price_summaries(self) -> "TripResponse":
        if self.hotels and not self.hotel_price_summaries:
            self.hotel_price_summaries = summarize_hotel_prices(self.hotels)
        return self

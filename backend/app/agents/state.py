from datetime import datetime
from typing import NotRequired, TypedDict
from uuid import UUID

from app.core.tracing import ChatMode
from app.schemas.attraction import AttractionOption
from app.schemas.budget import BudgetBreakdown
from app.schemas.common import DataSource
from app.schemas.hotel import HotelOption
from app.schemas.itinerary import ItineraryDay
from app.schemas.transport import RouteLeg, TransportOption
from app.schemas.trip import (
    DestinationTip,
    FocusedLookup,
    LookupKind,
    ModeComparison,
    Notice,
    TripFocusKind,
    TripRequirements,
    TripResponse,
    TripStatus,
    WeatherForecast,
)
from app.services.fare_estimator import FareEstimatePlan
from app.services.price_engine import PriceEnrichment


class TravelState(TypedDict):
    trip_id: UUID
    chat_mode: ChatMode
    conversation_id: UUID | None
    user_prompt: str
    requirements: TripRequirements | None
    previous_trip: TripResponse | None
    pending_lookup: NotRequired[FocusedLookup | None]
    response_focus: NotRequired[TripFocusKind | None]
    lookup_kind: NotRequired[LookupKind]
    route_options: list[RouteLeg]
    planning_inputs: NotRequired[tuple[list[RouteLeg], datetime | None, datetime]]
    pricing_snapshot: NotRequired[tuple[FareEstimatePlan, PriceEnrichment] | None]
    transport_options: list[TransportOption]
    hotels: list[HotelOption]
    attractions: list[AttractionOption]
    destination_knowledge: list[DestinationTip]
    external_call_counts: dict[str, int]
    itinerary: list[ItineraryDay]
    budget_breakdown: BudgetBreakdown | None
    validation_errors: list[str]
    feasible: bool | None
    warnings: list[str]
    notices: list[Notice]
    assumptions: list[str]
    suggested_followups: list[str]
    mode_comparison: list[ModeComparison]
    retry_count: int
    status: TripStatus
    provider_sources: list[DataSource]
    weather: list[WeatherForecast]
    fetched_at: datetime | None
    final_response: TripResponse | None

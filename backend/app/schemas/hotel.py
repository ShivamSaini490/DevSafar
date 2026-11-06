
from datetime import date
from typing import Literal

from pydantic import field_validator

from app.schemas.common import PriceQuote, StrictSchema


class HotelOption(StrictSchema):
    destination: str
    name: str
    check_in: date
    check_out: date
    nightly_price: PriceQuote
    total_price: PriceQuote
    availability: Literal["listed_in_search", "unavailable", "unknown"] = "unknown"
    tier: Literal["budget", "standard", "comfort"] | None = None
    tier_method: Literal["price_percentile", "ranked_price_fallback"] | None = None
    tier_percentile: int | None = None
    property_type: str | None = None
    note: str | None = None

    @field_validator("availability", mode="before")
    @classmethod
    def normalize_legacy_availability(cls, value: object) -> object:
        return "listed_in_search" if value == "available" else value

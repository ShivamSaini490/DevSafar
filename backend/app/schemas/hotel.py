
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import PriceQuote, PriceType, StrictSchema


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


HotelPriceBasis = Literal["search_results", "recorded_rates", "estimate"]


class HotelPriceSummary(StrictSchema):
    destination: str
    check_in: date
    check_out: date
    average_nightly: Decimal | None = None
    minimum_nightly: Decimal | None = None
    maximum_nightly: Decimal | None = None
    sample_count: int = 0
    basis: HotelPriceBasis | None = None
    price_type: PriceType = "unknown"
    sources: list[str] = Field(default_factory=list)
    observed_at: datetime | None = None
    fetched_at: datetime | None = None


def summarize_hotel_prices(hotels: list[HotelOption]) -> list[HotelPriceSummary]:
    stays: dict[tuple[str, date, date], list[HotelOption]] = {}
    for hotel in hotels:
        stays.setdefault((hotel.destination.casefold(), hotel.check_in, hotel.check_out), []).append(
            hotel
        )

    summaries = []
    tiers: dict[HotelPriceBasis, set[str]] = {
        "search_results": {"live_search_result"},
        "recorded_rates": {"previous", "estimated"},
        "estimate": {"formula_estimate"},
    }
    for (_, check_in, check_out), options in stays.items():
        summary = HotelPriceSummary(
            destination=options[0].destination, check_in=check_in, check_out=check_out
        )
        for basis, statuses in tiers.items():
            quotes: dict[str, PriceQuote] = {}
            for item in options:
                if item.nightly_price.status in statuses and item.availability != "unavailable":
                    quotes.setdefault(item.name.strip().casefold(), item.nightly_price)
            if not quotes:
                continue
            lows: list[Decimal] = []
            highs: list[Decimal] = []
            points: list[Decimal] = []
            for quote in quotes.values():
                low = quote.amount_min if quote.amount_min is not None else quote.amount
                high = quote.amount_max if quote.amount_max is not None else quote.amount
                if low is not None and high is not None:
                    lows.append(low)
                    highs.append(high)
                    points.append(quote.amount if quote.amount is not None else (low + high) / 2)
            if not points:
                continue
            summary.average_nightly = (sum(points, Decimal(0)) / len(points)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            summary.minimum_nightly = min(lows)
            summary.maximum_nightly = max(highs)
            summary.sample_count = len(points)
            summary.basis = basis
            summary.price_type = "estimate"
            summary.sources = sorted({quote.provider for quote in quotes.values()})
            summary.observed_at = min(quote.observed_at for quote in quotes.values())
            summary.fetched_at = min(quote.fetched_at for quote in quotes.values())
            break
        summaries.append(summary)
    return summaries

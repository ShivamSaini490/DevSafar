from datetime import date, datetime
from decimal import Decimal

import pytest

from app.core.config import LEGACY_BOOKING_HOSTS, Settings
from app.integrations.base import StubHotelProvider
from app.integrations.booking_provider import BOOKING_NOTICE, FLIGHT_NOTICE
from app.schemas.common import BookingLink, PriceQuote
from app.schemas.hotel import HotelOption, summarize_hotel_prices
from app.schemas.transport import RouteLeg
from app.schemas.trip import TripRequirements
from app.services.booking_service import BookingService
from app.utils.datetime_utils import INDIA_TIME_ZONE


def _requirements() -> TripRequirements:
    return TripRequirements(
        origin="Hyderabad<script>alert(1)</script>",
        destinations=["Vijayawada"],
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 2),
    )


def _road_leg() -> RouteLeg:
    fetched_at = datetime(2026, 10, 30, tzinfo=INDIA_TIME_ZONE)
    return RouteLeg(
        origin="Hyderabad<script>alert(1)</script>",
        destination="Vijayawada",
        mode="road",
        duration_minutes=220,
        departure_at=datetime(2026, 11, 1, 6, 0, tzinfo=INDIA_TIME_ZONE),
        arrival_at=datetime(2026, 11, 1, 9, 40, tzinfo=INDIA_TIME_ZONE),
        price=PriceQuote(
            amount=None,
            price_type="unknown",
            source="stub",
            fetched_at=fetched_at,
        ),
    )


def _hotel() -> HotelOption:
    fetched_at = datetime(2026, 10, 30, tzinfo=INDIA_TIME_ZONE)
    nightly = PriceQuote(
        amount=1500,
        price_type="estimate",
        source="stub",
        fetched_at=fetched_at,
    )
    return HotelOption(
        destination="Vijayawada",
        name="Estimated stay budget in Vijayawada (no live hotel data)",
        check_in=date(2026, 11, 1),
        check_out=date(2026, 11, 2),
        nightly_price=nightly,
        total_price=nightly,
        availability="unknown",
    )


def test_road_plan_gets_validated_transport_alternatives_and_hotel_search(
    settings: Settings,
) -> None:
    links = BookingService(settings).build(_requirements(), [_road_leg()], [_hotel()])

    assert {
        mode: [link.provider for link in links if link.mode == mode]
        for mode in ("train", "bus", "flight", "hotel")
    } == {
        "train": ["IRCTC", "MakeMyTrip"],
        "bus": ["AbhiBus", "redBus"],
        "flight": ["Skyscanner", "Paytm", "Flipkart / Cleartrip", "MakeMyTrip", "ixigo"],
        "hotel": ["Goibibo", "OYO", "MakeMyTrip", "ixigo", "Booking.com"],
    }
    assert all(link.link_type == "search_page" for link in links)
    assert all(link.price_known is False for link in links)
    assert all(link.destination == "Vijayawada" for link in links)
    assert all(link.date == date(2026, 11, 1) for link in links)
    assert all("<script>" not in str(link.url) for link in links)
    assert all(link.url.query is None for link in links)
    transport_links = [link for link in links if link.mode != "hotel"]
    assert all(link.leg_index == 0 and link.stay_index is None for link in transport_links)
    assert all(link.origin == _road_leg().origin for link in transport_links)
    assert all(link.check_in is None and link.check_out is None for link in transport_links)
    flight_links = [link for link in links if link.mode == "flight"]
    assert all(link.note == FLIGHT_NOTICE for link in flight_links)
    hotel_link = next(link for link in links if link.mode == "hotel")
    assert hotel_link.origin is None
    assert hotel_link.leg_index is None
    assert hotel_link.stay_index == 0
    assert hotel_link.check_in == date(2026, 11, 1)
    assert hotel_link.check_out == date(2026, 11, 2)
    assert hotel_link.note == BOOKING_NOTICE


def test_hotel_links_exist_without_a_hotel_quote(settings: Settings) -> None:
    legacy = settings.model_copy(update={"booking_allowed_hosts": LEGACY_BOOKING_HOSTS})
    links = BookingService(legacy).build(_requirements(), [], [])
    assert len(links) == 5
    assert all(link.check_in is None and link.check_out is None for link in links)

    limited = settings.model_copy(update={"booking_allowed_hosts": "www.booking.com"})
    links = BookingService(limited).build(_requirements(), [_road_leg()], [_hotel()])
    assert [link.provider for link in links] == ["Booking.com"]


def test_same_day_hotel_summary_uses_nightly_estimates_and_keeps_stays_separate() -> None:
    hotel = _hotel()
    rate_only = hotel.model_copy(
        update={
            "check_out": hotel.check_in,
            "total_price": _road_leg().price,
            "nightly_price": PriceQuote(
                amount_min=800, amount_max=1200, price_type="estimate",
                source="tier_assumption", fetched_at=hotel.nightly_price.fetched_at,
            ),
        }
    )
    second = rate_only.model_copy(update={"name": "Second hotel", "nightly_price": hotel.nightly_price})
    unknown = rate_only.model_copy(update={"name": "Unknown rate", "nightly_price": _road_leg().price})
    first, other_stay = summarize_hotel_prices([rate_only, second, second, unknown, hotel])
    assert first.average_nightly == Decimal("1250.00")
    assert first.minimum_nightly == 800 and first.maximum_nightly == 1500
    assert first.sample_count == 2 and first.basis == "estimate"
    assert other_stay.average_nightly == 1500
    assert summarize_hotel_prices([unknown])[0].average_nightly is None


def test_hotel_search_average_excludes_formulas() -> None:
    hotel = _hotel()
    live = hotel.model_copy(
        update={
            "name": "Search listing",
            "availability": "listed_in_search",
            "nightly_price": PriceQuote(
                amount=1100, price_type="live_quote", source="hotel search",
                fetched_at=hotel.nightly_price.fetched_at,
            ),
        }
    )
    summary, = summarize_hotel_prices([hotel, live])
    assert summary.average_nightly == 1100
    assert summary.sample_count == 1 and summary.basis == "search_results"
    assert summary.price_type == "estimate"
    assert summary.fetched_at == live.nightly_price.fetched_at
    assert summary.sources == ["hotel search"]


class FakeBadProvider:
    def __init__(self, url: str) -> None:
        self.url = url

    def links(
        self,
        requirements: TripRequirements,
        route_legs: list[RouteLeg],
        hotels: list[HotelOption],
    ) -> list[BookingLink]:
        del requirements, route_legs, hotels
        return [
            BookingLink.model_validate(
                {
                    "provider": "bad",
                    "mode": "train",
                    "label": "Unsafe link",
                    "url": self.url,
                    "origin": "Hyderabad",
                    "destination": "Vijayawada",
                    "date": "2026-11-01",
                    "leg_index": 0,
                    "link_type": "search_page",
                    "price_known": False,
                    "note": BOOKING_NOTICE,
                }
            )
        ]


class FakeDuplicateProvider:
    def links(
        self,
        requirements: TripRequirements,
        route_legs: list[RouteLeg],
        hotels: list[HotelOption],
    ) -> list[BookingLink]:
        del requirements, route_legs, hotels
        payload = {
            "provider": "IRCTC",
            "mode": "train",
            "label": "Search trains on IRCTC",
            "url": "https://www.irctc.co.in/nget/train-search",
            "origin": "Hyderabad",
            "destination": "Vijayawada",
            "date": "2026-11-01",
            "leg_index": 0,
            "link_type": "search_page",
            "price_known": False,
            "note": BOOKING_NOTICE,
        }
        return [BookingLink.model_validate(payload), BookingLink.model_validate(payload)]


@pytest.mark.parametrize(
    "url",
    ["http://www.irctc.co.in/nget/train-search", "https://evil.example/search"],
)
def test_booking_service_rejects_non_https_or_non_allowlisted_urls(
    settings: Settings,
    url: str,
) -> None:
    service = BookingService(settings, provider=FakeBadProvider(url))

    with pytest.raises(ValueError):
        service.build(_requirements(), [_road_leg()], [_hotel()])


def test_booking_service_deduplicates_identical_grouped_links(
    settings: Settings,
) -> None:
    links = BookingService(settings, provider=FakeDuplicateProvider()).build(
        _requirements(),
        [_road_leg()],
        [_hotel()],
    )

    assert len(links) == 1
    assert links[0].leg_index == 0


@pytest.mark.asyncio
async def test_stub_hotel_uses_user_visible_estimate_name() -> None:
    options = await StubHotelProvider(
        datetime(2026, 10, 30, tzinfo=INDIA_TIME_ZONE)
    ).options(_requirements())

    assert options[0].name == (
        "Estimated stay budget in Vijayawada (no live hotel data)"
    )
    assert options[0].nightly_price.source == "stub"

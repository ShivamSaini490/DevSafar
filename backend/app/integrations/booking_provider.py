
from datetime import date
from typing import Literal, Protocol
from urllib.parse import urlsplit

from app.i18n.messages import message
from app.schemas.common import BookingLink
from app.schemas.hotel import HotelOption
from app.schemas.transport import RouteLeg
from app.schemas.trip import TripRequirements

BOOKING_NOTICE: Literal["Opening a provider page is not a confirmed booking."] = (
    "Opening a provider page is not a confirmed booking."
)
FLIGHT_NOTICE = (
    f"{BOOKING_NOTICE} "
    "Flights may require the nearest airport; verify availability for this city."
)
TRANSPORT_SEARCH_PAGES = (
    ("Skyscanner", "flight", "https://www.skyscanner.co.in/"),
    ("Paytm", "flight", "https://tickets.paytm.com/flights/"),
    ("Flipkart / Cleartrip", "flight", "https://www.cleartrip.com/flights"),
    ("MakeMyTrip", "flight", "https://www.makemytrip.com/flights/"),
    ("ixigo", "flight", "https://www.ixigo.com/flights"),
    ("IRCTC", "train", "https://www.irctc.co.in/nget/train-search"),
    ("MakeMyTrip", "train", "https://www.makemytrip.com/railways/"),
    ("AbhiBus", "bus", "https://www.abhibus.com/"),
    ("redBus", "bus", "https://www.redbus.in/"),
)
ROAD_SEARCH_PAGES = (
    ("MakeMyTrip Cabs", "road", "https://www.makemytrip.com/car-rental/"),
)
HOTEL_SEARCH_PAGES = (
    ("Goibibo", "https://www.goibibo.com/hotels/"),
    ("OYO", "https://www.oyorooms.com/"),
    ("MakeMyTrip", "https://www.makemytrip.com/hotels/"),
    ("ixigo", "https://www.ixigo.com/hotels"),
    ("Booking.com", "https://www.booking.com/"),
)


class BookingProvider(Protocol):
    def links(
        self,
        requirements: TripRequirements,
        route_legs: list[RouteLeg],
        hotels: list[HotelOption],
        *,
        focused_transport: bool = False,
    ) -> list[BookingLink]: ...


class OfficialSearchPageBookingProvider:
    """Build provider search-page redirects without invented query parameters."""

    def __init__(self, *, allowed_hosts: frozenset[str]) -> None:
        self.allowed_hosts = allowed_hosts

    def links(
        self,
        requirements: TripRequirements,
        route_legs: list[RouteLeg],
        hotels: list[HotelOption],
        *,
        focused_transport: bool = False,
    ) -> list[BookingLink]:
        links: list[BookingLink] = []
        booking_notice = message("booking.opening_provider", requirements.language)
        flight_notice = (
            f"{booking_notice} "
            f"{message('booking.flight_caveat', requirements.language)}"
        )
        search_pages = (
            (*TRANSPORT_SEARCH_PAGES, *ROAD_SEARCH_PAGES)
            if focused_transport else TRANSPORT_SEARCH_PAGES
        )
        for leg_index, leg in enumerate(route_legs):
            travel_date = (
                leg.travel_date
                or (leg.departure_at.date() if leg.departure_at is not None else None)
                or requirements.start_date
            )
            if travel_date is None:
                continue
            links.extend(
                self._link(
                    provider=provider,
                    mode=mode,
                    label=message("booking.search_provider", requirements.language, provider=provider),
                    url=url,
                    origin=leg.origin,
                    destination=leg.destination,
                    travel_date=travel_date,
                    leg_index=leg_index,
                    note=(flight_notice if mode == "flight" else booking_notice),
                )
                for provider, mode, url in search_pages
                if (not focused_transport or leg.mode == mode)
                and urlsplit(url).hostname in self.allowed_hosts
            )
        if focused_transport:
            return links
        stays: list[tuple[str, date, date | None, int | None]] = []
        seen_stays: set[tuple[str, date, date]] = set()
        for hotel_index, hotel in enumerate(hotels):
            if hotel.destination.casefold() == "en route":
                continue
            stay = (hotel.destination.casefold(), hotel.check_in, hotel.check_out)
            if stay in seen_stays:
                continue
            seen_stays.add(stay)
            stays.append((hotel.destination, hotel.check_in, hotel.check_out, hotel_index))
        if requirements.start_date is not None:
            covered = {destination.casefold() for destination, *_ in stays}
            for destination in requirements.destinations:
                if destination.casefold() not in covered:
                    stays.append((destination, requirements.start_date, None, None))
                    covered.add(destination.casefold())
        for destination, search_date, check_out, stay_index in stays:
            links.extend(
                self._link(
                    provider=provider,
                    mode="hotel",
                    label=message("booking.search_provider", requirements.language, provider=provider),
                    url=url,
                    origin=None,
                    destination=destination,
                    travel_date=search_date,
                    stay_index=stay_index,
                    check_in=search_date if stay_index is not None else None,
                    check_out=check_out,
                    note=booking_notice,
                )
                for provider, url in HOTEL_SEARCH_PAGES
                if urlsplit(url).hostname in self.allowed_hosts
            )
        return links

    @staticmethod
    def _link(
        *,
        provider: str,
        mode: str,
        label: str,
        url: str,
        origin: str | None,
        destination: str,
        travel_date: date,
        leg_index: int | None = None,
        stay_index: int | None = None,
        check_in: date | None = None,
        check_out: date | None = None,
        note: str = BOOKING_NOTICE,
    ) -> BookingLink:
        return BookingLink.model_validate(
            {
                "provider": provider,
                "mode": mode,
                "label": label,
                "url": url,
                "origin": origin,
                "destination": destination,
                "date": travel_date,
                "leg_index": leg_index,
                "stay_index": stay_index,
                "check_in": check_in,
                "check_out": check_out,
                "link_type": "search_page",
                "price_known": False,
                "note": note,
            }
        )

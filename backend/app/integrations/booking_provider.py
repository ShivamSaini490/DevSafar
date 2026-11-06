
from datetime import date
from typing import Literal, Protocol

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


class BookingProvider(Protocol):
    def links(
        self,
        requirements: TripRequirements,
        route_legs: list[RouteLeg],
        hotels: list[HotelOption],
    ) -> list[BookingLink]: ...


class OfficialSearchPageBookingProvider:
    """Build provider search-page redirects without invented query parameters."""

    def links(
        self,
        requirements: TripRequirements,
        route_legs: list[RouteLeg],
        hotels: list[HotelOption],
    ) -> list[BookingLink]:
        links: list[BookingLink] = []
        booking_notice = message("booking.opening_provider", requirements.language)
        flight_notice = (
            f"{booking_notice} "
            f"{message('booking.flight_caveat', requirements.language)}"
        )
        for leg_index, leg in enumerate(route_legs):
            travel_date = (
                leg.travel_date
                or (leg.departure_at.date() if leg.departure_at is not None else None)
                or requirements.start_date
            )
            if travel_date is None:
                continue
            specs: tuple[tuple[str, str, str, str], ...] = (
                (
                    "IRCTC",
                    "train",
                    message("booking.search_irctc", requirements.language),
                    "https://www.irctc.co.in/nget/train-search",
                ),
                (
                    "MakeMyTrip",
                    "train",
                    message("booking.search_makemytrip_train", requirements.language),
                    "https://www.makemytrip.com/railways/",
                ),
                (
                    "redBus",
                    "bus",
                    message("booking.search_redbus", requirements.language),
                    "https://www.redbus.in/",
                ),
                (
                    "MakeMyTrip",
                    "flight",
                    message("booking.search_makemytrip_flight", requirements.language),
                    "https://www.makemytrip.com/flights/",
                ),
                (
                    "Google Flights",
                    "flight",
                    message("booking.search_google_flights", requirements.language),
                    "https://www.google.com/travel/flights",
                ),
            )
            links.extend(
                self._link(
                    provider=provider,
                    mode=mode,
                    label=label,
                    url=url,
                    origin=leg.origin,
                    destination=leg.destination,
                    travel_date=travel_date,
                    leg_index=leg_index,
                    note=(flight_notice if mode == "flight" else booking_notice),
                )
                for provider, mode, label, url in specs
            )
        seen_stays: set[tuple[str, date, date]] = set()
        for stay_index, hotel in enumerate(hotels):
            if hotel.destination.casefold() == "en route":
                continue
            stay = (hotel.destination.casefold(), hotel.check_in, hotel.check_out)
            if stay in seen_stays:
                continue
            seen_stays.add(stay)
            links.append(
                self._link(
                    provider="Booking.com",
                    mode="hotel",
                    label=message(
                        "booking.search_booking_hotels", requirements.language
                    ),
                    url="https://www.booking.com/",
                    origin=None,
                    destination=hotel.destination,
                    travel_date=hotel.check_in,
                    stay_index=stay_index,
                    check_in=hotel.check_in,
                    check_out=hotel.check_out,
                    note=booking_notice,
                )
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

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

import pytest

from app.agents.graph import LangGraphTripPlanner
from app.agents.nodes.validation_node import validation_node
from app.agents.state import TravelState
from app.core.config import Settings
from app.core.security import utc_now
from app.integrations.base import ProviderBundle
from app.schemas.budget import empty_budget
from app.schemas.common import PriceQuote
from app.schemas.transport import RouteLeg
from app.schemas.trip import TripRequirements, TripResponse
from app.services.budget_service import BudgetService
from app.services.chat_service import summarize_trip
from app.services.fare_estimator import FareEstimator
from app.services.route_service import ordered_route_stops
from app.utils.datetime_utils import INDIA_TIME_ZONE

FIXED_NOW = datetime(2026, 11, 2, 9, 0, tzinfo=INDIA_TIME_ZONE)


def _requirements(*, deadline: datetime | None = None) -> TripRequirements:
    return TripRequirements(
        origin="Hyderabad",
        destinations=["Delhi"],
        start_date=date(2026, 11, 9),
        end_date=date(2026, 11, 11),
        travelers=1,
        budget=None,
        return_deadline=deadline,
        return_to_origin=True,
    )


def _road_legs(requirements: TripRequirements) -> list[RouteLeg]:
    fetched_at = utc_now()
    stops = ordered_route_stops(requirements)
    return [
        RouteLeg(
            origin=origin,
            destination=destination,
            mode="road",
            duration_minutes=960,
            duration_source="osrm",
            distance_km=Decimal("1500.125"),
            great_circle_distance_km=Decimal("1255.500"),
            price=PriceQuote(
                amount=Decimal("18001.50"),
                price_type="estimate",
                source="fuel_formula",
                fetched_at=fetched_at,
            ),
        )
        for origin, destination in zip(stops, stops[1:], strict=False)
    ]


def test_estimates_are_decimal_ranges_and_never_live(settings: Settings) -> None:
    requirements = _requirements()
    plan = FareEstimator(settings).build(
        requirements=requirements,
        road_legs=_road_legs(requirements),
        fetched_at=FIXED_NOW,
    )

    assert {item.mode for item in plan.mode_comparison} == {
        "road",
        "train",
        "bus",
        "flight",
    }
    assert plan.recommended_mode is not None
    assert {hotel.tier for hotel in plan.hotels} == {
        "budget",
        "standard",
        "comfort",
    }
    prices = [
        *(option.price for option in plan.transport_options),
        *(hotel.nightly_price for hotel in plan.hotels),
        *(hotel.total_price for hotel in plan.hotels),
    ]
    assert all(price.price_type != "live_quote" for price in prices)
    for price in prices:
        if price.price_type == "estimate":
            assert isinstance(price.amount_min, Decimal)
            assert isinstance(price.amount_max, Decimal)
            assert price.amount_min <= price.amount_max
            assert price.source in {"distance_formula", "tier_assumption"}
            assert price.fetched_at == FIXED_NOW


def test_flight_without_airport_mapping_is_unknown(settings: Settings) -> None:
    requirements = TripRequirements(
        origin="Unmapped Alpha",
        destinations=["Unmapped Beta"],
        start_date=date(2026, 11, 9),
        end_date=date(2026, 11, 11),
        return_to_origin=True,
    )
    legs = _road_legs(requirements)
    plan = FareEstimator(settings).build(
        requirements=requirements,
        road_legs=legs,
        fetched_at=FIXED_NOW,
    )

    flights = [item for item in plan.transport_options if item.mode == "flight"]
    assert flights
    assert all(item.price.price_type == "unknown" for item in flights)
    assert all(item.price.amount is None for item in flights)
    assert all(item.price.amount_min is None for item in flights)
    assert all("nearest airport must be checked" in (item.note or "") for item in flights)

    requested = requirements.model_copy(update={"preferred_modes": ["flight"]})
    focused = FareEstimator(settings).build(
        requirements=requested, road_legs=legs, fetched_at=FIXED_NOW,
    )
    assert focused.recommended_mode is None
    assert not any(item.recommended for item in focused.mode_comparison)


def test_budget_prefers_full_fit_when_prices_are_refreshed(settings: Settings) -> None:
    requirements = _requirements().model_copy(update={
        "budget": Decimal("10000"), "trip_type": "one_way", "return_to_origin": False,
        "end_date": date(2026, 11, 9),
    })
    legs = _road_legs(requirements)
    estimator = FareEstimator(settings)
    plan = estimator.build(requirements=requirements, road_legs=legs, fetched_at=FIXED_NOW)
    ranges = {"train": (4000, 16000), "bus": (7000, 9000), "flight": (11000, 13000), "road": (14000, 17000)}
    updated = [
        row.model_copy(update={
            "total_price": row.total_price.model_copy(
                update={"amount_min": Decimal(ranges[row.mode][0]), "amount_max": Decimal(ranges[row.mode][1])}
            ),
        })
        for row in plan.mode_comparison
    ]
    priced = estimator.reselect_priced_plan(
        replace(plan, mode_comparison=updated), requirements=requirements, road_legs=legs,
    )
    assert priced.recommended_mode == "bus"
    assert [row.mode for row in priced.mode_comparison if row.recommended] == ["bus"]
    assert all(leg.mode == "bus" for leg in priced.route_legs)

    requested_train = requirements.model_copy(update={"preferred_modes": ["train"]})
    train = estimator.reselect_priced_plan(
        replace(plan, mode_comparison=updated), requirements=requested_train, road_legs=legs,
    )
    assert train.recommended_mode == "train"


@pytest.mark.asyncio
async def test_unpriced_preference_does_not_validate_the_road_fallback() -> None:
    requirements = _requirements().model_copy(update={
        "trip_type": "one_way", "return_to_origin": False, "start_date": FIXED_NOW.date(),
        "end_date": FIXED_NOW.date(),
    })
    road = _road_legs(requirements)[0].model_copy(update={
        "departure_at": FIXED_NOW, "arrival_at": FIXED_NOW + timedelta(hours=16),
    })
    state = cast(TravelState, {
        "requirements": requirements, "route_options": [road], "budget_breakdown": empty_budget(),
        "warnings": [], "notices": [], "attractions": [], "hotels": [], "transport_options": [],
    })
    assert (await validation_node(state))["feasible"] is True
    state["requirements"] = requirements.model_copy(update={"preferred_modes": ["flight"]})
    assert (await validation_node(state))["feasible"] is None


def test_budget_reply_does_not_present_partial_cost_as_trip_total() -> None:
    response = TripResponse(
        trip_id=uuid4(), status="completed", feasible=None,
        requirements=_requirements().model_copy(update={"budget": Decimal("5000")}),
        budget=BudgetService.build_estimated_range(
            comparison=None, hotel_total_min=Decimal("0"), hotel_total_max=Decimal("0"),
            food_total_min=Decimal("300"), food_total_max=Decimal("600"),
            local_transport_total_min=Decimal("0"), local_transport_total_max=Decimal("0"),
            attractions=[], fetched_at=FIXED_NOW,
        ),
    )
    assert "Cost estimate is unavailable" in summarize_trip(response)
    assert "Estimated range is INR" not in summarize_trip(response)


def test_deadline_selects_cheapest_meeting_mode_else_fastest(settings: Settings) -> None:
    generous = _requirements(
        deadline=datetime(2026, 11, 20, 23, 59, tzinfo=INDIA_TIME_ZONE)
    )
    generous_plan = FareEstimator(settings).build(
        requirements=generous,
        road_legs=_road_legs(generous),
        fetched_at=FIXED_NOW,
    )
    assert generous_plan.recommended_mode == "train"
    assert next(
        item for item in generous_plan.mode_comparison if item.mode == "train"
    ).meets_deadline_estimate is True

    tight = _requirements(
        deadline=datetime(2026, 11, 9, 12, 0, tzinfo=INDIA_TIME_ZONE)
    )
    tight_plan = FareEstimator(settings).build(
        requirements=tight,
        road_legs=_road_legs(tight),
        fetched_at=FIXED_NOW,
    )
    assert not any(
        item.meets_deadline_estimate is True for item in tight_plan.mode_comparison
    )
    assert tight_plan.recommended_mode == "flight"


class VagueIntentModel:
    async def extract_requirements(
        self,
        *,
        user_prompt: str,
        previous_trip: TripResponse | None,
    ) -> TripRequirements:
        del user_prompt, previous_trip
        return TripRequirements(
            origin="Hyderabad",
            destinations=["Delhi"],
            start_date=None,
            end_date=None,
            travelers=1,
            budget=None,
            return_deadline=None,
            return_to_origin=None,
            ambiguities=["Travelers not specified; assuming 1."],
        )


class StaticDistanceMaps:
    async def route_legs(self, requirements: TripRequirements) -> list[RouteLeg]:
        return _road_legs(requirements)


@pytest.mark.asyncio
async def test_vague_prompt_completes_with_assumptions_and_estimates(
    settings: Settings,
) -> None:
    def providers(fetched_at: datetime) -> ProviderBundle:
        del fetched_at
        return ProviderBundle.stubs(FIXED_NOW).with_maps(
            StaticDistanceMaps(),
            source_name="osrm",
        )

    response = await LangGraphTripPlanner(
        settings,
        intent_model=VagueIntentModel(),
        provider_factory=providers,
        now_provider=lambda: FIXED_NOW,
    ).run(
        conversation_id=None,
        user_prompt="Hyderabad se Delhi jana hai",
        previous_trip=None,
        chat_mode="temporary",
    )

    assert response.status == "completed"
    assert response.requirements.start_date == date(2026, 11, 9)
    assert response.requirements.end_date == date(2026, 11, 9)
    assert response.requirements.return_to_origin is False
    assert response.trip_type == "one_way"
    assert response.trip_type_reason == "default_one_way"
    assert len(response.assumptions) == 4
    assert 2 <= len(response.suggested_followups) <= 3
    assert {item.mode for item in response.mode_comparison} == {
        "road",
        "train",
        "bus",
        "flight",
    }
    assert any(item.recommended is True for item in response.mode_comparison)
    assert {hotel.tier for hotel in response.hotels} == {
        "budget",
        "standard",
        "comfort",
    }
    assert response.budget.estimated_total_min is not None
    assert response.budget.estimated_total_max is not None
    assert response.budget.estimated_total_min <= response.budget.estimated_total_max
    assert response.feasible is None
    assert any(item.code == "budget_not_provided" for item in response.notices)
    assert any(item.code == "hotel_nights_required" for item in response.notices)
    assert all(
        activity.starts_at is None and activity.ends_at is None
        for day in response.itinerary_days
        for activity in day.activities
    )


@pytest.mark.parametrize(
    "requirements",
    [
        TripRequirements(origin=None, destinations=["Delhi"]),
        TripRequirements(origin="Hyderabad", destinations=[]),
    ],
)
@pytest.mark.asyncio
async def test_missing_origin_or_destination_still_clarifies(
    settings: Settings,
    requirements: TripRequirements,
) -> None:
    class MissingIntent:
        async def extract_requirements(self, **_kwargs: Any) -> TripRequirements:
            return requirements.model_copy(deep=True)

    response = await LangGraphTripPlanner(
        settings,
        intent_model=MissingIntent(),
        now_provider=lambda: FIXED_NOW,
    ).run(
        conversation_id=None,
        user_prompt="vague",
        previous_trip=None,
        chat_mode="temporary",
    )

    assert response.status == "needs_clarification"
    assert response.mode_comparison == []


@pytest.mark.asyncio
async def test_budget_below_estimated_min_adds_warning(settings: Settings) -> None:
    class LowBudgetIntent:
        async def extract_requirements(self, **_kwargs: Any) -> TripRequirements:
            return TripRequirements(
                origin="Hyderabad",
                destinations=["Delhi"],
                start_date=date(2026, 11, 9),
                end_date=date(2026, 11, 11),
                budget=Decimal("100"),
                return_to_origin=True,
            )

    def providers(fetched_at: datetime) -> ProviderBundle:
        del fetched_at
        return ProviderBundle.stubs(FIXED_NOW).with_maps(
            StaticDistanceMaps(),
            source_name="osrm",
        )

    response = await LangGraphTripPlanner(
        settings,
        intent_model=LowBudgetIntent(),
        provider_factory=providers,
        now_provider=lambda: FIXED_NOW,
    ).run(
        conversation_id=None,
        user_prompt="low budget",
        previous_trip=None,
        chat_mode="saved",
    )

    assert response.budget.estimated_total_min is not None
    assert response.budget.estimated_total_min > Decimal("100")
    assert any(item.code == "budget_exceeded" for item in response.notices)

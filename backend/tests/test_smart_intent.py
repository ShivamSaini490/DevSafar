import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.agents.graph import LangGraphTripPlanner, ProgressStage, ProgressStatus
from app.agents.llm import GroqIntentModel
from app.agents.prompts import INTENT_SYSTEM_PROMPT
from app.core.config import Settings
from app.integrations.base import ProviderBundle
from app.integrations.serpapi_flights import FlightProviderResult, SerpApiFlightsProvider
from app.schemas.trip import FocusedLookup, TripRequirements, TripResponse
from app.services.budget_service import BudgetService
from app.services.chat_service import summarize_trip
from app.services.price_engine import PriceEngine
from app.utils.datetime_utils import INDIA_TIME_ZONE

NOW = datetime(2026, 10, 29, 9, 0, tzinfo=INDIA_TIME_ZONE)


class ScenarioIntentModel:
    def __init__(self) -> None:
        self.calls: list[tuple[str, TripResponse | None]] = []

    async def extract_requirements(
        self, *, user_prompt: str, previous_trip: TripResponse | None
    ) -> TripRequirements:
        self.calls.append((user_prompt, previous_trip))
        lowered = user_prompt.casefold()
        if previous_trip is not None and lowered in {"ok", "budget kam karo"}:
            update = {"budget": Decimal("5000")} if "budget" in lowered else {}
            return previous_trip.requirements.model_copy(deep=True, update=update)
        if "pondicherry" in lowered:
            return TripRequirements(
                origin="Hyderabad",
                destinations=["Pondicherry", "Rameswaram"],
                start_date=date(2026, 10, 30),
                end_date=date(2026, 11, 1),
                return_deadline=datetime(
                    2026, 11, 2, 10, 0, tzinfo=INDIA_TIME_ZONE
                ),
            )
        if "goa" in lowered:
            return TripRequirements(
                origin="Hyderabad",
                destinations=["Goa"],
                start_date=date(2026, 11, 3),
            )
        if "6 nov" in lowered or "6/11" in lowered:
            return TripRequirements(
                origin="Hyderabad",
                destinations=["Delhi"],
                start_date=date(2026, 11, 3),
                end_date=date(2026, 11, 6),
            )
        return TripRequirements(
            origin="Hyderabad",
            destinations=["Delhi"],
            start_date=date(2026, 11, 3),
        )


@pytest.fixture
def smart_planner(settings: Settings) -> tuple[LangGraphTripPlanner, ScenarioIntentModel]:
    model = ScenarioIntentModel()
    return (
        LangGraphTripPlanner(
            settings,
            intent_model=model,
            now_provider=lambda: NOW,
        ),
        model,
    )


async def _run(
    planner: LangGraphTripPlanner,
    prompt: str,
    previous: TripResponse | None = None,
) -> TripResponse:
    return await planner.run(
        conversation_id=None,
        user_prompt=prompt,
        previous_trip=previous,
        chat_mode="temporary",
    )


@pytest.mark.asyncio
async def test_plain_hinglish_trip_is_one_way_with_rate_only_hotels(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
) -> None:
    planner, _model = smart_planner
    response = await _run(
        planner, "mujhe hyderabad se delhi jana hai 03/11/2026"
    )

    assert response.trip_type == "one_way"
    assert response.trip_type_reason == "default_one_way"
    assert response.language == "hinglish"
    assert response.requirements.end_date == response.requirements.start_date
    assert [(leg.origin, leg.destination) for leg in response.route_legs] == [
        ("Hyderabad", "Delhi")
    ]
    assert len([item for item in response.transport_options if item.mode == "flight"]) == 1
    assert {hotel.nightly_price.price_unit for hotel in response.hotels} == {
        "one room per night"
    }
    assert all(hotel.total_price.amount is None for hotel in response.hotels)
    assert all(hotel.total_price.price_type == "unknown" for hotel in response.hotels)
    assert "Hotels" not in {category.name for category in response.budget.categories}
    assert "serpapi_hotels" not in {source.name for source in response.data_sources}
    assert any(item.code == "hotel_nights_required" for item in response.notices)
    assert "Hyderabad se Delhi" in summarize_trip(response)
    assert all(item.code != "no_return_deadline" for item in response.notices)
    assert response.warnings == list(
        dict.fromkeys(item.message for item in response.notices)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Hello!", "Hi!"),
        ("how are you", "I'm doing well"),
        ("Hey, how are you doing?", "I'm doing well"),
        ("Aap kaise hain?", "Main theek hoon"),
        ("Thank you!", "You're welcome!"),
    ],
)
async def test_small_talk_skips_model_and_plan(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
    prompt: str,
    expected: str,
) -> None:
    planner, model = smart_planner
    response = await _run(planner, prompt)
    assert summarize_trip(response).startswith(expected)
    assert not model.calls
    assert not response.notices
    assert not response.route_legs


class QuestionCompletion:
    async def ainvoke(self, _messages: object) -> dict[str, str]:
        return {"assistant_reply": "A hostel usually offers shared rooms and common areas."}


class FixtureCompletion:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    async def ainvoke(self, _messages: object) -> dict[str, object]:
        return self.payload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "kind", "lookup_method", "selected_mode"),
    [
        ("kal Hyderabad se Delhi flight ka fare?", "transport", "lookup_transport", "flight"),
        ("kal Hyderabad se Delhi train ka fare, flight mat dekhna", "transport", "lookup_transport", "train"),
        ("kal Hyderabad se Delhi bus ka fare?", "transport", "lookup_transport", "bus"),
        ("kal Hyderabad se Delhi by road dikhao", "transport", "lookup_transport", "road"),
        ("Delhi hotels 3 Nov to 5 Nov", "hotels", "lookup_hotels", None),
        ("kal Delhi ka weather?", "weather", "lookup_weather", None),
        ("Delhi mein ghoomne ki jagah batao", "attractions", None, None),
    ],
)
async def test_focused_questions_only_use_the_relevant_lookup(
    settings: Settings, prompt: str, kind: str, lookup_method: str | None, selected_mode: str | None,
) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    payload: dict[str, object] = {"lookup_kind": kind, "destinations": ["Delhi"]}
    if kind == "transport":
        payload.update(
            origin="Hyderabad",
            preferred_modes=["flight", "train"] if selected_mode == "flight" else [selected_mode],
        )
    if kind == "hotels":
        payload.update(start_date="2026-11-03", end_date="2026-11-05")
    model = GroqIntentModel(configured, client=FixtureCompletion(payload))
    price_engine = Mock(spec=PriceEngine)
    price_engine.lookup_transport.side_effect = lambda **args: args["options"]
    price_engine.lookup_hotels.side_effect = lambda **args: args["formulas"]
    price_engine.lookup_weather.return_value = []
    providers = Mock(side_effect=ProviderBundle.stubs)
    planner = LangGraphTripPlanner(
        configured, intent_model=model, price_engine=price_engine,
        provider_factory=providers, now_provider=lambda: NOW,
    )
    progress: list[ProgressStage] = []

    async def record(stage: ProgressStage, status: ProgressStatus) -> None:
        if status == "started":
            progress.append(stage)

    response = await planner.run(
        conversation_id=None, user_prompt=prompt, previous_trip=None, chat_mode="temporary",
        progress_callback=record,
    )

    assert response.assistant_reply
    assert response.itinerary_days == []
    assert progress == ["intent", "research"]
    assert [call[0] for call in price_engine.method_calls] == ([lookup_method] if lookup_method else [])
    assert providers.call_count == (1 if kind == "attractions" or selected_mode == "road" else 0)
    if selected_mode is not None:
        options = price_engine.lookup_transport.await_args.kwargs["options"]
        assert [option.mode for option in options] == [selected_mode]
        assert options[0].travel_date == NOW.date() + timedelta(days=1)
        assert selected_mode.title() in response.assistant_reply and "estimate" in response.assistant_reply
        assert {link.mode for link in response.booking_links} == {selected_mode}
        assert all(
            link.origin == "Hyderabad" and link.destination == "Delhi"
            and link.date == options[0].travel_date and not link.price_known
            for link in response.booking_links
        )
    elif kind == "weather":
        assert price_engine.lookup_weather.await_args.args[0].start_date == NOW.date() + timedelta(days=1)
    if kind != "transport":
        assert response.booking_links == []


@pytest.mark.asyncio
async def test_implied_trip_request_runs_planning_for_tomorrow(settings: Settings) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(configured, client=FixtureCompletion({
        "lookup_kind": None, "origin": "Hyderabad", "destinations": ["Delhi"],
    }))
    providers = Mock(side_effect=ProviderBundle.stubs)
    planner = LangGraphTripPlanner(
        configured, intent_model=model, provider_factory=providers, now_provider=lambda: NOW,
    )

    response = await _run(planner, "mujhe kl Hyderabad se Delhi jana hai")

    assert response.assistant_reply is None
    assert response.requirements.start_date == NOW.date() + timedelta(days=1)
    assert response.route_legs and response.itinerary_days
    providers.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "model_start_date", "expected_start_date"),
    [
        (
            "plan a trip for me from hyderabad to mau after 15th December",
            None,
            date(2026, 12, 16),
        ),
        (
            "plan a trip for me from hyderabad to mau after 15th December",
            "2026-12-09",
            date(2026, 12, 16),
        ),
        (
            "15th December ke baad Hyderabad se Mau ka trip plan karo",
            "2026-12-09",
            date(2026, 12, 16),
        ),
        (
            "plan a trip from Hyderabad to Mau on or after 15th December",
            None,
            date(2026, 12, 15),
        ),
    ],
)
async def test_trip_start_date_lower_bound_is_enforced_without_trusting_llm(
    settings: Settings,
    prompt: str,
    model_start_date: str | None,
    expected_start_date: date,
) -> None:
    current = datetime(2026, 12, 2, 9, 0, tzinfo=INDIA_TIME_ZONE)
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(
        configured,
        client=FixtureCompletion(
            {
                "origin": "Hyderabad",
                "destinations": ["Mau"],
                "start_date": model_start_date,
            }
        ),
        today_provider=lambda: current.date(),
    )
    planner = LangGraphTripPlanner(
        configured,
        intent_model=model,
        provider_factory=ProviderBundle.stubs,
        now_provider=lambda: current,
    )

    response = await _run(planner, prompt)

    assert response.requirements.start_date == expected_start_date
    assert response.requirements.end_date == expected_start_date
    assert all(item.code != "default_start_date" for item in response.notices)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "prompt",
    [
        "plan a trip from Hyderabad to Mau on 10 December and return after 15 December",
        "Hyderabad se Mau 10 December ko jana hai, 15 December ke baad wapas aana hai",
    ],
)
async def test_return_date_lower_bound_does_not_replace_trip_start(
    settings: Settings,
    prompt: str,
) -> None:
    current = datetime(2026, 12, 2, 9, 0, tzinfo=INDIA_TIME_ZONE)
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(
        configured,
        client=FixtureCompletion(
            {
                "origin": "Hyderabad",
                "destinations": ["Mau"],
                "start_date": "2026-12-10",
                "end_date": "2026-12-16",
                "return_to_origin": True,
            }
        ),
        today_provider=lambda: current.date(),
    )
    planner = LangGraphTripPlanner(
        configured,
        intent_model=model,
        provider_factory=ProviderBundle.stubs,
        now_provider=lambda: current,
    )

    response = await _run(planner, prompt)

    assert response.requirements.start_date == date(2026, 12, 10)
    assert response.requirements.end_date == date(2026, 12, 16)


@pytest.mark.asyncio
async def test_missing_lookup_date_asks_before_running_providers(settings: Settings) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(configured, client=FixtureCompletion({
        "lookup_kind": "transport", "origin": "Hyderabad", "destinations": ["Delhi"],
        "preferred_modes": ["train"],
    }))
    providers = Mock(side_effect=ProviderBundle.stubs)
    planner = LangGraphTripPlanner(configured, intent_model=model, provider_factory=providers)

    response = await _run(planner, "Hyderabad to Delhi train fare?")

    assert response.assistant_reply and "travel date" in response.assistant_reply
    providers.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt", [
    "Delhi se Hyderabad ka trip plan karo",
    "Create a 3-day itinerary from Delhi to Hyderabad",
])
async def test_explicit_itinerary_request_supersedes_pending_flight(
    settings: Settings, prompt: str,
) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(configured, client=FixtureCompletion({
        "lookup_kind": "transport", "origin": "Delhi", "destinations": ["Hyderabad"],
        "start_date": "2026-11-03",
    }))
    providers = Mock(side_effect=ProviderBundle.stubs)
    planner = LangGraphTripPlanner(
        configured, intent_model=model, provider_factory=providers, now_provider=lambda: NOW,
    )

    response = await planner.run(
        conversation_id=None, user_prompt=prompt,
        previous_trip=None, chat_mode="temporary",
        pending_lookup=FocusedLookup(
            kind="transport", requirements=TripRequirements(preferred_modes=["flight"]),
        ),
    )

    assert response.assistant_reply is None and response.pending_lookup is None
    assert response.itinerary_days
    providers.assert_called_once()


@pytest.mark.asyncio
async def test_past_weather_question_does_not_fetch_todays_forecast(settings: Settings) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(configured, client=FixtureCompletion({
        "lookup_kind": "weather", "destinations": ["Delhi"],
    }))
    price_engine = Mock(spec=PriceEngine)
    planner = LangGraphTripPlanner(configured, intent_model=model, price_engine=price_engine)

    response = await _run(planner, "What was the weather in Delhi yesterday?")

    assert response.assistant_reply and "forecast" in response.assistant_reply
    price_engine.lookup_weather.assert_not_awaited()


@pytest.mark.asyncio
async def test_general_question_returns_model_answer_without_planning(settings: Settings) -> None:
    configured = settings.model_copy(update={"groq_api_key": SecretStr("test-key")})
    model = GroqIntentModel(configured, client=QuestionCompletion())
    planner = LangGraphTripPlanner(configured, intent_model=model)

    response = await _run(planner, "What is a hostel?")

    assert summarize_trip(response) == "A hostel usually offers shared rooms and common areas."
    assert not response.route_legs
    assert not response.notices


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prompt", "trip_type", "reason", "language", "leg_count"),
    [
        ("Hyderabad to Delhi on 3 Nov", "one_way", "default_one_way", "en", 1),
        (
            "Hyderabad to Delhi on 3 Nov, back on 6 Nov",
            "round_trip",
            "return_date",
            "en",
            2,
        ),
        (
            "3 Nov ko Delhi jana hai aur 6 Nov ko wapas aana hai",
            "round_trip",
            "return_date",
            "hinglish",
            2,
        ),
        (
            "Hyderabad se Goa 2 din ke liye jana hai",
            "round_trip",
            "stay_duration",
            "hinglish",
            2,
        ),
        (
            "Hyderabad se Goa one way",
            "one_way",
            "explicit_one_way",
            "hinglish",
            1,
        ),
        (
            "Hyderabad to Pondicherry and Rameswaram, 30 Oct to 1 Nov, "
            "office by 2 Nov 10 AM",
            "round_trip",
            "return_deadline",
            "en",
            3,
        ),
    ],
)
async def test_trip_type_scenarios_are_deterministic(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
    prompt: str,
    trip_type: str,
    reason: str,
    language: str,
    leg_count: int,
) -> None:
    planner, _model = smart_planner
    response = await _run(planner, prompt)

    assert response.trip_type == trip_type
    assert response.trip_type_reason == reason
    assert response.language == language
    assert len(response.route_legs) == leg_count


@pytest.mark.asyncio
async def test_devanagari_and_short_followups_keep_roman_hinglish(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
) -> None:
    planner, _model = smart_planner
    devanagari = await _run(planner, "मुझे हैदराबाद से दिल्ली जाना है 3 नवंबर")
    short = await _run(planner, "ok", devanagari)
    budget = await _run(planner, "budget kam karo", short)

    for response in (devanagari, short, budget):
        assert response.language == "hinglish"
        user_output = " ".join(
            [
                summarize_trip(response),
                *response.warnings,
                *response.assumptions,
                *response.suggested_followups,
            ]
        )
        assert re.search(r"[\u0900-\u097f]", user_output) is None


@pytest.mark.asyncio
async def test_non_trip_followup_preserves_trip_type_reason(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
) -> None:
    planner, _model = smart_planner
    initial = await _run(
        planner, "3 Nov ko Delhi jana hai aur 6 Nov ko wapas aana hai"
    )
    followup = await _run(planner, "budget kam karo", initial)

    assert initial.trip_type_reason == "return_date"
    assert followup.trip_type == "round_trip"
    assert followup.trip_type_reason == "return_date"
    assert followup.language == "hinglish"


@pytest.mark.asyncio
async def test_numeric_budget_and_mode_followups_keep_trip_context(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
) -> None:
    planner, model = smart_planner
    initial = await _run(planner, "3 Nov ko Delhi jana hai aur 6 Nov ko wapas aana hai")
    budget = await _run(planner, "mera budget sirf ₹8,000 hai", initial)
    assert budget.requirements.budget == Decimal("8000")
    assert initial.response_focus is None
    assert budget.response_focus is not None and budget.response_focus.kind == "budget"
    for prompt, mode in (
        ("mujhe train se jana hai", "train"),
        ("main train se jana chahta hu", "train"),
        ("Main train se jaana chahti hoon.", "train"),
        ("main train se jana chahta huu", "train"),
        ("I want to go by flight", "flight"),
        ("bus se jaana hai", "bus"),
        ("by road", "road"),
    ):
        revised = await _run(planner, prompt, budget)
        assert revised.response_focus is not None
        assert revised.response_focus.model_dump() == {"kind": "mode", "modes": [mode]}
        assert revised.requirements.preferred_modes == [mode]
        assert revised.requirements.budget == Decimal("8000")
        assert revised.requirements.origin == initial.requirements.origin
        assert revised.requirements.destinations == initial.requirements.destinations
        assert revised.requirements.start_date == initial.requirements.start_date
        assert revised.requirements.end_date == initial.requirements.end_date
        assert revised.trip_type_reason == initial.trip_type_reason
        assert (mode.title() if mode != "road" else "By road") in summarize_trip(revised)
    updated = await _run(planner, "mera budget 10k hai", revised)
    assert updated.requirements.budget == Decimal("10000")
    assert updated.requirements.preferred_modes == ["road"]
    for prompt in ("5000 ke budget mein", "mere paas ₹5,000 ka budget hai aur train"):
        comparison = await _run(planner, prompt, initial)
        assert comparison.requirements.budget == Decimal("5000")
        assert comparison.response_focus is not None and comparison.response_focus.kind == "budget"
        assert comparison.requirements.destinations == initial.requirements.destinations
        if "train" in prompt:
            assert comparison.requirements.preferred_modes == ["train"]
    no_match = await _run(planner, "my budget is only 1", initial)
    assert no_match.response_focus is not None
    assert no_match.response_focus.model_dump() == {"kind": "budget", "modes": []}
    assert len(model.calls) == 1


@pytest.mark.asyncio
async def test_named_mode_is_first_and_drives_recommendation_when_estimable(
    smart_planner: tuple[LangGraphTripPlanner, ScenarioIntentModel],
) -> None:
    planner, _model = smart_planner
    response = await _run(
        planner, "Hyderabad to Delhi on 3 Nov by train, cheapest please"
    )

    assert response.requirements.preferred_modes == ["train"]
    assert response.requirements.priority == "cheapest"
    assert response.mode_comparison[0].mode == "train"
    assert response.mode_comparison[0].recommended is True
    assert {item.mode for item in response.mode_comparison} == {
        "road",
        "train",
        "bus",
        "flight",
    }


@pytest.mark.asyncio
async def test_hyderabad_delhi_budget_followup_compares_refreshed_fare_and_trip_cost(
    app: FastAPI, client: AsyncClient, settings: Settings,
) -> None:
    del client  # Run the app lifespan for the isolated Redis and DB fixtures.
    configured = settings.model_copy(update={
        "serpapi_enabled": True,
        "google_serp_api_key": SecretStr("fixture-flight-key"),
        "groq_api_key": SecretStr("fixture-intent-key"),
    })
    flights = Mock(spec=SerpApiFlightsProvider)
    flights.search_one_way.return_value = FlightProviderResult(
        amount=Decimal("9320"), observed_at=NOW, total_duration_minutes=140,
    )
    engine = PriceEngine(
        configured, app.state.redis, app.state.db_session_factory, flights=flights,
        now_provider=lambda: NOW,
    )
    planner = LangGraphTripPlanner(
        configured, intent_model=ScenarioIntentModel(), price_engine=engine,
        now_provider=lambda: NOW,
    )
    initial = await _run(planner, "mujhe hyderabad se delhi jana hai")
    result = await _run(planner, "mera budget 5000 hai", initial)

    assert result.requirements.destinations == initial.requirements.destinations == ["Delhi"]
    assert result.requirements.start_date == initial.requirements.start_date
    assert result.requirements.budget == Decimal("5000")
    assert result.response_focus is not None and result.response_focus.kind == "budget"
    assert "flight" not in result.response_focus.modes
    assert "train" in result.response_focus.modes
    rows = {row.mode: row for row in result.mode_comparison}
    assert rows.keys() == {"flight", "train", "bus", "road"}
    flight, train = rows["flight"], rows["train"]
    assert flight.transport_price.amount == Decimal("9320")
    assert flight.transport_price.status in {"live_search_result", "previous"}
    assert flight.budget_fit is not None and flight.budget_fit.transport == "over_budget"
    assert flight.budget_fit.trip == "over_budget"
    assert flight.budget_fit.remaining_after_transport_min is None
    assert train.transport_price.price_type == "estimate"
    assert train.budget_fit is not None and train.budget_fit.transport == "within_budget"
    assert train.transport_price.amount_max is not None
    assert train.budget_fit.remaining_after_transport_min == Decimal("5000") - train.transport_price.amount_max
    assert "₹5,000" in summarize_trip(result)
    flights.search_one_way.assert_awaited_with(
        departure_id="HYD", arrival_id="DEL", outbound_date=date(2026, 11, 3), adults=1,
    )

    lookup_planner = LangGraphTripPlanner(
        configured,
        intent_model=GroqIntentModel(configured, client=FixtureCompletion({
            "lookup_kind": "transport", "origin": "Hyderabad", "destinations": ["Delhi"],
        })),
        price_engine=engine, now_provider=lambda: NOW,
    )
    with (
        patch.object(engine, "_enrich_trains", wraps=engine._enrich_trains) as trains,
        patch.object(engine, "_enrich_buses", wraps=engine._enrich_buses) as buses,
    ):
        fare = await _run(lookup_planner, "flight ka fare?", result)
    assert fare.assistant_reply is not None and "₹9,320" in fare.assistant_reply
    assert not fare.itinerary_days
    trains.assert_not_awaited()
    buses.assert_not_awaited()

    historical = flight.transport_price.model_copy(update={
        "amount": Decimal("4500"), "amount_min": Decimal("3500"),
        "amount_max": Decimal("5500"), "price_type": "estimate", "status": "estimated",
        "sample_count": 3,
    })
    unknown = historical.model_copy(update={
        "amount": None, "amount_min": None, "amount_max": None, "sample_count": None,
        "price_type": "unknown", "status": "unavailable",
    })
    comparison, unpriced = BudgetService.compare_modes([
        flight.model_copy(update={"transport_price": historical}),
        flight.model_copy(update={"transport_price": unknown, "total_price": unknown}),
    ], Decimal("5000"))
    assert comparison.budget_fit is not None
    assert comparison.budget_fit.transport == "possibly_within_budget"
    assert comparison.budget_fit.remaining_after_transport_min is None
    assert unpriced.budget_fit is not None and unpriced.budget_fit.transport == "unknown"
    assert unpriced.budget_fit.trip == "unknown"


def test_llm_prompt_forbids_translation_and_notice_generation() -> None:
    assert "Do not translate" in INTENT_SYSTEM_PROMPT
    assert "do not write warnings, notices, or explanations" in INTENT_SYSTEM_PROMPT

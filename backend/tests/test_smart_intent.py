import re
from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import SecretStr

from app.agents.graph import LangGraphTripPlanner
from app.agents.llm import GroqIntentModel
from app.agents.prompts import INTENT_SYSTEM_PROMPT
from app.core.config import Settings
from app.schemas.trip import TripRequirements, TripResponse
from app.services.chat_service import summarize_trip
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


def test_llm_prompt_forbids_translation_and_notice_generation() -> None:
    assert "Do not translate" in INTENT_SYSTEM_PROMPT
    assert "do not write warnings, notices, or explanations" in INTENT_SYSTEM_PROMPT

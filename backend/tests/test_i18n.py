import re
from pathlib import Path
from uuid import uuid4

from app.i18n.messages import (
    MESSAGES,
    NOTICE_DEFINITIONS,
    message,
    notice_code_for_message,
    placeholders,
)
from app.schemas.budget import empty_budget
from app.schemas.trip import TripRequirements, TripResponse


def test_catalog_has_both_languages_matching_placeholders_and_roman_hinglish() -> None:
    for key, translations in MESSAGES.items():
        assert set(translations) == {"en", "hinglish"}, key
        assert placeholders(translations["en"]) == placeholders(
            translations["hinglish"]
        ), key
        values = {name: "sample" for name in placeholders(translations["en"])}
        for language, template in translations.items():
            rendered = template.format(**values)
            assert "{" not in rendered and "}" not in rendered, (key, language)
        assert re.search(r"[\u0900-\u097f]", translations["hinglish"]) is None


def test_owner_review_document_lists_every_catalog_key() -> None:
    review = (
        Path(__file__).parents[2] / "docs" / "I18N_STRINGS_TO_REVIEW.md"
    ).read_text(encoding="utf-8")
    for key in MESSAGES:
        assert f"`{key}`" in review


def test_notice_severity_is_deterministic() -> None:
    assert NOTICE_DEFINITIONS["deadline_missed"][0] == "blocking"
    assert NOTICE_DEFINITIONS["budget_exceeded"][0] == "blocking"
    assert NOTICE_DEFINITIONS["infeasible"][0] == "blocking"
    assert NOTICE_DEFINITIONS["default_start_date"][0] == "assumption"
    assert NOTICE_DEFINITIONS["trip_type_default_one_way"][0] == "assumption"
    assert NOTICE_DEFINITIONS["rough_estimate"][0] == "info"
    assert NOTICE_DEFINITIONS["availability_caveat"][0] == "info"
    assert NOTICE_DEFINITIONS["traffic_caveat"][0] == "info"
    assert NOTICE_DEFINITIONS["other_travel_option"][0] == "alternative"


def test_parameterized_notice_messages_map_back_to_their_codes() -> None:
    road_warning = message(
        "notice.road_overnight_stop",
        "hinglish",
        origin="Hyderabad",
        destination="Goa",
        stops=1,
        daily_hours=10,
        latest_arrival_hour=20,
    )

    assert notice_code_for_message(road_warning, "hinglish") == "road_overnight_stop"
    assert notice_code_for_message(
        message("notice.live_search_quota", "hinglish"), "hinglish"
    ) == "live_search_quota"


def test_old_persisted_trip_without_smart_intent_or_notices_still_loads() -> None:
    current = TripResponse(
        trip_id=uuid4(),
        status="completed",
        requirements=TripRequirements(
            origin="Hyderabad",
            destinations=["Delhi"],
            return_to_origin=True,
        ),
        feasible=None,
        budget=empty_budget(),
    ).model_dump(mode="json")
    current.pop("trip_type")
    current.pop("trip_type_reason")
    current.pop("language")
    current.pop("notices")
    requirements = current["requirements"]
    assert isinstance(requirements, dict)
    for key in (
        "trip_type",
        "trip_type_reason",
        "language",
        "preferred_modes",
        "priority",
        "stay_nights",
    ):
        requirements.pop(key)

    loaded = TripResponse.model_validate(current)

    assert loaded.trip_type == "round_trip"
    assert loaded.trip_type_reason == "explicit_return"
    assert loaded.language == "en"
    assert loaded.notices == []

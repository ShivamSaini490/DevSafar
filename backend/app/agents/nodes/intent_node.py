import re
from collections.abc import Callable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.agents.llm import RETURN_TIME_ASSUMPTION, ConversationalReply, IntentModel
from app.agents.state import TravelState
from app.i18n.messages import (
    NOTICE_DEFINITIONS,
    Language,
    NoticeCode,
    detect_language,
    message,
)
from app.schemas.budget import empty_budget
from app.schemas.trip import (
    FocusedLookup,
    Notice,
    TravelMode,
    TravelPriority,
    TripFocusKind,
    TripRequirements,
    TripResponse,
    TripType,
    TripTypeReason,
)
from app.utils.datetime_utils import (
    as_india_time,
    extract_start_date_lower_bound,
    india_now,
)

TRAVELER_ASSUMPTION = "Travelers not specified; assuming 1."
_PLACE_CHARACTER = re.compile(r"[A-Za-z\u0900-\u097f]")
_GREETING = re.compile(r"hi|hey|hello|hiya|namaste|नमस्ते")
_CHECK_IN = re.compile(
    r"(?:(?:hi|hey|hello)[,.! ]+)?"
    r"(?:how are you(?: doing)?|how's it going|how are you today)\Z"
)
_HINGLISH_CHECK_INS = {
    "kaise ho", "aap kaise ho", "aap kaise hain", "kya haal hai", "आप कैसे हैं", "कैसे हो",
}
_EXPLICIT_ONE_WAY = re.compile(
    r"\b(?:one[ -]?way|sirf\s+jana(?:\s+hai)?|only\s+(?:go|going|outbound))\b",
    re.IGNORECASE,
)
_RETURN_SIGNAL = re.compile(
    r"\b(?:wapas|laut(?:na|unga|enge|kar)?|return|back|round[ -]?trip|aana\s+hai)\b",
    re.IGNORECASE,
)
_STAY_DURATION = re.compile(
    r"\b(?P<count>\d{1,3})\s*(?P<unit>din|days?|nights?|raat)\b",
    re.IGNORECASE,
)
_DATE_SIGNAL = re.compile(
    r"\b(?:\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|\d{4}-\d{2}-\d{2}|"
    r"\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?))\b",
    re.IGNORECASE,
)
_TOMORROW = re.compile(r"\btomorrow\b", re.IGNORECASE)
_KAL = re.compile(r"\b(?:kal|kl|कल)\b", re.IGNORECASE)
_TODAY = re.compile(r"\b(?:today|aaj|आज)\b", re.IGNORECASE)
_RELATIVE_ANSWER = re.compile(r"(?:on\s+)?(?:today|aaj|आज|tomorrow|kal|kl|कल)(?:\s+ko)?")
_PLAN_REQUEST = re.compile(
    r"\b(?:itinerary|trip|holiday|tour|yatra)(?:\s+ka)?\s+(?:plan|bana\w*)\b|"
    r"\b(?:plan|build|make|create|design|give me)\s+(?:[\w-]+\s+){0,5}"
    r"(?:trip|itinerary|holiday|tour|vacation)\b|\bfull\s+itinerary\b",
    re.IGNORECASE,
)
_PLAN_EXCLUSION = re.compile(
    r"\b(?:no|without|skip|don['’]t)\s+(?:[\w-]+\s+){0,3}(?:itinerary|plan)\b|"
    r"\b(?:itinerary|trip plan)\s+(?:mat|nahi|nahin)\b",
    re.IGNORECASE,
)
_LOOKUP_REQUEST = re.compile(
    r"\b(?:fares?|prices?|tickets?|timings?|schedules?|availability|batao|bataiye|dikhao|"
    r"show|find|check|list)\b",
    re.IGNORECASE,
)
_PAST_SIGNAL = re.compile(r"\b(?:yesterday|last|tha|thi|gaya|gayi|was)\b", re.IGNORECASE)
_MODE_EXCLUSION = re.compile(r"\b(?:not|no|except|don['’]t|mat|nahi|nahin|bina)\b", re.IGNORECASE)
_DEADLINE_SIGNAL = re.compile(
    r"\b(?:office\s+by|return\s+by|back\s+by|deadline|before)\b",
    re.IGNORECASE,
)
_ROUTE_SIGNAL = re.compile(
    r"\b(?:from|to|se|jana|jaana|visit|travel|trip)\b",
    re.IGNORECASE,
)
_MODE_PATTERNS: tuple[tuple[TravelMode, re.Pattern[str]], ...] = (
    ("train", re.compile(r"\btrains?\b", re.IGNORECASE)),
    ("flight", re.compile(r"\b(?:flights?|planes?)\b", re.IGNORECASE)),
    ("bus", re.compile(r"\bbus(?:es)?\b", re.IGNORECASE)),
    ("road", re.compile(r"\b(?:road|car|gaadi|gadi|drive)\b", re.IGNORECASE)),
)
_BUDGET_EDIT = re.compile(
    r"(?:(?:mere paas|i have)\s+)?"
    r"(?:(?:(?:my|mera|mere)\s+)?(?:total\s+)?budget\s*"
    r"(?:(?:is|of|hai|itna|sirf|only)\s+)*[:=]?\s*|(?:within|under|up to|max)\s+)?"
    r"(?:₹\s*|(?:inr|rs\.?)\s*)?"
    r"(?P<amount>(?:\d{1,12}|\d{1,3}(?:,\d{3}){1,3}|\d{1,2}(?:,\d{2}){1,4},\d{3})"
    r"(?:\.\d{1,2})?)\s*"
    r"(?P<scale>k|thousand|hazaar|hazar)?\s*(?:rupees?|rupaye|inr|rs\.?)?"
    r"(?:\s+(?:ka|ke)\s+budget(?:\s+(?:mein|main|me))?)?"
    r"(?:\s+(?:hai|hi|tak|only|max|ke andar))*",
    re.IGNORECASE,
)
_MODE_EDIT = re.compile(
    r"(?:(?:mujhe|main?|mein|i (?:want|would like) to (?:go|travel)|(?:go|travel|plan)|"
    r"(?:switch|change) to|(?:i )?prefer)\s+)?(?:(?:only|sirf)\s+)?(?:by\s+)?"
    r"(?P<mode>train|rail|flight|plane|bus|road|car|gaadi|gadi)"
    r"(?:\s+(?:se|only|sirf|hi|please|(?:ja(?:a)?na|travel)"
    r"(?:\s+(?:hai|chaht[ai]\s+(?:hu+n?|hoon)))?))*",
    re.IGNORECASE,
)
_MODE_ALIASES: dict[str, TravelMode] = {
    "train": "train", "rail": "train", "flight": "flight", "plane": "flight",
    "bus": "bus", "road": "road", "car": "road", "gaadi": "road", "gadi": "road",
}


def _trip_preference_edit(
    chat_text: str, previous_trip: TripResponse | None
) -> tuple[TripRequirements, TripFocusKind] | None:
    if previous_trip is None or previous_trip.status == "failed":
        return None
    parts = re.split(r"\s+(?:and|aur)\s+", chat_text)
    if len(parts) > 2:
        return None
    updates: dict[str, Any] = {}
    for part in parts:
        part = part.strip(" ,")
        budget = _BUDGET_EDIT.fullmatch(part)
        mode = _MODE_EDIT.fullmatch(part)
        if budget and "budget" not in updates:
            raw = budget["amount"].replace(",", "")
            if len(raw.partition(".")[0]) > 12:
                return None
            amount = Decimal(raw) * (1000 if budget["scale"] else 1)
            updates["budget"] = amount
            if previous_trip.requirements.priority is None:
                updates["priority"] = "cheapest"
        elif mode and "preferred_modes" not in updates:
            updates["preferred_modes"] = [_MODE_ALIASES[mode["mode"].casefold()]]
        else:
            return None
    focus: TripFocusKind = "budget" if "budget" in updates else "mode"
    return previous_trip.requirements.model_copy(deep=True, update=updates), focus


def _notice(code: NoticeCode, language: Language, **params: object) -> Notice:
    severity, key = NOTICE_DEFINITIONS[code]
    return Notice(
        code=code,
        severity=severity,
        message=message(key, language, **params),
    )


def _dedupe_notices(items: list[Notice]) -> list[Notice]:
    seen: set[tuple[str, str, str]] = set()
    result: list[Notice] = []
    for item in items:
        identity = (item.code, item.severity, item.message)
        if identity not in seen:
            seen.add(identity)
            result.append(item)
    return result


def _valid_place(value: str | None) -> bool:
    return bool(value and _PLACE_CHARACTER.search(value))


def _stay_nights(user_prompt: str) -> int | None:
    match = _STAY_DURATION.search(user_prompt)
    if match is not None:
        count = int(match.group("count"))
        unit = match.group("unit").casefold()
        return count if unit.startswith("night") or unit == "raat" else max(0, count - 1)
    if re.search(r"\bweekend(?:\s+trip)?\b", user_prompt, re.IGNORECASE):
        return 2
    return None


def _trip_type(
    requirements: TripRequirements,
    user_prompt: str,
    *,
    previous_trip: TripResponse | None = None,
    chain_returns_to_origin: bool = False,
) -> tuple[TripType, TripTypeReason, int | None]:
    nights = _stay_nights(user_prompt)
    if _EXPLICIT_ONE_WAY.search(user_prompt):
        return "one_way", "explicit_one_way", nights
    if requirements.return_deadline is not None and _DEADLINE_SIGNAL.search(user_prompt):
        return "round_trip", "return_deadline", nights
    if nights is not None:
        return "round_trip", "stay_duration", nights
    if (
        requirements.start_date is not None
        and requirements.end_date is not None
        and requirements.end_date > requirements.start_date
        and _DATE_SIGNAL.search(user_prompt)
    ):
        return "round_trip", "return_date", nights
    if _RETURN_SIGNAL.search(user_prompt) or chain_returns_to_origin:
        return "round_trip", "explicit_return", nights
    if previous_trip is not None:
        previous = previous_trip.requirements
        same_origin = (requirements.origin or "").casefold() == (
            previous.origin or ""
        ).casefold()
        same_destinations = [item.casefold() for item in requirements.destinations] == [
            item.casefold() for item in previous.destinations
        ]
        if same_origin and same_destinations and not _ROUTE_SIGNAL.search(user_prompt):
            return previous.trip_type, previous.trip_type_reason, previous.stay_nights
    if requirements.return_deadline is not None:
        return "round_trip", "return_deadline", nights
    if (
        requirements.start_date is not None
        and requirements.end_date is not None
        and requirements.end_date > requirements.start_date
    ):
        return "round_trip", "return_date", nights
    return "one_way", "default_one_way", nights


def _preferences(
    requirements: TripRequirements,
    user_prompt: str,
    previous_trip: TripResponse | None,
) -> None:
    explicit_modes = [mode for mode, pattern in _MODE_PATTERNS if pattern.search(user_prompt)]
    if explicit_modes:
        requirements.preferred_modes = list(dict.fromkeys(explicit_modes))
    elif not requirements.preferred_modes and previous_trip is not None:
        requirements.preferred_modes = list(previous_trip.requirements.preferred_modes)

    lowered = user_prompt.casefold()
    priority: TravelPriority | None = None
    if re.search(r"\b(?:cheap(?:est)?|sasta|kam\s+price|budget)\b", lowered):
        priority = "cheapest"
    elif re.search(r"\b(?:fast(?:est)?|quick(?:est)?|jaldi)\b", lowered):
        priority = "fastest"
    if priority is not None:
        requirements.priority = priority
    elif requirements.priority is None and previous_trip is not None:
        requirements.priority = previous_trip.requirements.priority


def _apply_smart_intent(
    requirements: TripRequirements,
    *,
    user_prompt: str,
    previous_trip: TripResponse | None,
    now: datetime,
    preserve_trip_preferences: bool = False,
) -> tuple[list[Notice], list[Notice]]:
    previous_language = previous_trip.language if previous_trip is not None else None
    requirements.language = detect_language(
        user_prompt,
        previous=previous_language,
        llm_guess=requirements.language,
    )
    language = requirements.language
    blocking: list[Notice] = []
    notices: list[Notice] = []

    explicit_start_lower_bound = extract_start_date_lower_bound(
        user_prompt,
        current_date=as_india_time(now).date(),
    )
    if explicit_start_lower_bound is not None and (
        requirements.start_date is None
        or requirements.start_date < explicit_start_lower_bound
    ):
        requirements.start_date = explicit_start_lower_bound

    if requirements.origin is None:
        blocking.append(_notice("missing_origin", language))
    elif not _valid_place(requirements.origin):
        blocking.append(_notice("invalid_origin", language))
    if not requirements.destinations:
        blocking.append(_notice("missing_destination", language))
    elif any(not _valid_place(item) for item in requirements.destinations):
        blocking.append(_notice("invalid_destination", language))

    chain_returns_to_origin = False
    if (
        requirements.origin
        and len(requirements.destinations) > 1
        and requirements.destinations[-1].casefold() == requirements.origin.casefold()
    ):
        requirements.destinations = requirements.destinations[:-1]
        chain_returns_to_origin = True
    if (
        requirements.origin
        and len(requirements.destinations) == 1
        and requirements.destinations[0].casefold() == requirements.origin.casefold()
    ):
        blocking.append(_notice("identical_places", language))

    if preserve_trip_preferences:
        trip_type, reason, stay_nights = (
            requirements.trip_type, requirements.trip_type_reason, requirements.stay_nights,
        )
    else:
        trip_type, reason, stay_nights = _trip_type(
            requirements,
            user_prompt,
            previous_trip=previous_trip,
            chain_returns_to_origin=chain_returns_to_origin,
        )
    requirements.trip_type = trip_type
    requirements.trip_type_reason = reason
    requirements.stay_nights = stay_nights
    requirements.return_to_origin = trip_type == "round_trip"
    trip_notice_code: NoticeCode = (
        "trip_type_default_one_way"
        if reason == "default_one_way"
        else "trip_type_one_way"
        if trip_type == "one_way"
        else "trip_type_round_trip"
    )
    notices.append(_notice(trip_notice_code, language))

    if requirements.start_date is None or requirements.start_date < now.date():
        requirements.start_date = now.date() + timedelta(days=7)
        notices.append(
            _notice(
                "default_start_date",
                language,
                date=requirements.start_date.isoformat(),
            )
        )

    if stay_nights is not None and requirements.start_date is not None:
        requirements.end_date = requirements.start_date + timedelta(days=stay_nights)
    elif requirements.trip_type == "one_way":
        if requirements.end_date is None or requirements.end_date < requirements.start_date:
            requirements.end_date = requirements.start_date
    elif requirements.end_date is None or requirements.end_date < requirements.start_date:
        requirements.end_date = requirements.start_date + timedelta(days=2)
        notices.append(_notice("default_round_trip_length", language))

    if TRAVELER_ASSUMPTION in requirements.ambiguities:
        notices.append(_notice("default_travelers", language))
    if requirements.budget is None:
        notices.append(_notice("budget_not_provided", language))
    if RETURN_TIME_ASSUMPTION in requirements.ambiguities:
        notices.append(_notice("return_time_defaulted", language))
    if (
        requirements.trip_type == "one_way"
        and requirements.start_date == requirements.end_date
        and stay_nights is None
    ):
        notices.append(_notice("hotel_nights_required", language))

    if not preserve_trip_preferences:
        _preferences(requirements, user_prompt, previous_trip)
    return _dedupe_notices(blocking), _dedupe_notices(notices)


def _suggested_followups(
    requirements: TripRequirements,
    blocking: list[Notice],
) -> list[str]:
    language = requirements.language
    suggestions: list[str] = []
    codes = {item.code for item in blocking}
    if codes & {"missing_origin", "invalid_origin"}:
        suggestions.append(message("followup.origin", language))
    if codes & {"missing_destination", "invalid_destination", "identical_places"}:
        suggestions.append(message("followup.destination", language))
    if requirements.budget is None:
        suggestions.append(message("followup.budget", language))
    if not requirements.preferred_modes:
        suggestions.append(message("followup.mode", language))
    suggestions.append(
        message(
            "followup.round_trip"
            if requirements.trip_type == "one_way"
            else "followup.one_way",
            language,
        )
    )
    return list(dict.fromkeys(suggestions))[:3]


def _apply_relative_departure(requirements: TripRequirements, prompt: str, now: datetime) -> None:
    if _DATE_SIGNAL.search(prompt) or _RETURN_SIGNAL.search(prompt):
        return
    today = as_india_time(now).date()
    if _TOMORROW.search(prompt) or (_KAL.search(prompt) and not _PAST_SIGNAL.search(prompt)):
        requirements.start_date = today + timedelta(days=1)
    elif _TODAY.search(prompt):
        requirements.start_date = today


def _merge_lookup(
    pending: FocusedLookup, latest: TripRequirements, prompt: str, now: datetime,
) -> FocusedLookup:
    previous = pending.requirements
    latest = latest.model_copy(deep=True)
    _apply_relative_departure(latest, prompt, now)
    if _RELATIVE_ANSWER.fullmatch(prompt) and previous.start_date is not None and (
        pending.kind == "hotels" or previous.return_to_origin is True
    ):
        latest.end_date = latest.end_date or latest.start_date
        latest.start_date = None
    updates = {
        field: value
        for field in ("origin", "destinations", "start_date", "end_date", "return_to_origin", "budget")
        if (value := getattr(latest, field)) is not None and value != []
    }
    if "travelers" in latest.model_fields_set and TRAVELER_ASSUMPTION not in latest.ambiguities:
        updates["travelers"] = latest.travelers
    if pending.kind == "transport" and latest.preferred_modes and (
        not previous.preferred_modes or _MODE_EDIT.fullmatch(prompt)
        or (_LOOKUP_REQUEST.search(prompt) and any(pattern.search(prompt) for _, pattern in _MODE_PATTERNS))
    ):
        updates["preferred_modes"] = latest.preferred_modes
    return FocusedLookup(kind=pending.kind, requirements=previous.model_copy(update=updates))


def _prepare_lookup(
    lookup: FocusedLookup, previous_trip: TripResponse | None, prompt: str, now: datetime,
    language: Language, *, resumed: bool = False,
) -> str | None:
    requirements = lookup.requirements
    requirements.language = language
    today = as_india_time(now).date()
    if not resumed:
        _apply_relative_departure(requirements, prompt, now)
    previous = previous_trip.requirements if previous_trip is not None else None
    if previous is not None:
        if not requirements.destinations and requirements.origin in {None, previous.origin}:
            requirements.destinations = list(previous.destinations)
        if requirements.destinations == previous.destinations and requirements.origin is None:
            requirements.origin = previous.origin
        if (
            lookup.kind in {"transport", "hotels"}
            and requirements.destinations == previous.destinations
            and requirements.origin == previous.origin
            and previous.start_date is not None
            and previous.start_date >= today
        ):
            if requirements.start_date is None:
                requirements.start_date = previous.start_date
            if requirements.start_date == previous.start_date and requirements.end_date is None:
                requirements.end_date = previous.end_date

    has_destination = bool(requirements.destinations) and all(
        _valid_place(city) for city in requirements.destinations
    )
    if lookup.kind == "transport":
        named_modes = [mode for mode, pattern in _MODE_PATTERNS if pattern.search(prompt)]
        if not resumed and len(named_modes) == 1 and not _MODE_EXCLUSION.search(prompt):
            requirements.preferred_modes = named_modes
        if not has_destination and not _valid_place(requirements.origin):
            return message("lookup.route", language)
        if not _valid_place(requirements.origin):
            return message("notice.missing_origin", language)
        if not has_destination:
            return message("lookup.destination", language)
        if requirements.destinations == [requirements.origin]:
            return message("notice.identical_places", language)
        if requirements.start_date is None or requirements.start_date < today:
            return message("lookup.transport_date", language)
        requirements.return_to_origin = requirements.return_to_origin is True
        if requirements.return_to_origin and (
            requirements.end_date is None or requirements.end_date < requirements.start_date
        ):
            return message("lookup.return_date", language)
        if not requirements.return_to_origin:
            requirements.end_date = requirements.start_date
    elif not has_destination:
        return message("lookup.destination", language)
    elif lookup.kind == "hotels":
        if (
            requirements.start_date is None or requirements.start_date < today
            or requirements.end_date is None or requirements.end_date <= requirements.start_date
        ):
            return message("lookup.hotel_dates", language)
    elif lookup.kind == "weather" and requirements.start_date is None:
        if _PAST_SIGNAL.search(prompt):
            return message("lookup.empty.weather", language)
        requirements.start_date = today
    return None


def _normalize_chat_text(prompt: str) -> str:
    return " ".join(prompt.casefold().split()).strip("!?. ,।")


def _social_reply_key(text: str) -> str | None:
    if _GREETING.fullmatch(text):
        return "assistant.greeting"
    if _CHECK_IN.fullmatch(text) or text in _HINGLISH_CHECK_INS:
        return "assistant.check_in"
    if text in {"thanks", "thank you", "thanks a lot", "shukriya", "dhanyavaad"}:
        return "assistant.thanks"
    return None


def is_social_message(prompt: str) -> bool:
    return _social_reply_key(_normalize_chat_text(prompt)) is not None


def build_social_reply(
    prompt: str,
    *,
    previous_trip: TripResponse | None,
    pending_lookup: FocusedLookup | None,
    trip_id: UUID | None = None,
) -> TripResponse | None:
    text = _normalize_chat_text(prompt)
    key = _social_reply_key(text)
    if key is None:
        return None
    previous_language = (
        pending_lookup.requirements.language if pending_lookup is not None
        else previous_trip.language if previous_trip is not None else None
    )
    language = (
        "hinglish"
        if text in _HINGLISH_CHECK_INS or text in {"namaste", "नमस्ते", "shukriya", "dhanyavaad"}
        else detect_language(prompt, previous=previous_language)
    )
    return TripResponse(
        trip_id=trip_id or uuid4(),
        status="completed",
        requirements=TripRequirements(language=language),
        assistant_reply=message(key, language),
        pending_lookup=pending_lookup,
        language=language,
        feasible=None,
        budget=empty_budget(),
    )


def build_intent_node(
    intent_model: IntentModel,
    *,
    now_provider: Callable[[], datetime] = india_now,
) -> Any:
    async def intent_node(state: TravelState) -> dict[str, Any]:
        user_prompt = state["user_prompt"]
        previous_trip = state["previous_trip"]
        pending_lookup = state.get("pending_lookup")
        social_reply = build_social_reply(
            user_prompt, previous_trip=previous_trip, pending_lookup=pending_lookup,
            trip_id=state["trip_id"],
        )
        if social_reply is not None:
            return {"final_response": social_reply}
        chat_text = _normalize_chat_text(user_prompt)
        preference_edit = _trip_preference_edit(chat_text, previous_trip) if pending_lookup is None else None
        response_focus: TripFocusKind | None = None
        language = detect_language(
            user_prompt, previous=(
                pending_lookup.requirements.language if pending_lookup is not None
                else previous_trip.language if previous_trip else None
            ),
        )
        requirements: TripRequirements | ConversationalReply | FocusedLookup
        if preference_edit is not None:
            requirements, response_focus = preference_edit
        elif pending_lookup is not None:
            if _RELATIVE_ANSWER.fullmatch(chat_text):
                requirements = TripRequirements()
            else:
                requirements = await intent_model.extract_requirements(
                    user_prompt=user_prompt, previous_trip=previous_trip, pending_lookup=pending_lookup,
                )
        else:
            requirements = await intent_model.extract_requirements(
                user_prompt=user_prompt,
                previous_trip=previous_trip,
            )
        now = now_provider()
        explicit_plan = bool(_PLAN_REQUEST.search(chat_text) and not _PLAN_EXCLUSION.search(chat_text))
        if explicit_plan and isinstance(requirements, FocusedLookup):
            requirements = requirements.requirements
        if (
            isinstance(requirements, TripRequirements) and preference_edit is None
            and not explicit_plan and _LOOKUP_REQUEST.search(chat_text)
            and any(pattern.search(chat_text) for _, pattern in _MODE_PATTERNS)
        ):
            requirements = FocusedLookup(kind="transport", requirements=requirements)
        resumed = False
        if pending_lookup is not None and not explicit_plan:
            if isinstance(requirements, TripRequirements):
                requirements = _merge_lookup(pending_lookup, requirements, chat_text, now)
                resumed = True
            elif isinstance(requirements, FocusedLookup) and requirements.kind == pending_lookup.kind:
                requirements = _merge_lookup(pending_lookup, requirements.requirements, chat_text, now)
                resumed = True
        if isinstance(requirements, FocusedLookup):
            clarification = _prepare_lookup(
                requirements, None if resumed else previous_trip, user_prompt, now, language,
                resumed=resumed,
            )
            if clarification is None:
                return {"requirements": requirements.requirements, "lookup_kind": requirements.kind}
            return {
                "final_response": TripResponse(
                    trip_id=state["trip_id"], status="completed", requirements=requirements.requirements,
                    assistant_reply=clarification, pending_lookup=requirements, language=language,
                    feasible=None, budget=empty_budget(),
                ),
            }
        if isinstance(requirements, ConversationalReply):
            return {
                "final_response": TripResponse(
                    trip_id=state["trip_id"],
                    status="completed",
                    requirements=TripRequirements(language=language),
                    assistant_reply=requirements.text,
                    language=language,
                    feasible=None,
                    budget=empty_budget(),
                ),
            }
        if preference_edit is None:
            _apply_relative_departure(requirements, user_prompt, now)
        blocking, notices = _apply_smart_intent(
            requirements,
            user_prompt=state["user_prompt"],
            previous_trip=state["previous_trip"],
            now=now,
            preserve_trip_preferences=preference_edit is not None,
        )
        all_notices = [*blocking, *notices]
        assumptions = [
            item.message for item in notices if item.severity == "assumption"
        ]
        suggested_followups = _suggested_followups(requirements, blocking)
        requirements.ambiguities = []
        if blocking:
            response = TripResponse(
                trip_id=state["trip_id"],
                status="needs_clarification",
                requirements=requirements,
                trip_type=requirements.trip_type,
                trip_type_reason=requirements.trip_type_reason,
                language=requirements.language,
                feasible=None,
                notices=all_notices,
                warnings=[item.message for item in all_notices],
                assumptions=assumptions,
                suggested_followups=suggested_followups,
                budget=empty_budget(),
            )
            return {
                "requirements": requirements,
                "status": "needs_clarification",
                "warnings": response.warnings,
                "notices": all_notices,
                "assumptions": assumptions,
                "suggested_followups": suggested_followups,
                "final_response": response,
            }
        if response_focus is None and previous_trip is not None and requirements.budget is not None:
            old = previous_trip.requirements
            if (
                old.budget != requirements.budget
                and old.origin == requirements.origin
                and old.destinations == requirements.destinations
                and old.start_date == requirements.start_date
                and old.end_date == requirements.end_date
            ):
                response_focus = "budget"
        return {
            "requirements": requirements,
            "response_focus": response_focus,
            "status": "completed",
            "warnings": [
                item.message for item in notices if item.severity == "info"
            ],
            "notices": notices,
            "assumptions": assumptions,
            "suggested_followups": suggested_followups,
        }

    return intent_node

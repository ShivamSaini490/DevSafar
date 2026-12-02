import re
from datetime import date, datetime, time, timedelta, timezone

INDIA_TIME_ZONE = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")

_DATE_WITH_YEAR_FORMATS = (
    "%d %b %Y",
    "%d %B %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d/%m/%Y",
)
_DATE_WITHOUT_YEAR_FORMATS = ("%d %b", "%d %B", "%b %d", "%B %d")
_DATETIME_WITH_YEAR_FORMATS = tuple(
    f"{date_format} {time_format}"
    for date_format in _DATE_WITH_YEAR_FORMATS
    for time_format in ("%H:%M", "%I:%M %p", "%I %p")
)
_DATETIME_WITHOUT_YEAR_FORMATS = tuple(
    f"{date_format} {time_format}"
    for date_format in _DATE_WITHOUT_YEAR_FORMATS
    for time_format in ("%H:%M", "%I:%M %p", "%I %p")
)
_DAYPART_PATTERN = r"subah|morning|dopahar|afternoon|shaam|evening|raat|night"
_TIME_WITH_PREFIX_RE = re.compile(
    rf"(?i)\b(?P<daypart>{_DAYPART_PATTERN})\s+"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?:baje|o'clock)?\b"
)
_TIME_WITH_SUFFIX_RE = re.compile(
    rf"(?i)\b(?P<hour>\d{{1,2}})(?::(?P<minute>\d{{2}}))?\s*baje"
    rf"(?:\s*(?P<daypart>{_DAYPART_PATTERN}))?\b"
)
_TIME_WITH_MERIDIEM_RE = re.compile(
    r"(?i)\b(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<daypart>am|pm)\b"
)
_TIME_24_HOUR_RE = re.compile(r"\b(?P<hour>[01]?\d|2[0-3]):(?P<minute>[0-5]\d)\b")
_MONTH_NAME_PATTERN = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?"
)
_DATE_PHRASE_PATTERN = (
    rf"(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_NAME_PATTERN})"
    rf"(?:\s+\d{{4}})?|(?:{_MONTH_NAME_PATTERN})\s+\d{{1,2}}"
    r"(?:st|nd|rd|th)?(?:\s+\d{4})?)"
)
_START_DATE_LOWER_BOUND_PATTERNS: tuple[tuple[re.Pattern[str], int, bool], ...] = (
    (
        re.compile(
            rf"\bon\s+or\s+after\s+(?P<date>{_DATE_PHRASE_PATTERN})\b",
            re.IGNORECASE,
        ),
        0,
        False,
    ),
    (
        re.compile(
            rf"\bfrom\s+(?P<date>{_DATE_PHRASE_PATTERN})\s+onwards?\b",
            re.IGNORECASE,
        ),
        0,
        False,
    ),
    (
        re.compile(
            rf"\bafter\s+(?P<date>{_DATE_PHRASE_PATTERN})\b",
            re.IGNORECASE,
        ),
        1,
        False,
    ),
    (
        re.compile(
            rf"\b(?P<date>{_DATE_PHRASE_PATTERN})\s+(?:ke|k)\s+baad\b",
            re.IGNORECASE,
        ),
        1,
        True,
    ),
)
_RETURN_CONTEXT_RE = re.compile(
    r"\b(?:return|back|wapas|laut(?:na|unga|enge|kar)?)\b",
    re.IGNORECASE,
)


def india_today() -> date:
    return india_now().date()


def india_now() -> datetime:
    return datetime.now(INDIA_TIME_ZONE)


def next_sensible_slot(value: datetime, *, minutes: int = 30) -> datetime:
    """Return the next strict clock slot in Asia/Kolkata."""

    localized = as_india_time(value).replace(second=0, microsecond=0)
    remainder = localized.minute % minutes
    advance = minutes - remainder if remainder else minutes
    return localized + timedelta(minutes=advance)


def _clean_human_datetime(value: str) -> str:
    cleaned = re.sub(r"(?i)(\d)(st|nd|rd|th)\b", r"\1", value.strip())
    cleaned = re.sub(r"(?i)\s+IST$", "", cleaned)
    return " ".join(cleaned.replace(",", " ").split())


def _roll_forward_year(value: date, *, not_before: date) -> date:
    candidate = value
    while candidate < not_before:
        candidate = candidate.replace(year=candidate.year + 1)
    return candidate


def parse_lenient_date(
    value: str,
    *,
    current_date: date,
    not_before: date | None = None,
) -> date:
    """Parse common model date strings and infer a missing future year."""

    cleaned = _clean_human_datetime(value)
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        pass
    for date_format in _DATE_WITH_YEAR_FORMATS:
        try:
            return datetime.strptime(cleaned, date_format).date()
        except ValueError:
            continue
    threshold = not_before or current_date
    for date_format in _DATE_WITHOUT_YEAR_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, date_format).date()
        except ValueError:
            continue
        candidate = parsed.replace(year=current_date.year)
        return _roll_forward_year(candidate, not_before=threshold)
    raise ValueError("Unsupported date format")


def extract_start_date_lower_bound(value: str, *, current_date: date) -> date | None:
    """Extract an explicit earliest trip start date from common English/Hinglish phrasing."""

    for pattern, day_offset, check_following_context in _START_DATE_LOWER_BOUND_PATTERNS:
        for match in pattern.finditer(value):
            nearby_prefix = value[max(0, match.start() - 32) : match.start()]
            nearby_suffix = value[match.end() : match.end() + 24]
            if _RETURN_CONTEXT_RE.search(nearby_prefix) or (
                check_following_context and _RETURN_CONTEXT_RE.search(nearby_suffix)
            ):
                continue
            try:
                parsed = parse_lenient_date(
                    match.group("date"),
                    current_date=current_date,
                )
            except ValueError:
                continue
            return parsed + timedelta(days=day_offset)
    return None


def parse_lenient_india_datetime(
    value: str,
    *,
    current_date: date,
    not_before: date | None = None,
) -> datetime:
    """Parse common model deadlines and normalize them to Asia/Kolkata."""

    cleaned = _clean_human_datetime(value)
    try:
        return as_india_time(datetime.fromisoformat(cleaned.replace("Z", "+00:00")))
    except ValueError:
        pass
    for datetime_format in _DATETIME_WITH_YEAR_FORMATS:
        try:
            return as_india_time(datetime.strptime(cleaned, datetime_format))
        except ValueError:
            continue
    threshold = not_before or current_date
    for datetime_format in _DATETIME_WITHOUT_YEAR_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, datetime_format)
        except ValueError:
            continue
        candidate = parsed.replace(year=current_date.year)
        candidate_date = _roll_forward_year(candidate.date(), not_before=threshold)
        return as_india_time(candidate.replace(year=candidate_date.year))
    raise ValueError("Unsupported datetime format")


def extract_explicit_time(value: str) -> time | None:
    """Extract a user-written clock time, including common Hinglish dayparts."""

    matches = [
        match
        for pattern in (
            _TIME_WITH_PREFIX_RE,
            _TIME_WITH_SUFFIX_RE,
            _TIME_WITH_MERIDIEM_RE,
            _TIME_24_HOUR_RE,
        )
        for match in pattern.finditer(value)
    ]
    if not matches:
        return None
    match = max(matches, key=lambda item: item.start())
    hour = int(match.group("hour"))
    minute = int(match.groupdict().get("minute") or 0)
    daypart = (match.groupdict().get("daypart") or "").casefold()
    if hour > 23 or minute > 59:
        return None
    if daypart in {"subah", "morning", "am"}:
        hour = 0 if hour == 12 else hour
    elif daypart in {"dopahar", "afternoon", "shaam", "evening", "pm"}:
        if hour < 12:
            hour += 12
    elif daypart in {"raat", "night"}:
        if hour == 12:
            hour = 0
        elif hour < 12:
            hour += 12
    if hour > 23:
        return None
    return time(hour=hour, minute=minute)


def as_india_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=INDIA_TIME_ZONE)
    return value.astimezone(INDIA_TIME_ZONE)


def at_india_time(value: date, *, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(
        value,
        time(hour=hour, minute=minute),
        tzinfo=INDIA_TIME_ZONE,
    )

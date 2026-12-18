"""Fixed Telugu phrases for supported medication instructions and timing."""

import re

TELUGU_TERMS = {
    "once daily": "రోజుకు ఒకసారి",
    "twice daily": "రోజుకు రెండు సార్లు",
    "twice a day": "రోజుకు రెండు సార్లు",
    "three times daily": "రోజుకు మూడు సార్లు",
    "at night": "రాత్రి",
    "with food": "భోజనంతో",
    "after food": "భోజనం తర్వాత",
    "before food": "భోజనం ముందు",
    "on an empty stomach": "ఖాళీ కడుపుతో",
    "for {n} days": "{n} రోజులు పాటు",
    "for {n} weeks": "{n} వారాలు పాటు",
    "in {n} weeks": "{n} వారాల్లో",
}

_WEEKS = re.compile(r"^(?:in\s+)?(\d+)\s+weeks$", re.IGNORECASE)
_COURSE_WEEKS = re.compile(r"^x\s*(\d+)\s+weeks$", re.IGNORECASE)
_DAYS = re.compile(r"^for\s+(\d+)\s+days$", re.IGNORECASE)
_CLOCK_PHRASE = re.compile(
    r"^\s*(?:at|by|around)?\s*"
    r"(?P<hour>1[0-2]|0?[1-9])(?::(?P<minute>[0-5]\d))?\s*"
    r"(?P<meridiem>a\.?\s*m\.?|p\.?\s*m\.?)\s*$",
    re.IGNORECASE,
)
_FOOD_PHRASE = re.compile(
    r"\b(?:on an empty stomach|(?:with|after|before|without)\s+(?:the\s+)?"
    r"(?:food|meals?)|food|meals?)\b",
    re.IGNORECASE,
)


def _clock_part_to_telugu(part: str) -> str | None:
    match = _CLOCK_PHRASE.fullmatch(part)
    if match is None:
        return None
    hour = int(match.group("hour"))
    minute = match.group("minute")
    meridiem = match.group("meridiem").replace(".", "").replace(" ", "").casefold()
    clock_digits = f"{match.group('hour').lstrip('0') or '12'}:{minute}" if minute else f"{hour}"
    if meridiem == "am":
        period = "రాత్రి" if hour == 12 else "ఉదయం"
    else:
        if hour == 12 or hour < 4:
            period = "మధ్యాహ్నం"
        elif hour < 7:
            period = "సాయంత్రం"
        else:
            period = "రాత్రి"
    return f"{period} {clock_digits}"


def lookup_telugu_phrase(phrase: str) -> str | None:
    normalized = " ".join(phrase.casefold().split())
    if normalized in TELUGU_TERMS:
        return TELUGU_TERMS[normalized]

    weeks = _WEEKS.fullmatch(normalized)
    if weeks:
        return TELUGU_TERMS["in {n} weeks"].format(n=weeks.group(1))

    course_weeks = _COURSE_WEEKS.fullmatch(normalized)
    if course_weeks:
        return TELUGU_TERMS["for {n} weeks"].format(n=course_weeks.group(1))

    days = _DAYS.fullmatch(normalized)
    if days:
        return TELUGU_TERMS["for {n} days"].format(n=days.group(1))

    stripped_at = re.sub(r"^(?:at|by|around)\s+", "", normalized, flags=re.IGNORECASE)
    parts = [p.strip() for p in re.split(r"\s*(?:,|and)\s*", stripped_at) if p.strip()]
    if parts and all(_CLOCK_PHRASE.fullmatch(part) for part in parts):
        translated_parts = [_clock_part_to_telugu(part) for part in parts]
        if all(translated_parts):
            return ", ".join(part for part in translated_parts if part) + " గంటలకు"

    return None


def food_phrase(source_quote: str) -> str | None:
    match = _FOOD_PHRASE.search(source_quote)
    return match.group(0) if match else None

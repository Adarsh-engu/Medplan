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
_FOOD_PHRASE = re.compile(
    r"\b(?:on an empty stomach|(?:with|after|before|without)\s+(?:the\s+)?"
    r"(?:food|meals?)|food|meals?)\b",
    re.IGNORECASE,
)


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

    return None


def food_phrase(source_quote: str) -> str | None:
    match = _FOOD_PHRASE.search(source_quote)
    return match.group(0) if match else None

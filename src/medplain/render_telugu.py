"""Deterministic Telugu rendering for care plans using fixed phrase lookups."""

import re
from collections.abc import Mapping

from medplain.schema import CarePlan
from medplain.telugu_terms import TELUGU_TERMS
from medplain.translate_te import TranslationResult, translation_key

_FOOD_PHRASE = re.compile(
    r"\b(?:on an empty stomach|(?:with|after|before|without)\s+(?:the\s+)?"
    r"(?:food|meals?)|food|meals?)\b",
    re.IGNORECASE,
)
_WEEKS = re.compile(r"^(?:in\s+)?(\d+)\s+weeks$", re.IGNORECASE)
_DAYS = re.compile(r"^for\s+(\d+)\s+days$", re.IGNORECASE)
_WHITESPACE = re.compile(r"\s+")


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _lookup_phrase(phrase: str) -> str | None:
    normalized = _normalize(phrase)
    if normalized in TELUGU_TERMS:
        return TELUGU_TERMS[normalized]

    weeks = _WEEKS.fullmatch(normalized)
    if weeks:
        return TELUGU_TERMS["in {n} weeks"].format(n=weeks.group(1))

    days = _DAYS.fullmatch(normalized)
    if days:
        return TELUGU_TERMS["for {n} days"].format(n=days.group(1))

    return None


def _source_spelling(value: str, source_quote: str) -> str:
    words = _WHITESPACE.split(value.strip())
    pattern = r"\s+".join(re.escape(word) for word in words)
    match = re.search(pattern, source_quote, re.IGNORECASE)
    return match.group(0) if match else value


def _food_instruction(source_quote: str) -> tuple[str | None, bool]:
    match = _FOOD_PHRASE.search(source_quote)
    if match is None:
        return None, False
    phrase = match.group(0)
    translated = _lookup_phrase(phrase)
    if translated is None:
        return f"[{phrase}]", True
    return translated, False


def render_telugu(
    plan: CarePlan,
    translations: Mapping[str, TranslationResult] | None = None,
) -> str:
    """Render a care plan with fixed phrases and explicit review markers."""
    sections = ["మీ మందులు"]

    if plan.medications:
        for medication in plan.medications:
            medication_needs_review = False
            name = _source_spelling(medication.name, medication.source_quote)
            dose = _source_spelling(medication.dose, medication.source_quote)
            frequency = _lookup_phrase(medication.frequency)
            parts: list[str] = []
            if frequency is None:
                frequency = f"[{medication.frequency}]"
                medication_needs_review = True
            parts.append(frequency)

            if medication.with_food is not None:
                food, food_needs_review = _food_instruction(medication.source_quote)
                if food is None:
                    food = "[food instruction]"
                    food_needs_review = True
                parts.append(food)
                medication_needs_review = medication_needs_review or food_needs_review

            if medication.duration_days is not None:
                duration = _lookup_phrase(f"for {medication.duration_days} days")
                if duration is None:
                    duration = f"[for {medication.duration_days} days]"
                    medication_needs_review = True
                parts.append(duration)

            review_marker = " (needs_review)" if medication_needs_review else ""
            sections.append(
                f"- {name} {dose}: {', '.join(parts)} తీసుకోండి.{review_marker}"
            )
    else:
        sections.append("- వివరాలు లేవు. అసలు పత్రం చూడండి.")

    if translations is not None:
        diagnosis = translations[translation_key("diagnosis_summary")]
        if diagnosis.machine_translated:
            sections.insert(
                0,
                f"మీ ఆరోగ్యం: {diagnosis.text} (machine translated, please verify)",
            )
        else:
            sections.insert(
                0,
                f"మీ ఆరోగ్యం: మూల వాక్యం: {diagnosis.text} (needs_translation_review)",
            )

    sections.append("\nజాగ్రత్తగా ఉండండి")
    if plan.warnings:
        for index, warning in enumerate(plan.warnings):
            translation = (
                translations.get(translation_key("warning", index))
                if translations is not None
                else None
            )
            sections.append(_free_text_line(warning.source_quote, translation))
    else:
        sections.append("- వివరాలు లేవు. అసలు పత్రం చూడండి.")

    sections.append("\nతదుపరి సందర్శన")
    if plan.follow_ups:
        for index, follow_up in enumerate(plan.follow_ups):
            translation = (
                translations.get(translation_key("follow_up", index))
                if translations is not None
                else None
            )
            timing = ""
            if follow_up.when:
                translated_when = _lookup_phrase(follow_up.when)
                if translated_when is None:
                    translated_when = f"[{follow_up.when}] (needs_review)"
                timing = f"- {translated_when}\n"
            prefix = "  " if timing else "- "
            sections.append(
                f"{timing}{_free_text_line(follow_up.source_quote, translation, prefix=prefix)}"
            )
    else:
        sections.append("- వివరాలు లేవు. అసలు పత్రం చూడండి.")

    sections.append("\nరోజువారీ అలవాట్లు")
    if plan.lifestyle_advice:
        for index, advice in enumerate(plan.lifestyle_advice):
            translation = (
                translations.get(translation_key("lifestyle_advice", index))
                if translations is not None
                else None
            )
            sections.append(_free_text_line(advice.source_quote, translation))
    else:
        sections.append("- వివరాలు లేవు. అసలు పత్రం చూడండి.")

    return "\n".join(sections)


def _free_text_line(
    source_quote: str,
    translation: TranslationResult | None,
    *,
    prefix: str = "- ",
) -> str:
    if translation is not None and translation.machine_translated:
        return f"{prefix}{translation.text} (machine translated, please verify)"
    fallback = translation.text if translation is not None else source_quote
    return f"{prefix}మూల వాక్యం: {fallback} (needs_translation_review)"

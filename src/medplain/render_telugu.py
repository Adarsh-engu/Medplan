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
_COURSE_WEEKS = re.compile(r"^x\s*(\d+)\s+weeks$", re.IGNORECASE)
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

    course_weeks = _COURSE_WEEKS.fullmatch(normalized)
    if course_weeks:
        return TELUGU_TERMS["for {n} weeks"].format(n=course_weeks.group(1))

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
    sections: list[str] = []

    if plan.medications:
        sections.append("మీ మందులు")
        for medication in plan.medications:
            medication_needs_review = False
            name = _source_spelling(medication.name, medication.source_quote)
            dose = (
                _source_spelling(medication.dose, medication.source_quote)
                if medication.dose
                else None
            )
            parts: list[str] = []
            if medication.frequency:
                frequency = _lookup_phrase(medication.frequency)
                if frequency is None:
                    frequency = f"[{medication.frequency}]"
                    medication_needs_review = True
                parts.append(frequency)

            if medication.route:
                parts.append(f"[{medication.route}]")
                medication_needs_review = True

            if medication.with_food is not None:
                food, food_needs_review = _food_instruction(medication.source_quote)
                if food is None:
                    food = "[food instruction]"
                    food_needs_review = True
                parts.append(food)
                medication_needs_review = medication_needs_review or food_needs_review

            duration_phrase = medication.duration_text or (
                f"for {medication.duration_days} days"
                if medication.duration_days is not None
                else None
            )
            if duration_phrase is not None:
                duration = _lookup_phrase(duration_phrase)
                if duration is None:
                    duration = f"[{duration_phrase}]"
                    medication_needs_review = True
                parts.append(duration)

            review_marker = " (needs_review)" if medication_needs_review else ""
            instructions = f"{', '.join(parts)} " if parts else ""
            medicine_details = f"{name} {dose}" if dose else name
            if parts:
                sections.append(
                    f"- {medicine_details}: {instructions}తీసుకోండి.{review_marker}"
                )
            else:
                sections.append(f"- {medicine_details}.{review_marker}")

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

    patient_warnings = [warning for warning in plan.warnings if not warning.diagnostic]
    if patient_warnings:
        sections.append("\nజాగ్రత్తగా ఉండండి")
        for index, warning in enumerate(patient_warnings):
            translation = (
                translations.get(translation_key("warning", index))
                if translations is not None
                else None
            )
            sections.append(_free_text_line(warning.source_quote, translation))

    if plan.instructions:
        sections.append("\nసూచనలు")
        for index, instruction in enumerate(plan.instructions):
            translation = (
                translations.get(translation_key("instruction", index))
                if translations is not None
                else None
            )
            sections.append(_free_text_line(instruction.source_quote, translation))

    if plan.follow_ups:
        sections.append("\nతదుపరి సందర్శన")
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
                normalized_instruction = " ".join(
                    follow_up.instruction.casefold().split()
                )
                normalized_source = " ".join(follow_up.source_quote.casefold().split())
                normalized_when = " ".join(follow_up.when.casefold().split())
                if (
                    normalized_when not in normalized_instruction
                    and normalized_when not in normalized_source
                ):
                    timing = f"- {translated_when}\n"
            prefix = "  " if timing else "- "
            sections.append(
                f"{timing}{_free_text_line(follow_up.source_quote, translation, prefix=prefix)}"
            )

    if plan.lifestyle_advice or plan.diet:
        sections.append("\nరోజువారీ అలవాట్లు")
        for index, diet in enumerate(plan.diet):
            translation = (
                translations.get(translation_key("diet", index))
                if translations is not None
                else None
            )
            sections.append(
                _free_text_line(diet.source_quote, translation, prefix="- ఆహారం: ")
            )
        for index, advice in enumerate(plan.lifestyle_advice):
            translation = (
                translations.get(translation_key("lifestyle_advice", index))
                if translations is not None
                else None
            )
            sections.append(_free_text_line(advice.source_quote, translation))

    if plan.condition_on_discharge:
        sections.append("\nడిశ్చార్జ్ సమయంలో")
        for index, condition in enumerate(plan.condition_on_discharge):
            translation = (
                translations.get(translation_key("condition_on_discharge", index))
                if translations is not None
                else None
            )
            sections.append(_free_text_line(condition.source_quote, translation))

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

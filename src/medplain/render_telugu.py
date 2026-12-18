"""Render care plans in Telugu, falling back to whole English items for review."""

import re
from collections.abc import Mapping

from medplain.render_utils import strip_segment_citations
from medplain.schema import CarePlan
from medplain.telugu_terms import food_phrase, lookup_telugu_phrase
from medplain.translate_te import TranslationResult, translation_key

_WHITESPACE = re.compile(r"\s+")
_LINE_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")


def _source_spelling(value: str, source_quote: str) -> str:
    words = _WHITESPACE.split(value.strip())
    pattern = r"\s+".join(re.escape(word) for word in words)
    match = re.search(pattern, source_quote, re.IGNORECASE)
    return match.group(0) if match else value


def _component_translation(
    phrase: str,
    translations: Mapping[str, TranslationResult] | None,
    key: str,
) -> TranslationResult:
    if translations is not None and key in translations:
        return translations[key]
    glossary_translation = lookup_telugu_phrase(phrase)
    if glossary_translation is not None:
        return TranslationResult(glossary_translation, False, False)
    return TranslationResult(
        phrase,
        False,
        True,
        review_reason="No translation was provided for this phrase.",
    )


def render_telugu(
    plan: CarePlan,
    translations: Mapping[str, TranslationResult] | None = None,
) -> str:
    """Render Telugu, keeping failed items as separate English fallback lines."""
    sections: list[str] = []

    if plan.medications:
        sections.append("మీ మందులు")
        for index, medication in enumerate(plan.medications):
            name = _source_spelling(medication.name, medication.source_quote)
            dose = (
                _source_spelling(medication.dose, medication.source_quote)
                if medication.dose
                else None
            )
            purpose = ""
            if medication.plain_language_purpose:
                purpose_translation = _get_translation(
                    translations,
                    "medication_purpose",
                    index,
                )
                if purpose_translation is None or purpose_translation.needs_translation_review:
                    sections.append(f"- {medication.source_quote}")
                    continue
                purpose = f" ({purpose_translation.text})"
            components: list[TranslationResult] = []
            if medication.frequency:
                components.append(
                    _component_translation(
                        medication.frequency,
                        translations,
                        translation_key("medication_frequency", index),
                    )
                )
            if medication.route:
                components.append(
                    _component_translation(
                        medication.route,
                        translations,
                        translation_key("medication_route", index),
                    )
                )
            if medication.with_food is not None:
                phrase = food_phrase(medication.source_quote)
                if phrase is None:
                    components.append(
                        TranslationResult(
                            "",
                            False,
                            True,
                            review_reason="Food instruction has no source phrase.",
                        )
                    )
                else:
                    components.append(
                        _component_translation(
                            phrase,
                            translations,
                            translation_key("medication_food", index),
                        )
                    )

            duration_phrase = medication.duration_text or (
                f"for {medication.duration_days} days"
                if medication.duration_days is not None
                else None
            )
            if duration_phrase is not None:
                components.append(
                    _component_translation(
                        duration_phrase,
                        translations,
                        translation_key("medication_duration", index),
                    )
                )

            if any(component.needs_translation_review for component in components):
                sections.append(f"- {medication.source_quote}")
            elif components:
                medicine_details = f"{name} {dose}" if dose else name
                instructions = ", ".join(
                    component.text.strip().rstrip(".,;:").strip() for component in components
                )
                closing_verb = "తీసుకోండి." if index % 2 == 0 else "వాడండి."
                sections.append(f"- {medicine_details}{purpose}: {instructions} {closing_verb}")
            else:
                sections.append(f"- {name}{f' {dose}' if dose else ''}{purpose}.")

    if plan.stop_medicines:
        sections.append("\nఆపాల్సిన మందులు")
        for index, item in enumerate(plan.stop_medicines):
            translation = _get_translation(translations, "stop_medicine", index)
            if translation is not None and not translation.needs_translation_review:
                sections.append(f"- {_clean_line(translation.text)}")
            else:
                stopped = _clean_line(item.text)
                source_line = _clean_line(item.source_quote)
                sections.append(f"- {stopped} మందును ఆపండి. ({source_line})")

    if plan.allergies:
        sections.append("\nఅలెర్జీలు")
        for index, item in enumerate(plan.allergies):
            translation = _get_translation(translations, "allergy", index)
            sections.append(_free_text_line(item.source_quote, translation))

    if plan.restrictions:
        sections.append("\nనియంత్రణలు")
        for index, item in enumerate(plan.restrictions):
            translation = _get_translation(translations, "restriction", index)
            sections.append(_free_text_line(item.source_quote, translation))

    if plan.continue_previous_medications:
        sections.append("\nమునుపటి మందులు")
        sections.append("- ఇప్పటికే వాడుతున్న మందులను మునుపటిలాగే కొనసాగించండి.")

    diagnosis = _get_translation(translations, "diagnosis_summary")
    if diagnosis is not None and not diagnosis.needs_translation_review:
        sections.insert(0, f"మీ ఆరోగ్యం: {diagnosis.text}")
    else:
        sections.insert(0, f"- {plan.diagnosis_summary.source_quote}")

    patient_warnings = [warning for warning in plan.warnings if not warning.diagnostic]
    if patient_warnings:
        sections.append("\nజాగ్రత్తగా ఉండండి")
        for index, warning in enumerate(patient_warnings):
            translation = _get_translation(translations, "warning", index)
            sections.append(_free_text_line(warning.source_quote, translation))

    if plan.instructions:
        sections.append("\nసూచనలు")
        for index, instruction in enumerate(plan.instructions):
            translation = _get_translation(translations, "instruction", index)
            sections.append(_free_text_line(instruction.source_quote, translation))

    if plan.wound_care:
        sections.append("\nగాయం సంరక్షణ")
        for index, item in enumerate(plan.wound_care):
            translation = _get_translation(translations, "wound_care", index)
            sections.append(_free_text_line(item.source_quote, translation))

    if plan.other_advice:
        sections.append("\nఇతర సూచనలు")
        for index, item in enumerate(plan.other_advice):
            translation = _get_translation(translations, "other_advice", index)
            sections.append(_free_text_line(item.source_quote, translation))

    if plan.follow_ups:
        sections.append("\nతదుపరి సందర్శన")
        for index, follow_up in enumerate(plan.follow_ups):
            translation = _get_translation(translations, "follow_up", index)
            if translation is None or translation.needs_translation_review:
                rendered_follow_up = follow_up.source_quote
                sections.append(f"- {_clean_line(rendered_follow_up)}")
                missing_bring = [
                    item
                    for item in follow_up.bring
                    if " ".join(item.casefold().split())
                    not in " ".join(rendered_follow_up.casefold().split())
                ]
                if missing_bring:
                    sections.append(
                        f"- తీసుకురావాల్సినవి: "
                        f"{', '.join(_clean_line(item) for item in missing_bring)}"
                    )
                continue

            timing = ""
            rendered_follow_up = translation.text
            use_source_quote = False
            if follow_up.when:
                normalized_instruction = " ".join(follow_up.instruction.casefold().split())
                normalized_source = " ".join(follow_up.source_quote.casefold().split())
                normalized_when = " ".join(follow_up.when.casefold().split())
                if (
                    normalized_when not in normalized_instruction
                    and normalized_when not in normalized_source
                ):
                    when_translation = _component_translation(
                        follow_up.when,
                        translations,
                        translation_key("follow_up_when", index),
                    )
                    if when_translation.needs_translation_review:
                        rendered_follow_up = follow_up.source_quote
                        use_source_quote = True
                    else:
                        timing = f"- {when_translation.text}\n"
            if use_source_quote:
                sections.append(f"- {_clean_line(rendered_follow_up)}")
            else:
                prefix = "  " if timing else "- "
                sections.append(f"{timing}{prefix}{_clean_line(rendered_follow_up)}")
            normalized_rendered = " ".join(rendered_follow_up.casefold().split())
            missing_bring = [
                item
                for item in follow_up.bring
                if " ".join(item.casefold().split()) not in normalized_rendered
            ]
            if missing_bring:
                sections.append(
                    f"- తీసుకురావాల్సినవి: "
                    f"{', '.join(_clean_line(item) for item in missing_bring)}"
                )

    if plan.lifestyle_advice or plan.diet:
        sections.append("\nరోజువారీ అలవాట్లు")
        for index, diet in enumerate(plan.diet):
            translation = _get_translation(translations, "diet", index)
            if translation is not None and not translation.needs_translation_review:
                sections.append(f"- ఆహారం: {translation.text}")
            else:
                sections.append(f"- {_clean_line(diet.source_quote)}")
        for index, advice in enumerate(plan.lifestyle_advice):
            translation = _get_translation(translations, "lifestyle_advice", index)
            sections.append(_free_text_line(advice.source_quote, translation))

    if plan.condition_on_discharge:
        sections.append("\nడిశ్చార్జ్ సమయంలో")
        for index, condition in enumerate(plan.condition_on_discharge):
            translation = _get_translation(translations, "condition_on_discharge", index)
            sections.append(_free_text_line(condition.source_quote, translation))

    return strip_segment_citations("\n".join(sections))


def _clean_line(value: str) -> str:
    """One plan item is one line: no leading marker, no wrapped source text.

    Discharge summaries wrap sentences across lines and the translator
    sometimes returns the marker it was given. Either one leaves the
    read-aloud pausing mid sentence or saying "dash" before an item.
    """
    return _WHITESPACE.sub(" ", _LINE_MARKER.sub("", value)).strip()


def _free_text_line(
    source_quote: str,
    translation: TranslationResult | None,
) -> str:
    if translation is None or translation.needs_translation_review:
        return f"- {_clean_line(source_quote)}"
    return f"- {_clean_line(translation.text)}"


def _get_translation(
    translations: Mapping[str, TranslationResult] | None,
    item_type: str,
    index: int | None = None,
) -> TranslationResult | None:
    if translations is None:
        return None
    key = translation_key(item_type, index) if index is not None else item_type
    return translations.get(key)

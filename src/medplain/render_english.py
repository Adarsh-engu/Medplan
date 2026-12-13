"""Deterministic patient-friendly English rendering for care plans."""

from collections.abc import Mapping

from medplain.schema import CarePlan
from medplain.translate_te import TranslationResult, translation_key


def _sentence(text: str) -> str:
    if text.endswith((".", "!", "?")):
        return text
    return f"{text}."


def render_english(
    plan: CarePlan,
    translations: Mapping[str, TranslationResult] | None = None,
) -> str:
    """Render a care plan with fixed templates and no language-model calls."""
    if plan.medications:
        sections = ["Your medicines"]
        for medication in plan.medications:
            details = [medication.dose] if medication.dose else []
            if medication.route:
                details.append(medication.route)
            if medication.frequency:
                details.append(medication.frequency)
            food = (
                " with food"
                if medication.with_food is True
                else " without food"
                if medication.with_food is False
                else ""
            )
            duration_text = medication.duration_text
            if duration_text:
                duration_text = duration_text.strip()
                if duration_text.casefold().startswith("x"):
                    duration_text = duration_text[1:].strip()
                if not duration_text.casefold().startswith("for "):
                    duration_text = f"for {duration_text}"
            elif medication.duration_days is not None:
                duration_text = f"for {medication.duration_days} days"
            duration = f" {duration_text}" if duration_text else ""
            if details or food or duration:
                sections.append(
                    f"- {medication.name}: Take {' '.join(details)}{food}{duration}."
                )
            else:
                sections.append(f"- {medication.name}.")
    else:
        sections = []

    if translations is not None:
        sections.insert(
            0,
            f"Diagnosis: {plan.diagnosis_summary.text}"
            f"{_translation_marker(translations, translation_key('diagnosis_summary'))}",
        )

    if plan.instructions:
        sections.append("\nInstructions")
        sections.extend(
            f"- {_sentence(instruction.text)}"
            f"{_translation_marker(translations, translation_key('instruction', index))}"
            for index, instruction in enumerate(plan.instructions)
        )

    patient_warnings = [warning for warning in plan.warnings if not warning.diagnostic]
    if patient_warnings:
        sections.append("\nWatch out for")
        sections.extend(
            f"- {_sentence(warning.text)}"
            f"{_translation_marker(translations, translation_key('warning', index))}"
            for index, warning in enumerate(patient_warnings)
        )

    if plan.follow_ups:
        sections.append("\nYour next visit")
        for index, follow_up in enumerate(plan.follow_ups):
            instruction = _sentence(follow_up.instruction)
            marker = _translation_marker(
                translations, translation_key("follow_up", index)
            )
            normalized_instruction = " ".join(follow_up.instruction.casefold().split())
            normalized_when = " ".join((follow_up.when or "").casefold().split())
            if follow_up.when and normalized_when not in normalized_instruction:
                when = follow_up.when[0].upper() + follow_up.when[1:]
                sections.append(f"- {when}: {instruction}{marker}")
            else:
                sections.append(f"- {instruction}{marker}")

    if plan.lifestyle_advice or plan.diet:
        sections.append("\nDaily habits")
        sections.extend(
            f"- Diet: {_sentence(diet.text)}"
            f"{_translation_marker(translations, translation_key('diet', index))}"
            for index, diet in enumerate(plan.diet)
        )
        sections.extend(
            f"- {_sentence(advice.text)}"
            f"{_translation_marker(translations, translation_key('lifestyle_advice', index))}"
            for index, advice in enumerate(plan.lifestyle_advice)
        )

    if plan.condition_on_discharge:
        sections.append("\nCondition on discharge")
        sections.extend(
            f"- {_sentence(condition.text)}"
            f"{_translation_marker(translations, translation_key('condition_on_discharge', index))}"
            for index, condition in enumerate(plan.condition_on_discharge)
        )

    return "\n".join(sections)


def _translation_marker(
    translations: Mapping[str, TranslationResult] | None,
    key: str,
) -> str:
    if translations is None or key not in translations:
        return ""
    result = translations[key]
    if result.machine_translated:
        return " (machine translated, please verify)"
    if result.needs_translation_review:
        return " (needs_translation_review)"
    return ""

"""Deterministic patient-friendly English rendering for care plans."""

import re
from collections.abc import Mapping

from medplain.render_utils import strip_segment_citations
from medplain.schema import CarePlan
from medplain.translate_te import TranslationResult


def _sentence(text: str) -> str:
    if text.endswith((".", "!", "?")):
        return text
    return f"{text}."


def _stop_medicine_line(source_quote: str) -> str:
    source_text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", source_quote)
    return f"- {source_text}"


def render_english(
    plan: CarePlan,
    translations: Mapping[str, TranslationResult] | None = None,
) -> str:
    """Render a care plan with fixed templates and no language-model calls."""
    sections = [f"Diagnosis: {plan.diagnosis_summary.text}"]

    if plan.medications:
        sections.append("Your medicines")
        for medication in plan.medications:
            medication_label = medication.name
            if medication.plain_language_purpose:
                medication_label += f" ({medication.plain_language_purpose})"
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
                sections.append(f"- {medication_label}: Take {' '.join(details)}{food}{duration}.")
            else:
                sections.append(f"- {medication_label}.")
    if plan.instructions:
        sections.append("\nInstructions")
        sections.extend(f"- {_sentence(instruction.text)}" for instruction in plan.instructions)

    if plan.wound_care:
        sections.append("\nWound care")
        sections.extend(f"- {_sentence(item.text)}" for item in plan.wound_care)

    if plan.other_advice:
        sections.append("\nOther advice")
        sections.extend(f"- {_sentence(item.text)}" for item in plan.other_advice)

    if plan.stop_medicines:
        sections.append("\nMedicines to stop")
        sections.extend(_stop_medicine_line(item.source_quote) for item in plan.stop_medicines)

    if plan.allergies:
        sections.append("\nAllergies")
        sections.extend(f"- {_sentence(item.text)}" for item in plan.allergies)

    if plan.restrictions:
        sections.append("\nRestrictions")
        sections.extend(f"- {_sentence(item.text)}" for item in plan.restrictions)

    if plan.continue_previous_medications:
        sections.append("\nContinue previous medicines")
        sections.append("- Continue the medicines you were already taking as before.")

    patient_warnings = [warning for warning in plan.warnings if not warning.diagnostic]
    if patient_warnings:
        sections.append("\nWatch out for")
        sections.extend(f"- {_sentence(warning.text)}" for warning in patient_warnings)

    if plan.follow_ups:
        sections.append("\nYour next visit")
        for follow_up in plan.follow_ups:
            instruction = _sentence(follow_up.instruction)
            normalized_instruction = " ".join(follow_up.instruction.casefold().split())
            normalized_when = " ".join((follow_up.when or "").casefold().split())
            if follow_up.when and normalized_when not in normalized_instruction:
                when = follow_up.when[0].upper() + follow_up.when[1:]
                line = f"- {when}: {instruction}"
            else:
                line = f"- {instruction}"
            missing_bring = [
                item
                for item in follow_up.bring
                if " ".join(item.casefold().split())
                not in " ".join(follow_up.instruction.casefold().split())
            ]
            if missing_bring:
                line += f" Bring: {', '.join(missing_bring)}."
            sections.append(line)

    if plan.lifestyle_advice or plan.diet:
        sections.append("\nDaily habits")
        sections.extend(f"- Diet: {_sentence(diet.text)}" for diet in plan.diet)
        sections.extend(f"- {_sentence(advice.text)}" for advice in plan.lifestyle_advice)

    if plan.condition_on_discharge:
        sections.append("\nCondition on discharge")
        sections.extend(
            f"- {_sentence(condition.text)}" for condition in plan.condition_on_discharge
        )

    return strip_segment_citations("\n".join(sections))

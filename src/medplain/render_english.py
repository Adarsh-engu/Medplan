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
    sections = ["Your medicines"]
    if plan.medications:
        for medication in plan.medications:
            food = (
                " with food"
                if medication.with_food is True
                else " without food"
                if medication.with_food is False
                else ""
            )
            duration = (
                f" for {medication.duration_days} days"
                if medication.duration_days is not None
                else ""
            )
            sections.append(
                f"- {medication.name}: Take {medication.dose} {medication.frequency}"
                f"{food}{duration}."
            )
    else:
        sections.append("- Not extracted, check the original summary.")

    if translations is not None:
        sections.insert(
            0,
            f"Diagnosis: {plan.diagnosis_summary.text}"
            f"{_translation_marker(translations, translation_key('diagnosis_summary'))}",
        )

    sections.append("\nWatch out for")
    if plan.warnings:
        sections.extend(
            f"- {_sentence(warning.text)}"
            f"{_translation_marker(translations, translation_key('warning', index))}"
            for index, warning in enumerate(plan.warnings)
        )
    else:
        sections.append("- Not extracted, check the original summary.")

    sections.append("\nYour next visit")
    if plan.follow_ups:
        for index, follow_up in enumerate(plan.follow_ups):
            instruction = _sentence(follow_up.instruction)
            marker = _translation_marker(
                translations, translation_key("follow_up", index)
            )
            if follow_up.when:
                when = follow_up.when[0].upper() + follow_up.when[1:]
                sections.append(f"- {when}: {instruction}{marker}")
            else:
                sections.append(f"- {instruction}{marker}")
    else:
        sections.append("- Not extracted, check the original summary.")

    sections.append("\nDaily habits")
    if plan.lifestyle_advice:
        sections.extend(
            f"- {_sentence(advice.text)}"
            f"{_translation_marker(translations, translation_key('lifestyle_advice', index))}"
            for index, advice in enumerate(plan.lifestyle_advice)
        )
    else:
        sections.append("- Not extracted, check the original summary.")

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

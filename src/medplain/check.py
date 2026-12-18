"""Faithfulness checks for rendered care plans."""

import re
from dataclasses import dataclass
from decimal import Decimal

from medplain.planner import (
    Segment,
    _is_heading,
    frequency_is_grounded,
    instruction_bearing_segment_ids,
    labelled_section_categories,
    number_segments,
)
from medplain.safety import SAFETY_CUE
from medplain.schema import CarePlan
from medplain.timing import _DATE_CANDIDATE, _date_as_iso, extract_explicit_clock_times

_NUMBER_PATTERN = re.compile(r"\d+(?:[.,:/-]\d+)*")
_LEADING_BULLETS = re.compile(r"^\s*[•\-*·]+\s*")
_SOURCE_FOOD_PHRASE = re.compile(
    r"\b(?:with\s+food|after\s+food|before\s+food|empty\s+stomach|pc|ac)\b",
    re.IGNORECASE,
)
_NUMBER_WORDS = {
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
    "10": "ten",
    "11": "eleven",
    "12": "twelve",
}
_TOKEN = re.compile(r"[A-Za-z0-9]+")
_MEDICAL_STEM_EQUIVALENTS = {
    "hypothyroid": "hypothyroid",
    "hypothyroidism": "hypothyroid",
    "breathless": "breathless",
    "breathlessness": "breathless",
    "swell": "swell",
    "swelling": "swell",
    "vomit": "vomit",
    "vomiting": "vomit",
    "bleed": "bleed",
    "bleeding": "bleed",
}


@dataclass(frozen=True)
class FaithfulnessReport:
    """Unverified rendered values and their user-facing status."""

    unverified_tokens: tuple[str, ...]
    segment_count: int
    used_segment_ids: tuple[str, ...]
    unused_segments: tuple[Segment, ...]
    unused_safety_segments: tuple[Segment, ...]
    instruction_segment_count: int
    used_instruction_segment_ids: tuple[str, ...]
    unused_instruction_segments: tuple[Segment, ...]
    clinical_history_segments: tuple[Segment, ...]
    missing_required_sections: tuple[str, ...] = ()
    translation_review_reasons: tuple[str, ...] = ()

    @property
    def verified(self) -> bool:
        return (
            not self.unverified_tokens
            and not self.unused_safety_segments
            and not self.missing_required_sections
            and not self.translation_review_reasons
        )

    @property
    def needs_review(self) -> bool:
        return bool(self.missing_required_sections or self.translation_review_reasons)

    @property
    def coverage_summary(self) -> str:
        return (
            "Coverage: "
            f"{len(self.used_instruction_segment_ids)}/{self.instruction_segment_count} "
            "instruction-bearing source segments used"
        )

    @property
    def status(self) -> str:
        if self.verified:
            return "VERIFIED"
        if self.translation_review_reasons:
            return "NEEDS REVIEW"
        if self.needs_review:
            missing = ", ".join(self.missing_required_sections)
            return f"NEEDS REVIEW (required content missing: {missing})"
        reasons = []
        if self.unverified_tokens:
            reasons.append(f"unverified tokens: {', '.join(self.unverified_tokens)}")
        reasons.extend(
            f"unused safety sentence: {segment.text}" for segment in self.unused_safety_segments
        )
        return f"FLAGGED ({'; '.join(reasons)})"


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _normalize_segment_text(value: str) -> str:
    lines = [_LEADING_BULLETS.sub("", line) for line in value.splitlines()]
    return " ".join(" ".join(lines).split())


def _word_stem(token: str) -> str:
    normalized = token.casefold()
    return _MEDICAL_STEM_EQUIVALENTS.get(normalized, normalized)


_MEASURE = re.compile(
    r"(?<![\w./-])(?P<n>(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)"
    r"\s*(?P<u>micrograms?|milligrams?|grams?|mcg|μg|µg|mg|g|millilit(?:er|re)s?|ml|"
    r"tablets?|tabs?|capsules?|caps?|puffs?|drops?|units?|iu|u)(?!\w)",
    re.IGNORECASE,
)
_UNIT_ALIASES = {
    "microgram": "mcg", "milligram": "mg", "gram": "g", "μg": "mcg", "µg": "mcg",
    "milliliter": "ml", "millilitre": "ml", "tab": "tablet", "cap": "capsule", "u": "unit",
}


def _canonical_dates(text: str) -> str:
    return _DATE_CANDIDATE.sub(lambda m: _date_as_iso(m.group()) or m.group(), text)


def _canonical_measures(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        unit = match["u"].casefold().removesuffix("s")
        unit = _UNIT_ALIASES.get(unit, unit)
        number = Decimal(match["n"].replace(",", ""))
        if unit in {"mcg", "mg", "g"}:
            number *= {"mcg": 1, "mg": 1000, "g": 1000000}[unit]
            unit = "mcg"
        return f"{number.normalize():f} {unit}"

    return _MEASURE.sub(replace, text)


def _canonical_facts(text: str) -> str:
    text = _canonical_measures(_canonical_dates(_normalize(text)))
    text = re.sub(r"\b(?:by mouth|orally)\b", "oral", text)
    return re.sub(r"\b(?:with a meal|with meals)\b", "with food", text)


def _bounded_phrase(phrase: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


def _matches_source(value: str, source_quote: str) -> bool:
    actual = _canonical_facts(value)
    source = _canonical_facts(source_quote)
    if _bounded_phrase(actual, source):
        return True
    # Do not use token bags for complete dates or quantities: order and units matter.
    if _DATE_CANDIDATE.search(value) or _MEASURE.search(value):
        return False
    value_stems = [_word_stem(token) for token in _TOKEN.findall(value)]
    source_stems = {_word_stem(token) for token in _TOKEN.findall(source_quote)}
    return bool(value_stems) and all(stem in source_stems for stem in value_stems)


def _contains_number(number: str, text: str) -> bool:
    if re.search(rf"(?<!\d){re.escape(number)}(?!\d)", text) is not None:
        return True
    number_word = _NUMBER_WORDS.get(number)
    return bool(number_word and re.search(rf"\b{number_word}\b", text, re.IGNORECASE))


def check_faithfulness(
    plan: CarePlan,
    rendered_text: str,
    source_text: str,
    *,
    check_text_fields: bool = True,
    translation_review_reasons: tuple[str, ...] = (),
) -> FaithfulnessReport:
    """Check rendered facts and report source-segment coverage and unused safety text."""
    unverified: list[str] = []
    normalized_render = _canonical_facts(rendered_text)

    def verify(value: str | None, source_quote: str) -> None:
        if value and not _matches_source(value, source_quote) and value not in unverified:
            unverified.append(value)

    for medication in plan.medications:
        verify(medication.name, medication.source_quote)
        verify(medication.dose, medication.source_quote)
        for value in (medication.name, medication.dose):
            if value is None:
                continue
            if (
                not _bounded_phrase(_canonical_facts(value), normalized_render)
                and value not in unverified
            ):
                unverified.append(value)
        if medication.frequency is not None and not frequency_is_grounded(
            medication.frequency, medication.source_quote
        ):
            if medication.frequency not in unverified:
                unverified.append(medication.frequency)
        if medication.route is not None:
            verify(medication.route, medication.source_quote)
        if medication.with_food is True and not _SOURCE_FOOD_PHRASE.search(
            medication.source_quote
        ):
            verify("with food", medication.source_quote)
        elif medication.with_food is False:
            verify("without food", medication.source_quote)
        if medication.duration_text is not None:
            verify(medication.duration_text, medication.source_quote)
        elif medication.duration_days is not None:
            verify(str(medication.duration_days), medication.source_quote)
        if medication.explicit_times:
            source_clock_times = set(extract_explicit_clock_times(medication.source_quote))
            for clock_time in medication.explicit_times:
                if clock_time not in source_clock_times and clock_time not in unverified:
                    unverified.append(clock_time)

    for warning in plan.warnings:
        if check_text_fields and not warning.diagnostic:
            verify(warning.text, warning.source_quote)

    for allergy in plan.allergies:
        if check_text_fields:
            verify(allergy.text, allergy.source_quote)

    for restriction in plan.restrictions:
        if check_text_fields:
            verify(restriction.text, restriction.source_quote)

    for follow_up in plan.follow_ups:
        if check_text_fields:
            verify(follow_up.instruction, follow_up.source_quote)
        if follow_up.when is not None:
            verify(follow_up.when, follow_up.source_quote)

    for instruction in plan.instructions:
        if check_text_fields:
            verify(instruction.text, instruction.source_quote)

    if check_text_fields:
        for advice in plan.lifestyle_advice:
            verify(advice.text, advice.source_quote)
        for diet in plan.diet:
            verify(diet.text, diet.source_quote)
        for condition in plan.condition_on_discharge:
            verify(condition.text, condition.source_quote)

    segments = number_segments(source_text)
    instruction_ids = instruction_bearing_segment_ids(segments)
    source_section_categories = labelled_section_categories(segments)
    section_content = {
        "instructions": bool(plan.instructions),
        "lifestyle_advice": bool(plan.lifestyle_advice),
        "diet": bool(plan.diet),
        "warnings": bool(plan.warnings),
        "follow_ups": bool(plan.follow_ups),
        "condition_on_discharge": bool(plan.condition_on_discharge),
        "other_advice": bool(plan.other_advice),
        "stop_medicines": bool(plan.stop_medicines),
        "wound_care": bool(plan.wound_care),
        "allergies": bool(plan.allergies),
        "restrictions": bool(plan.restrictions),
    }
    missing_required = []
    if not plan.medications:
        missing_required.append("medications")
    for category, labels in source_section_categories.items():
        if not section_content[category]:
            missing_required.extend(label.replace("_", " ").title() for label in sorted(labels))

    all_quotes = [
        plan.diagnosis_summary.source_quote,
        *(medication.source_quote for medication in plan.medications),
        *(warning.source_quote for warning in plan.warnings),
        *(follow_up.source_quote for follow_up in plan.follow_ups),
        *(advice.source_quote for advice in plan.lifestyle_advice),
        *(diet.source_quote for diet in plan.diet),
        *(instruction.source_quote for instruction in plan.instructions),
        *(condition.source_quote for condition in plan.condition_on_discharge),
        *(item.source_quote for item in plan.stop_medicines),
        *(item.source_quote for item in plan.wound_care),
        *(item.source_quote for item in plan.other_advice),
        *(item.source_quote for item in plan.allergies),
        *(item.source_quote for item in plan.restrictions),
    ]
    safety_quotes = [
        *(medication.source_quote for medication in plan.medications),
        *(warning.source_quote for warning in plan.warnings if not warning.diagnostic),
        *(follow_up.source_quote for follow_up in plan.follow_ups),
        *(instruction.source_quote for instruction in plan.instructions),
        *(advice.source_quote for advice in plan.lifestyle_advice),
        *(diet.source_quote for diet in plan.diet),
        *(condition.source_quote for condition in plan.condition_on_discharge),
        *(item.source_quote for item in plan.stop_medicines),
        *(item.source_quote for item in plan.wound_care),
        *(item.source_quote for item in plan.other_advice),
        *(item.source_quote for item in plan.allergies),
        *(item.source_quote for item in plan.restrictions),
    ]
    used_ids: set[str] = set()
    safety_used_ids: set[str] = set()

    def mark_quote_used(quote: str, target: set[str]) -> None:
        quote_start = source_text.find(quote)
        normalized_quote = _normalize_segment_text(quote)
        normalized_matches = [
            segment
            for segment in segments
            if normalized_quote
            and _normalize_segment_text(segment.text) == normalized_quote
        ]
        if quote_start < 0:
            if normalized_matches:
                target.add(normalized_matches[0].id)
            return
        quote_end = quote_start + len(quote)
        matching_overlaps = [
            segment
            for segment in normalized_matches
            if quote_start < segment.end and segment.start < quote_end
        ]
        if matching_overlaps:
            target.update(segment.id for segment in matching_overlaps)
            return
        for segment in segments:
            if quote_start < segment.end and segment.start < quote_end:
                target.add(segment.id)

    for quote in all_quotes:
        mark_quote_used(quote, used_ids)
    for quote in safety_quotes:
        mark_quote_used(quote, safety_used_ids)

    instruction_quotes = [medication.source_quote for medication in plan.medications]
    for item in [
        *plan.warnings,
        *plan.follow_ups,
        *plan.lifestyle_advice,
        *plan.diet,
        *plan.instructions,
        *plan.condition_on_discharge,
        *plan.stop_medicines,
        *plan.wound_care,
        *plan.other_advice,
        *plan.allergies,
        *plan.restrictions,
    ]:
        if getattr(item, "diagnostic", False):
            continue
        text = getattr(item, "text", None) or getattr(item, "instruction", "")
        if text and _matches_source(text, item.source_quote):
            instruction_quotes.append(item.source_quote)
    for quote in instruction_quotes:
        mark_quote_used(quote, instruction_ids)

    # Compare complete dates in canonical day-first/ISO equivalence; do not
    # try to wash out unrecognised numbers by accepting them individually.
    canonical_quotes = tuple(_canonical_dates(quote) for quote in all_quotes)
    dated_text = _canonical_dates(rendered_text)
    for number_match in _NUMBER_PATTERN.finditer(dated_text):
        number = number_match.group()
        is_quoted = any(_contains_number(number, quote) for quote in canonical_quotes)
        # If the displayed dose uses a different, equivalent unit, keep the
        # number and unit together when checking it against the source.
        measure = _MEASURE.match(dated_text, number_match.start())
        if not is_quoted and measure is not None and measure["n"] == number:
            equivalent = _canonical_measures(measure.group())
            is_quoted = any(
                _bounded_phrase(equivalent, _canonical_measures(quote))
                for quote in canonical_quotes
            )
        if not is_quoted and number not in unverified:
            unverified.append(number)

    unused_segments = tuple(segment for segment in segments if segment.id not in used_ids)
    used_instruction_ids = tuple(
        segment.id
        for segment in segments
        if segment.id in instruction_ids and segment.id in used_ids
    )
    unused_instruction_segments = tuple(
        segment
        for segment in segments
        if segment.id in instruction_ids and segment.id not in used_ids
    )
    clinical_history_segments = tuple(
        segment
        for segment in segments
        if segment.id not in instruction_ids and not _is_heading(segment)
    )
    unused_safety_segments = tuple(
        segment
        for segment in segments
        if SAFETY_CUE.search(segment.text)
        and not (
            segment.text.strip().endswith(":")
            or (
                segment.text.strip().isupper()
                and any(character.isalpha() for character in segment.text)
            )
        )
        and segment.id not in safety_used_ids
    )
    return FaithfulnessReport(
        unverified_tokens=tuple(unverified),
        segment_count=len(segments),
        used_segment_ids=tuple(segment.id for segment in segments if segment.id in used_ids),
        unused_segments=unused_segments,
        unused_safety_segments=unused_safety_segments,
        instruction_segment_count=len(instruction_ids),
        used_instruction_segment_ids=used_instruction_ids,
        unused_instruction_segments=unused_instruction_segments,
        clinical_history_segments=clinical_history_segments,
        missing_required_sections=tuple(missing_required),
        translation_review_reasons=translation_review_reasons,
    )

"""Faithfulness checks for rendered care plans."""

import re
from dataclasses import dataclass

from medplain.planner import Segment, number_segments
from medplain.safety import SAFETY_CUE
from medplain.schema import CarePlan

_NUMBER_PATTERN = re.compile(r"\d+(?:[.,:/-]\d+)*")


@dataclass(frozen=True)
class FaithfulnessReport:
    """Unverified rendered values and their user-facing status."""

    unverified_tokens: tuple[str, ...]
    segment_count: int
    used_segment_ids: tuple[str, ...]
    unused_segments: tuple[Segment, ...]
    unused_safety_segments: tuple[Segment, ...]

    @property
    def verified(self) -> bool:
        return not self.unverified_tokens and not self.unused_safety_segments

    @property
    def coverage_summary(self) -> str:
        return f"Coverage: {len(self.used_segment_ids)}/{self.segment_count} source segments used"

    @property
    def status(self) -> str:
        if self.verified:
            return "VERIFIED"
        reasons = []
        if self.unverified_tokens:
            reasons.append(f"unverified tokens: {', '.join(self.unverified_tokens)}")
        reasons.extend(
            f"unused safety sentence: {segment.text}"
            for segment in self.unused_safety_segments
        )
        return f"FLAGGED ({'; '.join(reasons)})"


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _contains_number(number: str, text: str) -> bool:
    return re.search(rf"(?<!\d){re.escape(number)}(?!\d)", text) is not None


def check_faithfulness(
    plan: CarePlan,
    rendered_text: str,
    source_text: str,
    *,
    check_text_fields: bool = True,
) -> FaithfulnessReport:
    """Check rendered facts and report source-segment coverage and unused safety text."""
    unverified: list[str] = []
    normalized_render = _normalize(rendered_text)

    def verify(value: str, source_quote: str) -> None:
        if value and _normalize(value) not in _normalize(source_quote) and value not in unverified:
            unverified.append(value)

    for medication in plan.medications:
        verify(medication.name, medication.source_quote)
        verify(medication.dose, medication.source_quote)
        for value in (medication.name, medication.dose):
            if _normalize(value) not in normalized_render and value not in unverified:
                unverified.append(value)
        verify(medication.frequency, medication.source_quote)
        if medication.with_food is True:
            verify("with food", medication.source_quote)
        elif medication.with_food is False:
            verify("without food", medication.source_quote)
        if medication.duration_days is not None:
            verify(str(medication.duration_days), medication.source_quote)

    for warning in plan.warnings:
        if check_text_fields:
            verify(warning.text, warning.source_quote)

    for follow_up in plan.follow_ups:
        if check_text_fields:
            verify(follow_up.instruction, follow_up.source_quote)
        if follow_up.when is not None:
            verify(follow_up.when, follow_up.source_quote)

    if check_text_fields:
        for advice in plan.lifestyle_advice:
            verify(advice.text, advice.source_quote)

    all_quotes = [
        plan.diagnosis_summary.source_quote,
        *(medication.source_quote for medication in plan.medications),
        *(warning.source_quote for warning in plan.warnings),
        *(follow_up.source_quote for follow_up in plan.follow_ups),
        *(advice.source_quote for advice in plan.lifestyle_advice),
    ]
    safety_quotes = [
        *(medication.source_quote for medication in plan.medications),
        *(warning.source_quote for warning in plan.warnings),
        *(follow_up.source_quote for follow_up in plan.follow_ups),
    ]
    segments = number_segments(source_text)
    used_ids: set[str] = set()
    safety_used_ids: set[str] = set()

    def mark_quote_used(quote: str, target: set[str]) -> None:
        quote_start = source_text.find(quote)
        if quote_start < 0:
            return
        quote_end = quote_start + len(quote)
        for segment in segments:
            if quote_start <= segment.start and segment.end <= quote_end:
                target.add(segment.id)

    for quote in all_quotes:
        mark_quote_used(quote, used_ids)
    for quote in safety_quotes:
        mark_quote_used(quote, safety_used_ids)

    for number in _NUMBER_PATTERN.findall(rendered_text):
        is_quoted = any(_contains_number(number, quote) for quote in all_quotes)
        if not is_quoted and number not in unverified:
            unverified.append(number)

    unused_segments = tuple(segment for segment in segments if segment.id not in used_ids)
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
    )

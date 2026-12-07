"""LLM-backed extraction of care plans from discharge summaries."""

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from openai import OpenAI
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from medplain.safety import SAFETY_CUE
from medplain.schema import CarePlan

SYSTEM_PROMPT = """You are a clinical information extraction engine. Extract ONLY what is
explicitly stated in the summary segments. Never infer or add medical knowledge. Return strict
JSON matching the provided schema.

For each item, output ONLY source_ids and leave all other fields out. Choose segment IDs that
support that item. Do not copy or paraphrase any summary text; the application fills it from the
selected segments. Each medication must use exactly one segment containing its name and dose.
Set with_food to true or false only when that segment mentions food, meals, or an empty stomach;
otherwise use null.

Worked example:
Numbered summary:
S1: The patient has a mild ankle sprain.
S2: Rest the ankle for two days.
Valid JSON:
{
  "diagnosis_summary": {"source_ids": ["S1"]},
  "medications": [],
  "warnings": [],
  "follow_ups": [],
  "lifestyle_advice": [{"source_ids": ["S2"]}]
}
"""

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_INLINE_LABEL = re.compile(r"^\s*[^:]{1,40}:\s+\S")
_FOOD_MENTION = re.compile(r"\b(?:food|meals?|empty stomach)\b", re.IGNORECASE)
_FOLLOW_UP_WHEN = re.compile(
    r"\b(in\s+\d+\s+(?:weeks?|days?)|next week|tomorrow)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Segment:
    """A numbered sentence or list-line excerpt with its original text offsets."""

    id: str
    text: str
    start: int
    end: int


class NeedsReview(BaseModel):
    """Result returned when model output cannot be validated after one retry."""

    needs_review: bool
    raw_model_output: str


class _SegmentedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ids: list[str] = Field(min_length=1)

    @field_validator("source_ids")
    @classmethod
    def ids_must_exist(cls, source_ids: list[str], info: ValidationInfo) -> list[str]:
        segments = (info.context or {}).get("segments", {})
        unknown = [segment_id for segment_id in source_ids if segment_id not in segments]
        if unknown:
            raise ValueError(f"unknown segment ID(s): {', '.join(unknown)}")
        return source_ids


class _QuotedTextExtraction(_SegmentedItem):
    text: str | None = None


class _MedicationExtraction(_SegmentedItem):
    name: str | None = None
    dose: str | None = None
    frequency: str | None = None
    duration_days: int | None = None
    with_food: bool | None = None

    @field_validator("source_ids")
    @classmethod
    def medication_uses_one_segment(cls, source_ids: list[str]) -> list[str]:
        if len(source_ids) != 1:
            raise ValueError("each medication must use exactly one source segment")
        return source_ids

    @model_validator(mode="after")
    def medication_must_be_grounded(self, info: ValidationInfo) -> "_MedicationExtraction":
        segments: dict[str, Segment] = (info.context or {}).get("segments", {})
        quote = segments[self.source_ids[0]].text
        normalized_quote = _normalize_whitespace(quote).casefold()

        self.name = _missing_text(self.name) or _parse_medication_name(quote)
        self.dose = _missing_text(self.dose) or _parse_medication_dose(quote)
        self.frequency = _missing_text(self.frequency) or _parse_medication_frequency(quote)

        if self.name is None:
            raise ValueError("field 'name': could not parse medication name from cited segment")
        if self.dose is None:
            raise ValueError("field 'dose': could not parse medication dose from cited segment")
        if self.frequency is None:
            raise ValueError("field 'frequency': could not parse frequency from cited segment")
        if _normalize_whitespace(self.name).casefold() not in normalized_quote:
            raise ValueError(
                f"field 'name': resolved quote does not contain medication name {self.name!r}"
            )
        if _normalize_whitespace(self.dose).casefold() not in normalized_quote:
            raise ValueError(f"field 'dose': resolved quote does not contain dose {self.dose!r}")
        if self.with_food is not None and not _FOOD_MENTION.search(normalized_quote):
            raise ValueError(
                "field 'with_food': resolved quote does not mention food, meals, or empty stomach; "
                "use null"
            )
        return self


class _WarningExtraction(_SegmentedItem):
    text: str | None = None


class _FollowUpExtraction(_SegmentedItem):
    instruction: str | None = None
    when: str | None = None


class _CarePlanExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diagnosis_summary: _QuotedTextExtraction
    medications: list[_MedicationExtraction]
    warnings: list[_WarningExtraction]
    follow_ups: list[_FollowUpExtraction]
    lifestyle_advice: list[_QuotedTextExtraction]


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split())


def _missing_text(value: str | None) -> str | None:
    if value is None or value.strip().casefold() in {"", "null", "none", "n/a"}:
        return None
    return value


_MEDICATION_NAME = re.compile(r"^\s*(?:[-*•]|\d+[.)])?\s*([A-Za-z][A-Za-z0-9-]*)")
_MEDICATION_DOSE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|units)\b",
    re.IGNORECASE,
)
_MEDICATION_FREQUENCIES = (
    (re.compile(r"\bthree times daily\b", re.IGNORECASE), "three times daily"),
    (re.compile(r"\btwice daily\b|\btwice a day\b", re.IGNORECASE), "twice daily"),
    (re.compile(r"\bonce daily\b|\bonce a day\b", re.IGNORECASE), "once daily"),
    (re.compile(r"\bat night\b|\bevery night\b", re.IGNORECASE), "at night"),
)


def _parse_medication_name(segment_text: str) -> str | None:
    match = _MEDICATION_NAME.match(segment_text)
    return match.group(1) if match else None


def _parse_medication_dose(segment_text: str) -> str | None:
    match = _MEDICATION_DOSE.search(segment_text)
    return _normalize_whitespace(match.group(0)) if match else None


def _parse_medication_frequency(segment_text: str) -> str | None:
    for pattern, frequency in _MEDICATION_FREQUENCIES:
        if pattern.search(segment_text):
            return frequency
    return None


def _is_heading(segment: Segment) -> bool:
    stripped = segment.text.strip()
    return stripped.endswith(":") or (
        stripped.isupper() and any(character.isalpha() for character in stripped)
    )


def _parse_follow_up_when(segment_text: str) -> str | None:
    match = _FOLLOW_UP_WHEN.search(_normalize_whitespace(segment_text))
    if not match:
        return None
    phrase = match.group(1).casefold()
    if phrase == "tomorrow" or phrase == "next week":
        return phrase
    return re.sub(r"\s+", " ", phrase)


def number_segments(source_text: str) -> list[Segment]:
    """Split headings, list items, and sentences without losing source offsets."""
    segments: list[Segment] = []

    def add_segment(start: int, end: int) -> None:
        raw_text = source_text[start:end]
        left_trim = len(raw_text) - len(raw_text.lstrip())
        text = raw_text.strip()
        if text:
            segment_start = start + left_trim
            segments.append(
                Segment(
                    f"S{len(segments) + 1}",
                    text,
                    segment_start,
                    segment_start + len(text),
                )
            )

    def add_block(start: int, end: int, *, heading: bool) -> None:
        if heading:
            add_segment(start, end)
            return
        sentence_start = start
        for boundary in _SENTENCE_BOUNDARY.finditer(source_text, start, end):
            add_segment(sentence_start, boundary.start())
            sentence_start = boundary.end()
        add_segment(sentence_start, end)

    block_start: int | None = None
    block_end = 0
    block_is_heading = False

    def flush_block() -> None:
        nonlocal block_start
        if block_start is not None:
            add_block(block_start, block_end, heading=block_is_heading)
            block_start = None

    offset = 0
    for line in source_text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        stripped = content.strip()
        is_heading = bool(stripped) and (
            stripped.endswith(":")
            or (stripped.isupper() and any(character.isalpha() for character in stripped))
        )
        is_list_item = bool(_LIST_ITEM.match(content))
        if not stripped:
            flush_block()
        elif is_heading or is_list_item or _INLINE_LABEL.match(content):
            flush_block()
            block_start = offset
            block_end = offset + len(content)
            block_is_heading = is_heading
            if is_heading:
                flush_block()
        else:
            if block_start is None:
                block_start = offset
                block_is_heading = False
            block_end = offset + len(content)
        offset += len(line)
    flush_block()

    return segments


def _format_segments(segments: list[Segment]) -> str:
    return "\n".join(f"{segment.id}: {segment.text}" for segment in segments)


def _quote_for_ids(source_text: str, source_ids: list[str], segments: dict[str, Segment]) -> str:
    selected = [segments[segment_id] for segment_id in source_ids]
    start = min(segment.start for segment in selected)
    end = max(segment.end for segment in selected)
    return source_text[start:end]


def _resolve_extraction(
    extraction: _CarePlanExtraction,
    source_text: str,
    segments: dict[str, Segment],
) -> CarePlan:
    data: dict[str, Any] = extraction.model_dump()

    def resolve(value: Any) -> Any:
        if isinstance(value, dict):
            result = {
                key: resolve(item)
                for key, item in value.items()
                if key != "source_ids"
            }
            if "source_ids" in value:
                segment_texts = [segments[segment_id].text for segment_id in value["source_ids"]]
                result["source_quote"] = _quote_for_ids(
                    source_text, value["source_ids"], segments
                )
                for key, item in result.items():
                    if isinstance(item, str):
                        result[key] = _missing_text(item)
                if "text" in result and result["text"] is None:
                    result["text"] = " ".join(segment_texts)
                if "instruction" in result and result["instruction"] is None:
                    result["instruction"] = " ".join(segment_texts)
                if "when" in result:
                    result["when"] = _missing_text(result["when"])
            return result
        if isinstance(value, list):
            return [resolve(item) for item in value]
        if isinstance(value, str):
            return _missing_text(value)
        return value

    return CarePlan.model_validate(resolve(data), context={"source_text": source_text})


def _used_segment_ids(extraction: _CarePlanExtraction) -> set[str]:
    items = [
        extraction.diagnosis_summary,
        *extraction.medications,
        *extraction.warnings,
        *extraction.follow_ups,
        *extraction.lifestyle_advice,
    ]
    return {segment_id for item in items for segment_id in item.source_ids}


def _add_deterministic_items(
    extraction: _CarePlanExtraction,
    segments: list[Segment],
) -> _CarePlanExtraction:
    """Include unselected safety, care-instruction, and follow-up segments."""
    segments_by_id = {segment.id: segment for segment in segments}
    context = {"segments": segments_by_id}
    used_ids = _used_segment_ids(extraction)
    actionable_ids = {
        segment_id
        for item in [*extraction.medications, *extraction.warnings, *extraction.follow_ups]
        for segment_id in item.source_ids
    }
    warnings = list(extraction.warnings)
    follow_ups = [
        item.model_copy(
            update={
                "when": _parse_follow_up_when(
                    " ".join(segments_by_id[segment_id].text for segment_id in item.source_ids)
                )
            }
        )
        if _missing_text(item.when) is None
        else item
        for item in extraction.follow_ups
    ]
    lifestyle_advice = list(extraction.lifestyle_advice)
    latest_heading = ""

    for segment in segments:
        if _is_heading(segment):
            latest_heading = segment.text.casefold()
            continue
        if SAFETY_CUE.search(segment.text) and segment.id not in actionable_ids:
            warnings.append(
                _WarningExtraction.model_validate(
                    {"source_ids": [segment.id], "text": segment.text},
                    context=context,
                )
            )
            used_ids.add(segment.id)
            actionable_ids.add(segment.id)
            continue
        if segment.id in used_ids:
            continue
        if "care instructions" in latest_heading or "lifestyle" in latest_heading:
            lifestyle_advice.append(
                _QuotedTextExtraction.model_validate(
                    {"source_ids": [segment.id], "text": segment.text},
                    context=context,
                )
            )
            used_ids.add(segment.id)
        elif "follow" in latest_heading:
            follow_ups.append(
                _FollowUpExtraction.model_validate(
                    {
                        "source_ids": [segment.id],
                        "instruction": segment.text,
                        "when": _parse_follow_up_when(segment.text),
                    },
                    context=context,
                )
            )
            used_ids.add(segment.id)

    return extraction.model_copy(
        update={
            "warnings": warnings,
            "follow_ups": follow_ups,
            "lifestyle_advice": lifestyle_advice,
        }
    )


def _retry_guidance(error: ValidationError) -> str:
    details = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "response"
        details.append(f"- {location}: {item['msg']}")
    return "\n".join(details)


def extract_care_plan(source_text: str, *, client: OpenAI | None = None) -> CarePlan | NeedsReview:
    """Extract and validate a care plan, retrying once after schema or grounding errors."""
    if client is None:
        client = OpenAI(
            base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"),
            api_key=os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "ollama",
        )

    segments = number_segments(source_text)
    segments_by_id = {segment.id: segment for segment in segments}
    model = os.getenv("LLM_MODEL", "llama3.1:8b")
    response_format = {
        "type": "json_schema",
        "json_schema": {
            "name": "care_plan_extraction",
            "strict": False,
            "schema": _CarePlanExtraction.model_json_schema(),
        },
    }
    user_prompt = (
        "Extract a care plan from these numbered discharge-summary segments. Use only the "
        "segment IDs as evidence; do not copy source text.\n\n"
        f"JSON schema:\n{json.dumps(_CarePlanExtraction.model_json_schema(), indent=2)}\n\n"
        f"Numbered summary:\n{_format_segments(segments)}"
    )
    raw_model_output = ""

    for attempt in range(2):
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format=response_format,
            temperature=0,
        )
        content = response.choices[0].message.content
        raw_model_output = content if content is not None else ""

        try:
            extraction = _CarePlanExtraction.model_validate_json(
                raw_model_output,
                context={"segments": segments_by_id},
            )
            extraction = _add_deterministic_items(extraction, segments)
            return _resolve_extraction(extraction, source_text, segments_by_id)
        except ValidationError as error:
            if attempt == 0:
                user_prompt += (
                    "\n\nYour previous response failed validation. Correct only the listed "
                    "problems using segment IDs; do not copy source text or guess.\n"
                    f"Exact fields and problems:\n{_retry_guidance(error)}\n"
                    f"Previous model output:\n{raw_model_output}"
                )

    return NeedsReview(needs_review=True, raw_model_output=raw_model_output)

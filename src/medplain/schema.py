"""Pydantic schemas for care plans extracted from discharge summaries."""

import re

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

_LEADING_LIST_MARKER = re.compile(r"^\s*[-*]\s+")


def _strip_leading_list_markers(value: str) -> str:
    while _LEADING_LIST_MARKER.match(value):
        value = _LEADING_LIST_MARKER.sub("", value, count=1)
    return value


class SourceQuotedModel(BaseModel):
    """Base model that verifies its quote against the original source text."""

    model_config = ConfigDict(extra="forbid")

    source_quote: str = Field(min_length=1, max_length=300)

    @model_validator(mode="before")
    @classmethod
    def strip_list_markers(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        cleaned = dict(value)
        for field_name, field_value in cleaned.items():
            if field_name == "source_quote":
                continue
            if isinstance(field_value, str):
                cleaned[field_name] = _strip_leading_list_markers(field_value)
            elif isinstance(field_value, list):
                cleaned[field_name] = [
                    _strip_leading_list_markers(item) if isinstance(item, str) else item
                    for item in field_value
                ]
        return cleaned

    @model_validator(mode="after")
    def quote_is_in_source(self, info: ValidationInfo) -> "SourceQuotedModel":
        source_text = (info.context or {}).get("source_text")
        if not isinstance(source_text, str):
            raise ValueError("validation context must include the raw source text as 'source_text'")
        if self.source_quote not in source_text:
            raise ValueError("source_quote must be a verbatim substring of source_text")
        return self


class QuotedText(SourceQuotedModel):
    """Text extracted from a source, with its supporting verbatim quote."""

    text: str = Field(min_length=1)


class Medication(SourceQuotedModel):
    """A medication instruction from a discharge summary."""

    name: str = Field(min_length=1)
    dose: str | None = None
    frequency: str | None = None
    duration_days: int | None = None
    duration_text: str | None = None
    route: str | None = None
    with_food: bool | None = None
    plain_language_purpose: str | None = None
    explicit_times: list[str] = Field(default_factory=list)


class WarningItem(SourceQuotedModel):
    """A warning or symptom requiring attention."""

    text: str = Field(min_length=1)
    diagnostic: bool = False


class FollowUp(SourceQuotedModel):
    """A follow-up instruction."""

    instruction: str = Field(min_length=1)
    when: str | None = Field(default=None, min_length=1)
    bring: list[str] = Field(default_factory=list)


class CarePlan(BaseModel):
    """Structured care plan extracted from a hospital discharge summary."""

    model_config = ConfigDict(extra="forbid")

    diagnosis_summary: QuotedText
    medications: list[Medication]
    warnings: list[WarningItem]
    follow_ups: list[FollowUp]
    lifestyle_advice: list[QuotedText]
    instructions: list[QuotedText] = Field(default_factory=list)
    condition_on_discharge: list[QuotedText] = Field(default_factory=list)
    diet: list[QuotedText] = Field(default_factory=list)
    stop_medicines: list[QuotedText] = Field(default_factory=list)
    wound_care: list[QuotedText] = Field(default_factory=list)
    other_advice: list[QuotedText] = Field(default_factory=list)
    allergies: list[QuotedText] = Field(default_factory=list)
    restrictions: list[QuotedText] = Field(default_factory=list)
    continue_previous_medications: bool = False

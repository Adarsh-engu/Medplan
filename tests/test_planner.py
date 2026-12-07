import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from medplain.planner import NeedsReview, extract_care_plan, number_segments
from medplain.schema import CarePlan


def discharge_summary() -> str:
    return (Path(__file__).parents[1] / "samples" / "discharge_001.txt").read_text(
        encoding="utf-8"
    )


def source_ids_for(summary: str, phrase: str) -> list[str]:
    normalized_phrase = " ".join(phrase.split()).casefold()
    for segment in number_segments(summary):
        if normalized_phrase in " ".join(segment.text.split()).casefold():
            return [segment.id]
    raise AssertionError(f"Could not find phrase in summary segments: {phrase}")


def valid_plan(summary: str) -> dict[str, Any]:
    return {
        "diagnosis_summary": {
            "text": "Type 2 diabetes mellitus, newly diagnosed, with hyperglycemia.",
            "source_ids": source_ids_for(
                summary, "Type 2 diabetes mellitus, newly diagnosed, with hyperglycemia."
            ),
        },
        "medications": [
            {
                "name": "Metformin",
                "dose": "500 mg",
                "frequency": "twice daily",
                "duration_days": None,
                "with_food": True,
                "source_ids": source_ids_for(summary, "Metformin 500 mg by mouth twice daily"),
            },
            {
                "name": "Amlodipine",
                "dose": "5 mg",
                "frequency": "once daily",
                "duration_days": None,
                "with_food": None,
                "source_ids": source_ids_for(
                    summary, "Amlodipine 5 mg by mouth once daily for blood pressure"
                ),
            },
        ],
        "warnings": [
            {
                "text": (
                    "Call your clinician for persistent vomiting or unusually "
                    "high home blood sugar."
                ),
                "source_ids": source_ids_for(
                    summary,
                    "Call your clinician for persistent vomiting or unusually "
                    "high home blood sugar.",
                ),
            }
        ],
        "follow_ups": [
            {
                "instruction": "See your primary care clinician to review blood sugar readings.",
                "when": "in 2 weeks",
                "source_ids": source_ids_for(
                    summary, "See your primary care clinician in 2 weeks"
                ),
            }
        ],
        "lifestyle_advice": [
            {
                "text": (
                    "Choose balanced meals, limit sugary drinks, and take a short walk most days."
                ),
                "source_ids": source_ids_for(
                    summary, "Choose balanced meals, limit sugary drinks, and take a short walk"
                ),
            }
        ],
    }


def mock_client(*outputs: str) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=output))])
        for output in outputs
    ]
    return client


def test_extracts_valid_care_plan_from_sample_using_segment_ids() -> None:
    summary = discharge_summary()
    client = mock_client(json.dumps(valid_plan(summary)))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert len(result.medications) == 2
    assert result.medications[0].source_quote in summary
    assert "Metformin 500 mg" in result.medications[0].source_quote
    request = client.chat.completions.create.call_args.kwargs
    assert request["response_format"]["type"] == "json_schema"
    assert "source_ids" in json.dumps(request["response_format"]["json_schema"]["schema"])
    assert request["temperature"] == 0
    assert "S1:" in request["messages"][1]["content"]
    assert "do not copy or paraphrase" in request["messages"][0]["content"].lower()


def test_retries_wrong_segment_id_then_returns_plan() -> None:
    summary = discharge_summary()
    invalid_plan = valid_plan(summary)
    invalid_plan["diagnosis_summary"]["source_ids"] = ["S9999"]
    client = mock_client(json.dumps(invalid_plan), json.dumps(valid_plan(summary)))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert client.chat.completions.create.call_count == 2
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "diagnosis_summary.source_ids" in retry_prompt
    assert "unknown segment ID(s): S9999" in retry_prompt


def test_empty_text_is_filled_from_resolved_segment() -> None:
    summary = discharge_summary()
    invalid_plan = valid_plan(summary)
    invalid_plan["diagnosis_summary"]["text"] = ""
    client = mock_client(json.dumps(invalid_plan), json.dumps(valid_plan(summary)))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert result.diagnosis_summary.text == result.diagnosis_summary.source_quote
    assert client.chat.completions.create.call_count == 1


def test_null_medication_fields_are_parsed_from_sample_segments() -> None:
    summary = discharge_summary()
    model_output = {
        "diagnosis_summary": {"text": "null", "source_ids": ["S8"]},
        "medications": [
            {
                "name": "null",
                "dose": "null",
                "frequency": "null",
                "source_ids": ["S11"],
            },
            {
                "name": "null",
                "dose": "null",
                "frequency": "null",
                "source_ids": ["S13"],
            },
        ],
        "warnings": [],
        "follow_ups": [],
        "lifestyle_advice": [],
    }
    client = mock_client(json.dumps(model_output))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert [
        (medication.name, medication.dose, medication.frequency)
        for medication in result.medications
    ] == [
        ("Metformin", "500 mg", "twice daily"),
        ("Amlodipine", "5 mg", "once daily"),
    ]


def test_post_pass_fills_safety_lifestyle_and_follow_up_items() -> None:
    summary = discharge_summary()
    model_output = valid_plan(summary)
    model_output["warnings"] = []
    model_output["follow_ups"] = []
    model_output["lifestyle_advice"] = []
    client = mock_client(json.dumps(model_output))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert [warning.text for warning in result.warnings] == [
        "Call your clinician for persistent vomiting or unusually high home blood sugar.",
        "Seek urgent care for chest pain or difficulty breathing.",
    ]
    assert len(result.lifestyle_advice) == 2
    assert len(result.follow_ups) == 1
    assert result.follow_ups[0].when == "in 2 weeks"
    assert result.follow_ups[0].instruction == result.follow_ups[0].source_quote


def test_unknown_segment_id_returns_needs_review() -> None:
    summary = discharge_summary()
    invalid_plan = valid_plan(summary)
    invalid_plan["diagnosis_summary"]["source_ids"] = ["S9999"]
    raw_output = json.dumps(invalid_plan)
    client = mock_client(raw_output, raw_output)

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, NeedsReview)
    assert result.needs_review is True
    assert result.raw_model_output == raw_output
    assert client.chat.completions.create.call_count == 2


def test_medication_quote_missing_drug_name_fails_validation() -> None:
    summary = discharge_summary()
    invalid_plan = valid_plan(summary)
    invalid_plan["medications"][0].update(
        {
            "name": "Metformin",
            "dose": "5 mg",
            "source_ids": invalid_plan["medications"][1]["source_ids"],
        }
    )
    raw_output = json.dumps(invalid_plan)
    client = mock_client(raw_output, raw_output)

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, NeedsReview)
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "field 'name'" in retry_prompt
    assert "does not contain medication name 'Metformin'" in retry_prompt


def test_with_food_without_food_evidence_fails_validation() -> None:
    summary = discharge_summary()
    invalid_plan = valid_plan(summary)
    invalid_plan["medications"][1]["with_food"] = True
    raw_output = json.dumps(invalid_plan)
    client = mock_client(raw_output, raw_output)

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, NeedsReview)
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "field 'with_food'" in retry_prompt
    assert "does not mention food, meals, or empty stomach" in retry_prompt


def test_summary_segments_preserve_exact_original_substrings() -> None:
    summary = "First sentence.  Second sentence.\n- A list line.\n"

    segments = number_segments(summary)

    assert [segment.id for segment in segments] == ["S1", "S2", "S3"]
    assert [summary[segment.start : segment.end] for segment in segments] == [
        "First sentence.",
        "Second sentence.",
        "- A list line.",
    ]


def test_segments_keep_bullets_headings_and_wrapped_sentences_separate() -> None:
    summary = (
        "- First item wraps\n"
        "  across this line. Second sentence.\n"
        "- Second item.\n"
        "Section heading:\n"
        "A final sentence."
    )

    segments = number_segments(summary)

    assert [segment.text for segment in segments] == [
        "- First item wraps\n  across this line.",
        "Second sentence.",
        "- Second item.",
        "Section heading:",
        "A final sentence.",
    ]


def test_sample_medications_each_use_their_own_segment() -> None:
    summary = discharge_summary()
    extraction = valid_plan(summary)
    segments = {segment.id: segment for segment in number_segments(summary)}
    medication_sources = [
        (medication["name"], medication["source_ids"])
        for medication in extraction["medications"]
    ]

    assert [len(source_ids) for _, source_ids in medication_sources] == [1, 1]
    metformin_id = medication_sources[0][1][0]
    amlodipine_id = medication_sources[1][1][0]
    assert metformin_id != amlodipine_id
    assert "Metformin" in segments[metformin_id].text
    assert "Amlodipine" not in segments[metformin_id].text
    assert "Amlodipine" in segments[amlodipine_id].text
    assert "Metformin" not in segments[amlodipine_id].text

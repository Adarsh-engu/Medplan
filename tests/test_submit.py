import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
from openai import APIStatusError

from medplain import model, submit
from medplain.schema import CarePlan


def plan_for(summary: str) -> CarePlan:
    return CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes.",
                "source_quote": "Type 2 diabetes.",
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "duration_days": 7,
                    "duration_text": "one week",
                    "with_food": True,
                    "source_quote": "Tab Metformin 500 mg twice daily with food for one week.",
                }
            ],
            "warnings": [
                {
                    "text": "Seek urgent care for chest pain.",
                    "source_quote": "Seek urgent care for chest pain.",
                }
            ],
            "follow_ups": [
                {
                    "instruction": "Review with Dr. Y on 01/02/2026.",
                    "when": "01/02/2026",
                    "bring": ["glucose log"],
                    "source_quote": "Review with Dr. Y on 01/02/2026.",
                }
            ],
            "lifestyle_advice": [],
            "instructions": [{"text": "Walk daily.", "source_quote": "Walk daily."}],
            "condition_on_discharge": [],
            "diet": [{"text": "Regular.", "source_quote": "Regular."}],
            "stop_medicines": [{"text": "Aspirin 81 mg", "source_quote": "Aspirin 81 mg"}],
            "wound_care": [{"text": "Keep dressing dry.", "source_quote": "Keep dressing dry."}],
            "other_advice": [
                {"text": "Keep a daily record.", "source_quote": "Keep a daily record."}
            ],
            "continue_previous_medications": True,
        },
        context={"source_text": summary},
    )


def test_prediction_mapping_includes_organiser_fields_and_readability() -> None:
    source = (
        "Type 2 diabetes.\n"
        "DISCHARGE MEDICATIONS:\n"
        "Tab Metformin 500 mg twice daily with food for one week.\n"
        "ACTIVITY AND LIMITATIONS:\n"
        "Walk daily.\n"
        "DIET:\n"
        "Regular.\n"
        "FOLLOWUP:\n"
        "Review with Dr. Y on 01/02/2026.\n"
        "Seek urgent care for chest pain.\n"
        "Aspirin 81 mg\n"
        "Keep dressing dry.\n"
        "Keep a daily record."
    )

    prediction = submit._prediction_object(
        "H2S-001",
        source,
        plan_for(source),
        "Take 500 mg by mouth twice daily with food for one week.",
        "రోజుకు రెండుసార్లు.",
    )

    care_plan = prediction["care_plan"]
    assert care_plan["medicines"][0] == {
        "name": "Metformin",
        "dose": "500 mg",
        "frequency": "twice daily",
        "timing": "with food",
        "duration": "one week",
        "how_to_take_plain": "Take 500 mg twice daily with food for one week.",
    }
    assert care_plan["warning_signs"] == ["Seek urgent care for chest pain."]
    assert care_plan["stop_medicines"] == ["Aspirin 81 mg"]
    assert care_plan["diet"] == ["Regular."]
    assert care_plan["activity"] == ["Walk daily."]
    assert care_plan["wound_care"] == ["Keep dressing dry."]
    assert care_plan["other_advice"] == ["Keep a daily record."]
    assert care_plan["continue_previous_medications"] is True
    assert care_plan["follow_ups"] == [
        {
            "date": "2026-02-01",
            "with_whom": "Dr. Y",
            "purpose": "Review with Dr. Y on 01/02/2026.",
            "bring": ["glucose log"],
        }
    ]
    assert prediction["translation"] == {
        "language_code": "te",
        "text": "రోజుకు రెండుసార్లు.",
    }
    assert prediction["readability"]["metric"] == "flesch_kincaid_grade"
    assert isinstance(prediction["readability"]["score"], float)


def test_default_test_output_path() -> None:
    assert submit.default_output_path("test") == Path("submission") / "H2_predictions.jsonl"


def test_flesch_kincaid_grade_formula_and_empty_text() -> None:
    assert submit._flesch_kincaid_grade("") == 0.0
    assert submit._flesch_kincaid_grade("The cat sat.") == -2.62


def test_checker_enforces_required_keys_lengths_and_expected_ids(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(submit, "load_summary_ids", lambda split: ["H2S-001", "H2S-002"])
    prediction = submit._minimal_prediction("H2S-001")
    prediction["care_plan"]["medicines"] = [
        {
            "name": "M" * 301,
            "dose": "",
            "frequency": "",
            "timing": "",
            "duration": "",
            "how_to_take_plain": "H" * 1001,
        }
    ]
    prediction["care_plan"].pop("diet")
    path = tmp_path / "predictions.jsonl"
    path.write_text(json.dumps(prediction) + "\n", encoding="utf-8")

    errors = submit.check_submission_file(path, "dev")

    assert any("name exceeds 300 characters" in error for error in errors)
    assert any("missing required key 'diet'" in error for error in errors)
    assert any("missing summary_id 'H2S-002'" in error for error in errors)
    assert not any("how_to_take_plain exceeds" in error for error in errors)


def test_checker_reports_malformed_and_duplicated_ids(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(submit, "load_summary_ids", lambda split: ["H2S-001"])
    prediction = submit._minimal_prediction("H2S-001")
    path = tmp_path / "predictions.jsonl"
    path.write_text(
        "{malformed}\n" + json.dumps(prediction) + "\n" + json.dumps(prediction) + "\n",
        encoding="utf-8",
    )

    errors = submit.check_submission_file(path)

    assert any("line 1 is malformed JSON" in error for error in errors)
    assert any("appears 2 times" in error for error in errors)


def test_checker_uses_the_requested_large_text_limits() -> None:
    prediction = submit._minimal_prediction("H2S-001")
    long_text = "x" * 1000
    prediction["plain_text_en"] = long_text
    prediction["translation"]["text"] = long_text
    prediction["care_plan"]["warning_signs"] = [long_text]
    prediction["care_plan"]["diet"] = [long_text]
    prediction["care_plan"]["activity"] = [long_text]
    prediction["care_plan"]["other_advice"] = ["x" * 301]
    errors = submit._prediction_errors(prediction)

    assert any("care_plan.other_advice.0 exceeds 300 characters" in error for error in errors)
    assert not any(
        field in error
        for error in errors
        for field in (
            "plain_text_en",
            "translation.text",
            "care_plan.warning_signs",
            "care_plan.diet",
            "care_plan.activity",
        )
    )

    prediction["care_plan"]["activity"] = ["x" * 100_001]
    assert any(
        "care_plan.activity.0 exceeds 100000 characters" in error
        for error in submit._prediction_errors(prediction)
    )


def test_export_writes_a_minimal_object_for_one_failed_summary(
    tmp_path: Path,
    monkeypatch,
) -> None:
    ids = ["H2S-001", "H2S-002"]
    monkeypatch.setattr(submit, "load_summary_ids", lambda split: ids)
    monkeypatch.setattr(submit, "create_model_client", lambda: SimpleNamespace())

    def build(summary_id: str, client: object) -> dict:
        if summary_id == "H2S-001":
            raise RuntimeError("synthetic extraction failure")
        return submit._minimal_prediction(summary_id)

    monkeypatch.setattr(submit, "_build_prediction", build)
    destination = tmp_path / "predictions.jsonl"

    assert submit.export_submission("dev", destination) == 0

    lines = destination.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    predictions = [json.loads(line) for line in lines]
    assert [item["summary_id"] for item in predictions] == ids
    assert predictions[0]["care_plan"]["medicines"] == []


def test_resume_preserves_existing_lines_and_obeys_limit_and_sleep(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    ids = ["H2S-001", "H2S-002", "H2S-003"]
    monkeypatch.setattr(submit, "load_summary_ids", lambda split: ids)
    monkeypatch.setattr(submit, "create_model_client", lambda: SimpleNamespace())
    processed: list[str] = []
    delays: list[float] = []

    def build(summary_id: str, client: object) -> dict:
        processed.append(summary_id)
        return submit._minimal_prediction(summary_id)

    monkeypatch.setattr(submit, "_build_prediction", build)
    monkeypatch.setattr(submit.time, "sleep", delays.append)
    destination = tmp_path / "predictions.jsonl"
    first_line = json.dumps(
        submit._minimal_prediction("H2S-001"),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    destination.write_text(first_line + "\n", encoding="utf-8")

    assert (
        submit.export_submission(
            "dev",
            destination,
            resume=True,
            limit=1,
            sleep_seconds=0.25,
        )
        == 0
    )

    lines = destination.read_text(encoding="utf-8").splitlines()
    assert lines[0] == first_line
    assert [json.loads(line)["summary_id"] for line in lines] == [
        "H2S-001",
        "H2S-002",
    ]
    assert processed == ["H2S-002"]
    assert delays == []

    assert (
        submit.export_submission(
            "dev",
            destination,
            resume=True,
        )
        == 0
    )

    lines = destination.read_text(encoding="utf-8").splitlines()
    written_ids = [json.loads(line)["summary_id"] for line in lines]
    assert lines[0] == first_line
    assert written_ids == ids
    assert len(written_ids) == len(set(written_ids))
    assert processed == ["H2S-002", "H2S-003"]
    output = capsys.readouterr().out
    assert "processed=1 failed=0 resumed=1" in output
    assert "processed=1 failed=0 resumed=2" in output


def test_resume_sleeps_between_processed_summaries(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(submit, "load_summary_ids", lambda split: ["H2S-001", "H2S-002"])
    monkeypatch.setattr(submit, "create_model_client", lambda: SimpleNamespace())
    monkeypatch.setattr(
        submit,
        "_build_prediction",
        lambda summary_id, client: submit._minimal_prediction(summary_id),
    )
    delays: list[float] = []
    monkeypatch.setattr(submit.time, "sleep", delays.append)

    assert (
        submit.export_submission(
            "dev",
            tmp_path / "predictions.jsonl",
            limit=2,
            sleep_seconds=0.5,
        )
        == 0
    )

    assert delays == [0.5]


def test_rate_limit_exhaustion_writes_minimal_fallback_object(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(submit, "load_summary_ids", lambda split: ["H2S-001"])
    monkeypatch.setattr(model.time, "sleep", lambda _seconds: None)
    provider = model.Provider(
        "gemini",
        ("key",),
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-test",
        "gemini-translate",
    )
    router = model.CompletionRouter((provider,))
    status_request = httpx.Request("POST", "https://provider.test/v1/chat/completions")
    rate_limit = APIStatusError(
        "rate limited",
        response=httpx.Response(429, request=status_request),
        body=None,
    )
    mocked_client = MagicMock()
    mocked_client.chat.completions.create.side_effect = rate_limit
    monkeypatch.setattr(model, "OpenAI", lambda **kwargs: mocked_client)
    monkeypatch.setattr(submit, "create_model_client", lambda: router)

    def build(summary_id: str, client: object) -> dict:
        client.chat.completions.create(messages=[])
        raise AssertionError("exhausted rate limits should not return")

    monkeypatch.setattr(submit, "_build_prediction", build)
    destination = tmp_path / "predictions.jsonl"

    assert submit.export_submission("dev", destination) == 0

    prediction = json.loads(destination.read_text(encoding="utf-8"))
    assert prediction == submit._minimal_prediction("H2S-001")
    assert mocked_client.chat.completions.create.call_count == 6

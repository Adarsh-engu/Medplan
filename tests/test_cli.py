import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from medplain import cli, model, review
from medplain.check import FaithfulnessReport
from medplain.model import ModelAttempt
from medplain.planner import NeedsReview
from medplain.schema import CarePlan
from medplain.translate_te import TranslationResults


def test_run_debug_prints_raw_ollama_output(tmp_path: Path, monkeypatch, capsys) -> None:
    summary = tmp_path / "summary.txt"
    summary.write_text("Synthetic summary", encoding="utf-8")
    raw_output = "  {not json}\n"

    def fake_extract(source_text: str, *, client, raw_output_callback=None):
        assert source_text == "Synthetic summary"
        assert client is not None
        assert raw_output_callback is not None
        raw_output_callback(raw_output)
        return NeedsReview(
            needs_review=True,
            raw_model_output=raw_output,
            reason="invalid JSON",
        )

    monkeypatch.setattr(cli, "extract_care_plan", fake_extract)
    monkeypatch.setattr(
        cli,
        "create_model_client",
        lambda: SimpleNamespace(last_attempt=None),
    )

    assert cli.main(["run", str(summary), "--debug"]) == 1
    output = capsys.readouterr().out
    assert f"RAW OLLAMA STRING\n{raw_output}" in output


def test_run_without_debug_does_not_print_raw_ollama_header(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.txt"
    summary.write_text("Synthetic summary", encoding="utf-8")

    def fake_extract(source_text: str, *, client, raw_output_callback=None):
        assert client is not None
        assert raw_output_callback is None
        return NeedsReview(
            needs_review=True,
            raw_model_output="existing needs-review output",
            reason="invalid JSON",
        )

    monkeypatch.setattr(cli, "extract_care_plan", fake_extract)
    monkeypatch.setattr(
        cli,
        "create_model_client",
        lambda: SimpleNamespace(last_attempt=None),
    )

    assert cli.main(["run", str(summary)]) == 1
    output = capsys.readouterr().out
    assert "RAW OLLAMA STRING" not in output
    assert "existing needs-review output" in output


def test_run_prints_selected_model_and_includes_it_in_plan_json(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.txt"
    source_text = "Type 2 diabetes.\nTab Metformin 500 mg twice daily."
    summary.write_text(source_text, encoding="utf-8")
    plan = CarePlan.model_validate(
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
                    "source_quote": "Tab Metformin 500 mg twice daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    client = SimpleNamespace(last_attempt=ModelAttempt("gemini", "gemini-3.5-flash", 2))
    translations = TranslationResults()
    translations.model_calls = 4
    translations.cache_hits = 7

    def fake_extract(source: str, *, client, raw_output_callback=None):
        assert source == source_text
        assert raw_output_callback is None
        return plan

    monkeypatch.setattr(cli, "extract_care_plan", fake_extract)
    monkeypatch.setattr(cli, "create_model_client", lambda: client)
    monkeypatch.setattr(
        cli,
        "translate_plan_items",
        lambda received_plan, *, client: translations,
    )

    fridge_path = tmp_path / "out" / "fridge.pdf"
    monkeypatch.setattr(
        cli,
        "build_fridge_sheet_pdf",
        lambda received_plan, received_source, summary_id: (
            b"%PDF-1.4"
            if received_plan is plan and received_source == source_text and summary_id == "summary"
            else b""
        ),
    )

    assert cli.main(["run", str(summary), "--lang", "te", "--fridge", str(fridge_path)]) == 0
    output = capsys.readouterr().out
    assert fridge_path.read_bytes() == b"%PDF-1.4"
    assert f"Fridge sheet: {fridge_path}" in output
    assert "model: gemini 3.5-flash key 2" in output
    json_text = (
        output.split("JSON plan\n", maxsplit=1)[1]
        .split("\nFridge sheet:", maxsplit=1)[0]
        .split("\n\nEnglish render", maxsplit=1)[0]
    )
    assert json.loads(json_text)["model"] == "gemini 3.5-flash key 2"
    assert "Translation model calls: 4; cache hits: 7" in output
    assert "Gemini generation cache: 0 hits; 0 misses" in output


def test_cli_loads_project_env_for_router_without_overriding_process_env(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.txt"
    summary.write_text("Synthetic summary", encoding="utf-8")
    (tmp_path / ".env").write_text(
        "LLM_PROVIDER_ORDER=gemini\n"
        "GEMINI_API_KEYS=dotenv-gemini-key\n"
        "GEMINI_BASE_URL=https://dotenv.example/v1\n"
        "GEMINI_MODEL=dotenv-model\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "PROJECT_ROOT", tmp_path)
    for name in (
        "GEMINI_API_KEYS",
        "GEMINI_BASE_URL",
        "GEMINI_MODEL",
        "GROQ_API_KEY",
        "GROQ_BASE_URL",
        "GROQ_MODEL",
        "LLM_PROVIDER_ORDER",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "process-model")

    provider_client = MagicMock()
    provider_client.chat.completions.create.return_value = object()
    created: list[dict[str, object]] = []

    def fake_openai(**kwargs):
        created.append(kwargs)
        return provider_client

    monkeypatch.setattr(model, "OpenAI", fake_openai)

    def fake_extract(source_text: str, *, client, raw_output_callback=None):
        assert source_text == "Synthetic summary"
        client.chat.completions.create(model="caller-model", messages=[])
        return NeedsReview(
            needs_review=True,
            raw_model_output="raw output",
            reason="invalid summary",
        )

    monkeypatch.setattr(cli, "extract_care_plan", fake_extract)

    assert cli.main(["run", str(summary)]) == 1
    assert len(created) == 1
    assert created[0]["base_url"] == "https://dotenv.example/v1"
    assert created[0]["api_key"] == "dotenv-gemini-key"
    assert created[0]["max_retries"] == 0
    assert created[0]["timeout"].connect == 20
    assert created[0]["timeout"].read == 60
    assert provider_client.chat.completions.create.call_args.kwargs["model"] == ("process-model")
    assert provider_client.chat.completions.create.call_args.kwargs["timeout"].read == 60
    assert "model: gemini process-model key 1" in capsys.readouterr().out


def test_submit_check_command_validates_the_requested_file(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    predictions = tmp_path / "predictions.jsonl"
    monkeypatch.setattr(cli, "check_submission_file", lambda path, split: [])

    assert cli.main(["submit", "--check", "--file", str(predictions)]) == 0

    assert "Valid test submission" in capsys.readouterr().out


def test_submit_passes_resume_chunk_options_to_exporter(
    tmp_path: Path,
    monkeypatch,
) -> None:
    received: dict[str, object] = {}

    def fake_export(split: str, output_path: Path, **options: object) -> int:
        received["split"] = split
        received["output_path"] = output_path
        received.update(options)
        return 0

    monkeypatch.setattr(cli, "export_submission", fake_export)

    assert (
        cli.main(
            [
                "submit",
                "--split",
                "dev",
                "--out",
                str(tmp_path / "predictions.jsonl"),
                "--resume",
                "--limit",
                "25",
                "--sleep",
                "0.5",
            ]
        )
        == 0
    )

    assert received == {
        "split": "dev",
        "output_path": tmp_path / "predictions.jsonl",
        "resume": True,
        "limit": 25,
        "sleep_seconds": 0.5,
        "strict": False,
    }


def test_submit_passes_strict_flag_to_exporter(tmp_path: Path, monkeypatch) -> None:
    received: dict[str, object] = {}

    def fake_export(split: str, output_path: Path, **options: object) -> int:
        received["output_path"] = output_path
        received.update(options)
        return 0

    monkeypatch.setattr(cli, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(cli, "export_submission", fake_export)

    assert cli.main(["submit", "--strict"]) == 0

    assert received == {
        "output_path": tmp_path / "submission" / "H2_predictions.jsonl",
        "resume": False,
        "limit": None,
        "sleep_seconds": 0.0,
        "strict": True,
    }


def test_flagged_cli_export_requires_review_and_names_reviewer_afterwards(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    source_text = "Type 2 diabetes.\nTab Metformin 500 mg twice daily."
    summary = tmp_path / "H2S-REVIEW.txt"
    summary.write_text(source_text, encoding="utf-8")
    plan = CarePlan.model_validate(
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
                    "source_quote": "Tab Metformin 500 mg twice daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    flagged_report = FaithfulnessReport(
        unverified_tokens=("unsupported dose 750 mg",),
        segment_count=1,
        used_segment_ids=("S1",),
        unused_segments=(),
        unused_safety_segments=(),
        instruction_segment_count=1,
        used_instruction_segment_ids=("S1",),
        unused_instruction_segments=(),
        clinical_history_segments=(),
    )
    verified_report = flagged_report.__class__(
        unverified_tokens=(),
        segment_count=1,
        used_segment_ids=("S1",),
        unused_segments=(),
        unused_safety_segments=(),
        instruction_segment_count=1,
        used_instruction_segment_ids=("S1",),
        unused_instruction_segments=(),
        clinical_history_segments=(),
    )
    monkeypatch.setattr(cli, "extract_care_plan", lambda source, **kwargs: plan)
    monkeypatch.setattr(cli, "create_model_client", lambda: SimpleNamespace(last_attempt=None))
    monkeypatch.setattr(cli, "check_faithfulness", lambda *args, **kwargs: flagged_report)
    monkeypatch.setattr(cli, "translate_plan_items", lambda *args, **kwargs: TranslationResults())
    generated: list[dict[str, object]] = []

    def build_pdf(*args, **kwargs) -> bytes:
        generated.append(kwargs)
        return b"%PDF-review"

    monkeypatch.setattr(cli, "build_fridge_sheet_pdf", build_pdf)
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    fridge_path = tmp_path / "fridge.pdf"

    assert cli.main(["run", str(summary), "--fridge", str(fridge_path)]) == 1
    assert not fridge_path.exists()
    assert "unsupported dose 750 mg" in capsys.readouterr().err
    assert (
        cli.main(
            [
                "review",
                "--id",
                "H2S-REVIEW",
                "--reviewer",
                "Dr. Ada",
                "--note",
                "Confirmed the source dose.",
            ]
        )
        == 0
    )
    review_output = capsys.readouterr().out
    assert "unsupported dose 750 mg" in review_output
    records = [json.loads(line) for line in review_path.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    assert records[0]["id"] == "H2S-REVIEW"
    assert records[0]["reviewer"] == "Dr. Ada"
    assert records[0]["flagged"] == ["Unverified content: unsupported dose 750 mg"]
    assert records[0]["note"] == "Confirmed the source dose."
    assert records[0]["timestamp"].endswith("Z")

    monkeypatch.setattr(cli, "check_faithfulness", lambda *args, **kwargs: flagged_report)
    assert cli.main(["run", str(summary), "--fridge", str(fridge_path)]) == 0
    approved_output = capsys.readouterr().out
    assert fridge_path.read_bytes() == b"%PDF-review"
    assert "Human review: Dr. Ada at " in approved_output
    assert generated[-1]["review_attribution"].startswith("Human review: Dr. Ada at ")

    verified_summary = tmp_path / "H2S-VERIFIED.txt"
    verified_summary.write_text(source_text, encoding="utf-8")
    monkeypatch.setattr(cli, "check_faithfulness", lambda *args, **kwargs: verified_report)
    verified_fridge = tmp_path / "verified.pdf"
    assert cli.main(["run", str(verified_summary), "--fridge", str(verified_fridge)]) == 0
    verified_output = capsys.readouterr().out
    assert verified_fridge.read_bytes() == b"%PDF-review"
    assert "Human review:" not in verified_output
    assert generated[-1] == {}

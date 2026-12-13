"""Tests for the optional web UI.

The pipeline is stubbed here so the page can be checked without a model backend;
`medplain.web.run_pipeline` is the single seam the page calls.
"""

import os
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

import medplain.web as web
from medplain.model import ModelAttempt
from medplain.planner import NeedsReview
from medplain.web import Panel, RunResult, app, highlight

COVERAGE = "Coverage: 8/12 instruction-bearing source segments used"


def _panel(title: str, lang: str, body: str) -> Panel:
    return Panel(
        title=title,
        lang=lang,
        body_html=body,
        status="VERIFIED",
        verified=True,
        coverage=COVERAGE,
        unverified_tokens=[],
        unused_safety=[],
        unused_segments=[],
        clinical_history_segments=[],
    )


def _result(verified: bool = True) -> RunResult:
    return RunResult(
        verdict="VERIFIED" if verified else "FLAGGED",
        headline="Every number and safety sentence in both outputs traces back to the source.",
        verified=verified,
        panels=[
            _panel("English", "en", "Your medicines\n- Metformin: Take 500 mg twice daily."),
            _panel("Telugu", "te", "మీ మందులు\n- Metformin 500 mg: రోజుకు రెండు సార్లు తీసుకోండి."),
        ],
        plan_json='{"medications": []}',
    )


def _post(client: TestClient, summary: str = "Patient: synthetic", translate: bool = True):
    data = {"summary": summary}
    if translate:
        data["translate"] = "1"
    files = {"upload": ("empty.txt", b"")}
    return client.post("/run", data=data, files=files)


def test_index_renders_the_form():
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "<textarea" in response.text
    assert "Discharge summary" in response.text


def test_run_renders_english_and_telugu(monkeypatch):
    result = _result()
    result.fridge_sheet_data_uri = "data:application/pdf;base64,JVBERi0xLjQ="
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)
    response = _post(TestClient(app))
    assert response.status_code == 200
    assert "VERIFIED" in response.text
    assert "Metformin: Take 500 mg twice daily." in response.text
    assert "మీ మందులు" in response.text
    assert COVERAGE in response.text
    assert 'download="medplain-fridge-sheet.pdf"' in response.text
    assert "Download the one-page fridge sheet (PDF)" in response.text


def test_clinical_history_disclosure_remains_expandable(monkeypatch):
    result = _result()
    result.panels[0].clinical_history_segments = ["S1: fictional history"]
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)

    response = _post(TestClient(app))

    assert response.status_code == 200
    assert "Clinical history, not shown (1 segment)" in response.text
    assert "<details>" in response.text


def test_run_accepts_a_pasted_summary_with_no_file(monkeypatch):
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: _result())
    files = {"upload": ("", b"")}
    response = TestClient(app).post("/run", data={"summary": "Patient: synthetic"}, files=files)
    assert response.status_code == 200
    assert "VERIFIED" in response.text


def test_run_requires_some_text():
    response = _post(TestClient(app), summary="   ")
    assert response.status_code == 400
    assert "Paste a discharge summary" in response.text


def test_run_shows_a_pipeline_failure(monkeypatch):
    def boom(source_text: str, translate: bool) -> RunResult:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(web, "run_pipeline", boom)
    response = _post(TestClient(app))
    assert response.status_code == 500
    assert "connection refused" in response.text


def test_run_passes_the_translate_choice(monkeypatch):
    seen = {}

    def record(source_text: str, translate: bool) -> RunResult:
        seen["translate"] = translate
        return _result()

    monkeypatch.setattr(web, "run_pipeline", record)
    _post(TestClient(app), translate=False)
    assert seen["translate"] is False


def test_run_route_uses_provider_router_and_never_reads_legacy_base_url(
    monkeypatch,
    tmp_path: Path,
):
    router = SimpleNamespace(last_attempt=ModelAttempt("gemini", "gemini-3.5-flash", 1))
    dotenv_calls: list[tuple[Path, bool]] = []
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        web,
        "load_dotenv",
        lambda *, dotenv_path, override: dotenv_calls.append((dotenv_path, override)),
    )
    monkeypatch.setattr(web, "create_model_client", lambda: router)
    monkeypatch.setenv("LLM_BASE_URL", "https://legacy.invalid/v1")
    original_getenv = os.getenv

    def guarded_getenv(name: str, *args, **kwargs):
        if name == "LLM_BASE_URL":
            raise AssertionError("web route must not read LLM_BASE_URL")
        return original_getenv(name, *args, **kwargs)

    monkeypatch.setattr(os, "getenv", guarded_getenv)

    def extract(source_text: str, *, client):
        assert source_text == "Patient: synthetic"
        assert client is router
        return NeedsReview(
            needs_review=True,
            raw_model_output="invalid output",
            reason="invalid JSON",
        )

    monkeypatch.setattr(web, "extract_care_plan", extract)

    response = _post(TestClient(app))

    assert response.status_code == 200
    assert dotenv_calls == [(tmp_path / ".env", False)]
    assert "gemini 3.5-flash key 1" in response.text


def test_highlight_marks_an_untraceable_number_and_safety_line():
    body = highlight(
        "Take 500 mg twice daily.\nWatch for vomiting.",
        ["750"],
        ["Watch for vomiting."],
    )
    assert '<mark class="flag">Watch for vomiting.</mark>' in body
    assert "Take 500 mg twice daily." in body


def test_highlight_matches_a_safety_sentence_wrapped_across_lines():
    body = highlight(
        "Continue until reviewed by\n  your clinician.",
        [],
        ["Continue until reviewed by your clinician."],
    )
    assert '<mark class="flag">Continue until reviewed by\n  your clinician.</mark>' in body


def test_highlight_escapes_markup():
    assert highlight("<script>alert(1)</script>", [], []) == (
        "&lt;script&gt;alert(1)&lt;/script&gt;"
    )

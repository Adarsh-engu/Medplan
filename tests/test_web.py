"""Tests for the optional web UI.

The pipeline is stubbed here so the page can be checked without a model backend;
`medplain.web.run_pipeline` is the single seam the page calls.
"""

import os
import re
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

import medplain.web as web
from medplain import review
from medplain.check import FaithfulnessReport
from medplain.fridge_sheet import build_timetable
from medplain.model import ModelAttempt
from medplain.planner import NeedsReview
from medplain.schema import CarePlan
from medplain.translate_te import TranslationResults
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


def _plan_json(source_text: str = "Patient: synthetic") -> str:
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {"text": "synthetic", "source_quote": "synthetic"},
            "medications": [],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    return plan.model_dump_json()


def _result(verified: bool = True) -> RunResult:
    return RunResult(
        verdict="VERIFIED" if verified else "FLAGGED",
        headline="Every number and safety sentence in both outputs traces back to the source.",
        verified=verified,
        panels=[
            _panel("English", "en", "Your medicines\n- Metformin: Take 500 mg twice daily."),
            _panel("Telugu", "te", "మీ మందులు\n- Metformin 500 mg: రోజుకు రెండు సార్లు తీసుకోండి."),
        ],
        plan_json=_plan_json(),
    )


def _post(client: TestClient, summary: str = "Patient: synthetic", translate: bool = True):
    data = {"summary": summary}
    if translate:
        data["translate"] = "1"
    files = {"upload": ("empty.txt", b"")}
    return client.post("/run", data=data, files=files)


def _login(client: TestClient) -> str:
    response = client.post(
        "/clinician/login",
        data={
            "username": os.getenv("MEDPLAIN_CLINICIAN_USER", "clinician"),
            "password": os.getenv("MEDPLAIN_CLINICIAN_PASSWORD", "medplain-demo"),
        },
    )
    assert response.status_code == 200
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', response.text)
    assert match is not None
    return match.group(1)


def test_index_without_clinician_session_redirects_to_login():
    client = TestClient(app)
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/clinician/login"

    login_page = client.get(response.headers["location"])
    assert login_page.status_code == 200
    assert "Clinician login" in login_page.text


def test_logged_in_clinician_sees_the_dashboard():
    client = TestClient(app)
    _login(client)
    response = client.get("/")
    assert response.status_code == 200
    assert "<textarea" in response.text
    assert "Discharge summary" in response.text
    assert 'id="include-telugu" name="translate" value="1" checked' in response.text


def test_clinician_logout_clears_session_and_redirects_to_login():
    client = TestClient(app)
    csrf_token = _login(client)

    response = client.post(
        "/clinician/logout",
        data={"csrf_token": csrf_token},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/clinician/login"
    dashboard = client.get("/", follow_redirects=False)
    assert dashboard.status_code == 303
    assert dashboard.headers["location"] == "/clinician/login"


def test_dashboard_submission_redirects_without_clinician_session():
    client = TestClient(app)
    run_response = client.post(
        "/run",
        data={"summary": "Synthetic summary"},
        follow_redirects=False,
    )
    assign_response = client.post(
        "/assign",
        data={"assignment_token": "unknown", "patient_name": "Patient"},
        follow_redirects=False,
    )

    assert run_response.status_code == 303
    assert run_response.headers["location"] == "/clinician/login"
    assert assign_response.status_code == 303
    assert assign_response.headers["location"] == "/clinician/login"


def test_patient_account_api_does_not_require_clinician_session(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "PATIENT_ACCOUNTS_PATH", tmp_path / "patient-accounts.jsonl")
    response = TestClient(app).get("/api/patients")

    assert response.status_code == 200
    assert {patient["id"] for patient in response.json()["patients"]} == {
        "patient-a",
        "patient-b",
    }


def test_clinician_login_sets_signed_http_only_session_cookie(monkeypatch):
    monkeypatch.setenv("MEDPLAIN_CLINICIAN_USER", "doctor")
    monkeypatch.setenv("MEDPLAIN_CLINICIAN_PASSWORD", "test-password")
    client = TestClient(app)

    response = client.post(
        "/clinician/login",
        data={"username": "doctor", "password": "test-password"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("medplain_session=")
    assert "; httponly" in cookie.lower()
    assert "; samesite=lax" in cookie.lower()
    assert "." in cookie.split(";", maxsplit=1)[0].split("=", maxsplit=1)[1]


def test_run_renders_english_and_telugu(monkeypatch):
    result = _result()
    result.fridge_sheet_data_uri = "data:application/pdf;base64,JVBERi0xLjQ="
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)
    client = TestClient(app)
    _login(client)
    response = _post(client)
    assert response.status_code == 200
    assert "VERIFIED" in response.text
    assert "Metformin: Take 500 mg twice daily." in response.text
    assert "మీ మందులు" in response.text
    assert COVERAGE in response.text
    assert "Source discharge summary" in response.text
    assert "<pre>Patient: synthetic</pre>" in response.text
    assert 'download="medplain-fridge-sheet.pdf"' in response.text
    assert "Download the one-page fridge sheet (PDF)" in response.text


def test_patient_name_is_parsed_from_summary_header():
    assert (
        web._patient_name_from_text("Discharge summary\nPatient: Maya Rao | age 48")
        == "Maya Rao"
    )
    assert web._patient_name_from_text("Discharge summary\nDiagnosis: diabetes") is None
    assert web._summary_id_from_text("summary one") != web._summary_id_from_text("summary two")
    assert web._summary_id_from_text("H2S-EXAMPLE\nsynthetic") == "H2S-EXAMPLE"


def test_assigning_a_verified_run_creates_a_server_patient_account(
    tmp_path: Path,
    monkeypatch,
):
    result = _result()
    result.english_plan = "Take the medicine as directed."
    result.telugu_plan = "మందును సూచించినట్లు తీసుకోండి."
    result.fridge_sheet_data_uri = "data:application/pdf;base64,JVBERi0xLjQ="
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)
    monkeypatch.setattr(web, "PATIENT_ACCOUNTS_PATH", tmp_path / "patient-accounts.jsonl")
    web._ASSIGNABLE_WEB_RUNS.clear()
    client = TestClient(app)
    _login(client)
    source = "Hospital discharge\nPatient: Maya Rao | age 48\nsynthetic summary"

    generated = _post(client, summary=source)

    assert generated.status_code == 200
    assert "Assign patient" in generated.text
    assert 'value="Maya Rao"' in generated.text
    assignment = client.post(
        "/assign",
        data={
            "assignment_token": result.assignment_token,
            "patient_name": "Maya Rao",
        },
    )
    assert assignment.status_code == 200
    assert "Maya Rao can now sign in" in assignment.text

    response = client.get("/api/patients")
    assert response.status_code == 200
    account = next(
        patient
        for patient in response.json()["patients"]
        if patient["dataId"].startswith("patient-created-")
    )
    assert account["name"] == "Maya Rao"
    assert account["generation"]["status"] == "ready"
    assert account["generation"]["english"] == result.english_plan
    assert "source_text" not in account
    web._ASSIGNABLE_WEB_RUNS.clear()


def test_flagged_assignment_stays_held_until_web_review_signoff(
    tmp_path: Path,
    monkeypatch,
):
    result = _result(verified=False)
    result.review_required = True
    result.review_flags = ["Unused safety instruction: Stop taking aspirin."]
    result.review_token = "flagged-assignment-review-token"
    result.english_plan = "Hidden English plan."
    result.telugu_plan = "తెలుగు రహస్య ప్రణాళిక."
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)
    monkeypatch.setattr(web, "PATIENT_ACCOUNTS_PATH", tmp_path / "patient-accounts.jsonl")
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    monkeypatch.setattr(web, "build_fridge_sheet_pdf", lambda *args, **kwargs: b"%PDF-1.4")
    web._ASSIGNABLE_WEB_RUNS.clear()
    web._PENDING_WEB_RUNS.clear()
    client = TestClient(app)
    _login(client)
    source = "Hospital discharge\nPatient: Nia Rao\nsynthetic summary"

    generated = _post(client, summary=source)
    assert "Human review required before download" in generated.text
    pending = web._ASSIGNABLE_WEB_RUNS[result.assignment_token]
    web._PENDING_WEB_RUNS[result.review_token] = pending
    assigned = client.post(
        "/assign",
        data={
            "assignment_token": result.assignment_token,
            "patient_name": "Nia Rao",
        },
    )
    assert assigned.status_code == 200

    held_account = next(
        patient
        for patient in client.get("/api/patients").json()["patients"]
        if patient["dataId"].startswith("patient-created-")
    )
    assert held_account["generation"]["status"] == "failed"
    assert held_account["generation"]["flags"] == result.review_flags
    assert "english" not in held_account["generation"]
    assert "telugu" not in held_account["generation"]
    assert "pdf" not in held_account["generation"]

    reviewed = client.post(
        "/review",
        data={
            "review_token": result.review_token,
            "csrf_token": re.search(
                r'name="csrf_token" value="([^"]+)"',
                generated.text,
            ).group(1),
            "reviewer": "Clinician Example",
            "note": "Checked the stop instruction against the summary.",
        },
    )
    assert reviewed.status_code == 200
    released_account = next(
        patient
        for patient in client.get("/api/patients").json()["patients"]
        if patient["dataId"].startswith("patient-created-")
    )
    assert released_account["generation"]["status"] == "ready"
    assert released_account["generation"]["english"] == result.english_plan
    assert released_account["generation"]["pdf"].startswith("data:application/pdf;base64,JVBER")

    web._ASSIGNABLE_WEB_RUNS.clear()
    web._PENDING_WEB_RUNS.clear()


def test_clinical_history_disclosure_remains_expandable(monkeypatch):
    result = _result()
    result.panels[0].clinical_history_segments = ["S1: fictional history"]
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)

    client = TestClient(app)
    _login(client)
    response = _post(client)

    assert response.status_code == 200
    assert "Clinical history, not shown (1 segment)" in response.text
    assert "<details>" in response.text


def test_run_accepts_a_pasted_summary_with_no_file(monkeypatch):
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: _result())
    client = TestClient(app)
    _login(client)
    files = {"upload": ("", b"")}
    response = client.post("/run", data={"summary": "Patient: synthetic"}, files=files)
    assert response.status_code == 200
    assert "VERIFIED" in response.text


def test_run_separates_reloaded_diagnostics_from_patient_advice(monkeypatch):
    source_text = "Patient: synthetic"
    diagnostic_text = "Medication X has no parseable frequency."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "synthetic",
                "source_quote": source_text,
            },
            "medications": [],
            "warnings": [
                {
                    "text": diagnostic_text,
                    "source_quote": source_text,
                    "diagnostic": True,
                }
            ],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    result = _result()
    result.plan_json = plan.model_dump_json()
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)

    client = TestClient(app)
    _login(client)
    response = _post(client)

    assert response.status_code == 200
    assert '<details class="internal-diagnostics">' in response.text
    assert "Internal diagnostics (not patient advice)" in response.text
    assert diagnostic_text in response.text


def test_run_requires_some_text():
    client = TestClient(app)
    _login(client)
    response = _post(client, summary="   ")
    assert response.status_code == 400
    assert "Paste a discharge summary" in response.text


def test_run_shows_a_pipeline_failure(monkeypatch):
    def boom(source_text: str, translate: bool) -> RunResult:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(web, "run_pipeline", boom)
    client = TestClient(app)
    _login(client)
    response = _post(client)
    assert response.status_code == 500
    assert "connection refused" in response.text


def test_run_passes_the_translate_choice(monkeypatch):
    seen = {}

    def record(source_text: str, translate: bool) -> RunResult:
        seen["translate"] = translate
        return _result()

    monkeypatch.setattr(web, "run_pipeline", record)
    client = TestClient(app)
    _login(client)
    _post(client, translate=False)
    assert seen["translate"] is False


def test_plan_api_returns_bilingual_artifacts_and_timetable(monkeypatch):
    result = _result()
    result.english_plan = "Take Metformin 500 mg twice daily with food."
    result.telugu_plan = "Metformin 500 mg రోజుకు రెండుసార్లు తీసుకోండి."
    result.timetable = [
        {
            "medicine": "Metformin",
            "dose": "500 mg",
            "frequency": "twice daily",
            "duration": "",
            "slots": {
                "morning": "500 mg",
                "afternoon": "",
                "night": "500 mg",
                "asNeeded": "",
            },
        }
    ]
    result.fridge_sheet_data_uri = "data:application/pdf;base64,JVBERi0xLjQ="
    seen = {}

    def run_pipeline(source_text: str, translate: bool) -> RunResult:
        seen["source_text"] = source_text
        seen["translate"] = translate
        return result

    monkeypatch.setattr(web, "run_pipeline", run_pipeline)
    response = TestClient(app).post(
        "/api/plan",
        headers={"Origin": "http://192.168.1.25:8081"},
        json={
            "language": "te",
            "diagnosis": "Type 2 diabetes",
            "discharge_summary": "Synthetic summary for a small test.",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    assert seen == {
        "source_text": "Synthetic summary for a small test.",
        "translate": True,
    }
    assert response.json() == {
        "language": "te",
        "diagnosis": "Type 2 diabetes",
        "faithfulness_status": "verified",
        "english_plan": "Take Metformin 500 mg twice daily with food.",
        "telugu_plan": "Metformin 500 mg రోజుకు రెండుసార్లు తీసుకోండి.",
        "timetable": result.timetable,
        "fridge_sheet": "data:application/pdf;base64,JVBERi0xLjQ=",
    }


def test_plan_api_keeps_as_needed_dose_visible_in_timetable(monkeypatch):
    source_text = "Tab. Rescue 100 mg as needed."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {"text": "Synthetic", "source_quote": source_text},
            "medications": [
                {
                    "name": "Rescue",
                    "dose": "100 mg",
                    "frequency": "as needed",
                    "source_quote": source_text,
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    result = _result()
    result.timetable = build_timetable(plan)
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)

    response = TestClient(app).post(
        "/api/plan",
        headers={"Origin": "http://192.168.1.25:8081"},
        json={
            "language": "en",
            "diagnosis": "Synthetic",
            "discharge_summary": source_text,
        },
    )

    assert response.status_code == 200
    medicine = response.json()["timetable"][0]
    assert medicine["medicine"] == "Rescue"
    assert medicine["dose"] == "100 mg"
    assert medicine["slots"] == {
        "morning": "",
        "afternoon": "",
        "night": "",
        "asNeeded": "100 mg",
    }


def test_flagged_plan_api_returns_reasons_without_artifacts(monkeypatch):
    result = _result(verified=False)
    result.review_flags = ["Unverified content: unexpected 750 mg"]
    result.english_plan = "Do not return this English plan."
    result.telugu_plan = "Do not return this Telugu plan."
    result.timetable = [{"medicine": "Metformin"}]
    result.fridge_sheet_data_uri = "data:application/pdf;base64,secret"
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)

    response = TestClient(app).post(
        "/api/plan",
        json={
            "language": "en",
            "diagnosis": "Type 2 diabetes",
            "discharge_summary": "Synthetic summary for a flagged test.",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["faithfulness_status"] == "flagged"
    assert data["flag_reasons"] == ["Unverified content: unexpected 750 mg"]
    assert not {
        "english_plan",
        "telugu_plan",
        "timetable",
        "fridge_sheet",
    }.intersection(data)


def test_flagged_web_plan_shows_reasons_and_disables_download(monkeypatch):
    result = _result(verified=False)
    result.review_required = True
    result.review_flags = ["Unused safety instruction: Stop taking aspirin."]
    result.review_token = "test-review-token"
    monkeypatch.setattr(web, "run_pipeline", lambda source_text, translate: result)

    client = TestClient(app)
    _login(client)
    response = _post(client)

    assert response.status_code == 200
    assert "Unused safety instruction: Stop taking aspirin." in response.text
    assert "Human review required before download" in response.text
    assert "Download disabled until reviewed" in response.text
    assert 'download="medplain-fridge-sheet.pdf"' not in response.text


def test_web_review_submission_enables_fridge_download(
    tmp_path: Path,
    monkeypatch,
) -> None:
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    summary_id = "H2S-WEB-REVIEW"
    flags = ["Unverified content: unexpected 750 mg"]
    review.save_pending_flags(summary_id, tuple(flags), path=pending_path)
    result = _result(verified=False)
    result.summary_id = summary_id
    result.review_required = True
    result.review_flags = flags
    result.review_token = "web-test-token"
    web._PENDING_WEB_RUNS.clear()
    web._PENDING_WEB_RUNS[result.review_token] = web._PendingWebRun(
        result,
        None,
        "Synthetic source summary.",
    )
    client = TestClient(app)
    csrf_token = _login(client)
    notices: list[str] = []

    def build_pdf(plan, source_text, review_id, *, review_attribution, review_flags):
        assert review_id == summary_id
        assert review_flags == tuple(flags)
        notices.append(review_attribution)
        return b"%PDF-reviewed"

    monkeypatch.setattr(web, "build_fridge_sheet_pdf", build_pdf)
    response = client.post(
        "/review",
        data={
            "review_token": result.review_token,
            "csrf_token": csrf_token,
            "reviewer": "Nurse Example",
            "note": "Checked the stop instruction against the summary.",
        },
    )

    assert response.status_code == 200
    assert 'download="medplain-fridge-sheet.pdf"' in response.text
    assert "Reviewed by Nurse Example at " in response.text
    assert notices[0].startswith("Human review: Nurse Example at ")
    record = review.load_review_record(summary_id, path=review_path)
    assert record is not None
    assert record.clinician == os.getenv("MEDPLAIN_CLINICIAN_USER", "clinician")
    assert result.review_required is False
    web._PENDING_WEB_RUNS.clear()


def test_web_review_rejects_unauthenticated_submission():
    response = TestClient(app).post(
        "/review",
        data={
            "review_token": "unknown-review-token",
            "csrf_token": "arbitrary",
            "reviewer": "Clinician Example",
            "note": "Attempted without a session.",
        },
    )
    assert response.status_code == 401


def test_web_review_rejects_invalid_csrf_token(
    tmp_path: Path,
    monkeypatch,
):
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    result = _result(verified=False)
    result.summary_id = "H2S-WEB-CSRF"
    result.review_required = True
    result.review_flags = ["Unverified content: unexpected 750 mg"]
    result.review_token = "web-csrf-token"
    web._PENDING_WEB_RUNS.clear()
    web._PENDING_WEB_RUNS[result.review_token] = web._PendingWebRun(
        result,
        None,
        "Synthetic source summary.",
    )
    client = TestClient(app)
    _login(client)

    response = client.post(
        "/review",
        data={
            "review_token": result.review_token,
            "csrf_token": "not-the-session-token",
            "reviewer": "Nurse Example",
            "note": "Checked the summary.",
        },
    )

    assert response.status_code == 403
    assert not review_path.exists()
    assert result.review_token in web._PENDING_WEB_RUNS
    web._PENDING_WEB_RUNS.clear()


def test_web_review_rejects_notes_over_2000_characters(tmp_path, monkeypatch):
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    result = _result(verified=False)
    result.summary_id = "H2S-WEB-LONG-NOTE"
    result.review_required = True
    result.review_flags = ["Unverified content: unexpected 750 mg"]
    result.review_token = "web-long-note-token"
    web._PENDING_WEB_RUNS.clear()
    web._PENDING_WEB_RUNS[result.review_token] = web._PendingWebRun(
        result,
        None,
        "Synthetic source summary.",
    )
    client = TestClient(app)
    csrf_token = _login(client)

    response = client.post(
        "/review",
        data={
            "review_token": result.review_token,
            "csrf_token": csrf_token,
            "reviewer": "Nurse Example",
            "review_note": "x" * 2001,
        },
    )

    assert response.status_code == 400
    assert "2000 characters or fewer" in response.text
    assert not review_path.exists()
    web._PENDING_WEB_RUNS.clear()


def test_flagged_pipeline_persists_reasons_without_building_fridge(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source = "Type 2 diabetes.\nTab Metformin 500 mg twice daily."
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
        context={"source_text": source},
    )
    report = FaithfulnessReport(
        unverified_tokens=("750 mg",),
        segment_count=1,
        used_segment_ids=("S1",),
        unused_segments=(),
        unused_safety_segments=(),
        instruction_segment_count=1,
        used_instruction_segment_ids=("S1",),
        unused_instruction_segments=(),
        clinical_history_segments=(),
    )
    monkeypatch.setattr(web, "load_dotenv", lambda **kwargs: None)
    monkeypatch.setattr(web, "create_model_client", lambda: SimpleNamespace(last_attempt=None))
    monkeypatch.setattr(web, "extract_care_plan", lambda source_text, *, client: plan)
    monkeypatch.setattr(
        web,
        "translate_plan_items",
        lambda received_plan, *, client: TranslationResults(),
    )
    monkeypatch.setattr(web, "check_faithfulness", lambda *args, **kwargs: report)
    monkeypatch.setattr(
        web,
        "build_fridge_sheet_pdf",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("PDF must be gated")),
    )
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    web._PENDING_WEB_RUNS.clear()

    result = web.run_pipeline(source, translate=True)

    assert result.review_required
    assert result.fridge_sheet_data_uri == ""
    assert "Unverified content: 750 mg" in result.review_flags
    assert web._PENDING_WEB_RUNS[result.review_token].result is result
    web._PENDING_WEB_RUNS.clear()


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

    client = TestClient(app)
    _login(client)
    response = _post(client)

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

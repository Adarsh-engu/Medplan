import re
from pathlib import Path

from fastapi.testclient import TestClient

from medplain import provenance, review, web
from medplain.planner import extract_care_plan, number_segments
from medplain.readability import (
    assess_english_readability,
    assess_telugu_readability,
    count_telugu_aksharas,
)
from medplain.schema import CarePlan
from medplain.timing import (
    classify_timing_provenance,
    extract_explicit_clock_times,
    extract_medication_date_window,
)
from medplain.web import app


class _FakeChoice:
    def __init__(self, content: str) -> None:
        self.message = type("Msg", (), {"content": content})()


class _FakeCompletions:
    def __init__(self, response_text: str) -> None:
        self._text = response_text

    def create(self, **_kwargs):
        return type("Resp", (), {"choices": [_FakeChoice(self._text)]})()


class _FakeClient:
    def __init__(self, response_text: str) -> None:
        self.last_attempt = None
        self.chat = type("Chat", (), {"completions": _FakeCompletions(response_text)})()


def _login_clinician(client: TestClient) -> str:
    response = client.post(
        "/clinician/login",
        data={"username": "clinician", "password": "medplain-demo"},
    )
    assert response.status_code == 200
    match = re.search(r'<meta name="csrf-token" content="([^"]+)">', response.text)
    assert match is not None
    return match.group(1)


def test_explicit_clock_times_never_infer_from_od_bd_tds_or_sos() -> None:
    assert extract_explicit_clock_times("Metformin 500 mg OD") == ()
    assert extract_explicit_clock_times("Metformin 500 mg BD after food") == ()
    assert extract_explicit_clock_times("Paracetamol 650 mg TDS for 3 days") == ()
    assert extract_explicit_clock_times("Atorvastatin 20 mg at night") == ()
    assert extract_explicit_clock_times("Take at 8:00 AM and 8:00 PM") == ("08:00", "20:00")
    assert extract_explicit_clock_times("Give at 08:00 and 20:30 hrs") == ("08:00", "20:30")
    # Ambiguous bare 8:00 without AM/PM must not invent AM vs PM.
    assert extract_explicit_clock_times("Take at 8:00") == ()

    assert classify_timing_provenance("SOS at 8:00 AM", ["08:00"], None) == "as_needed"
    assert classify_timing_provenance("at 8:00 AM", ["08:00"], None) == "explicit_clock"
    assert (
        classify_timing_provenance(
            "BD",
            [],
            {"morning": "500 mg", "afternoon": "", "night": "500 mg", "asNeeded": ""},
        )
        == "inferred"
    )
    assert (
        classify_timing_provenance(
            "at night",
            [],
            {"morning": "", "afternoon": "", "night": "20 mg", "asNeeded": ""},
        )
        == "explicit_period"
    )


def test_medication_date_window_respects_discharge_date_and_duration() -> None:
    source = "Discharge: 2026-12-10\n- Metformin 500 mg at 8:00 AM for 5 days."
    assert extract_medication_date_window(
        "- Metformin 500 mg at 8:00 AM for 5 days.",
        source,
        5,
        "5 days",
    ) == ("2026-12-10", "2026-12-14")

    assert extract_medication_date_window(
        "- Thyroxine 50 mcg at 7:00 AM lifelong.",
        source,
        None,
        "lifelong",
    ) == ("2026-12-10", None)


def test_api_patients_delivers_structured_care_plan_without_raw_quotes_or_diagnostics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source_text = (
        "Discharge: 2026-12-15\n"
        "Patient: Kavya Rao\n"
        "Discharge diagnosis:\nType 2 diabetes.\n"
        "Allergies:\n- Penicillin causes rash.\n"
        "Restrictions:\n- Do not drive for 1 week.\n"
        "Discharge medications:\n"
        "- Metformin 500 mg by mouth at 8:00 AM and 8:00 PM with food for 5 days.\n"
        "- Paracetamol 500 mg SOS for pain.\n"
        "Diet:\n- Limit sugary drinks.\n"
        "Warning signs:\n- Seek urgent care for chest pain.\n"
        "Follow-up:\n- Clinic visit in 1 week; bring glucose log.\n"
    )
    plan = extract_care_plan(
        source_text,
        client=_FakeClient("Type 2 diabetes. [S4]"),
        drug_reference={},
    )
    assert not isinstance(plan, type(None)) and isinstance(plan, CarePlan)
    plan = plan.model_copy(
        update={
            "warnings": [
                *plan.warnings,
                plan.warnings[0].model_copy(
                    update={"text": "Internal parsing diagnostic.", "diagnostic": True}
                ),
            ]
        }
    )

    monkeypatch.setattr(web, "PATIENT_ACCOUNTS_PATH", tmp_path / "patient-accounts.jsonl")
    web._PATIENT_ACCOUNTS_PATH_TEST = tmp_path
    account_record = {
        "id": "patient-created-structured",
        "name": "Kavya Rao",
        "dataId": "patient-created-structured",
        "language": "en",
        "diagnosis": "Type 2 diabetes.",
        "summary_id": "H2S-STRUCT",
        "verified": True,
        "revoked": False,
        "assigned_at": "2026-12-15T09:00:00Z",
        "review_flags": [],
        "plan_json": plan.model_dump_json(),
        "source_text": source_text,
        "english_plan": "English summary.",
        "telugu_plan": "తెలుగు సారాంశం.",
        "timetable": [],
        "fridge_sheet": "data:application/pdf;base64,JVBERi0xLjQ=",
    }
    web._write_patient_accounts([account_record])

    client = TestClient(app)
    response = client.get("/api/patients")
    assert response.status_code == 200
    patient = next(
        row for row in response.json()["patients"] if row["id"] == "patient-created-structured"
    )
    gen = patient["generation"]
    assert gen["status"] == "ready"
    care_plan = gen["carePlan"]
    assert care_plan["diagnosis_summary"] == {"text": "Type 2 diabetes."}
    assert "source_quote" not in care_plan["diagnosis_summary"]
    assert care_plan["allergies"] == [{"text": "Penicillin causes rash."}]
    assert care_plan["restrictions"] == [{"text": "Do not drive for 1 week."}]
    assert [w["text"] for w in care_plan["warnings"]] == ["Seek urgent care for chest pain."]
    assert "Internal parsing diagnostic." not in str(care_plan)

    metformin = care_plan["medications"][0]
    assert metformin["explicit_times"] == ["08:00", "20:00"]
    assert metformin["timing_source"] == "explicit_clock"
    assert metformin["start_date"] == "2026-12-15"
    assert metformin["end_date"] == "2026-12-19"
    assert "source_quote" not in metformin

    paracetamol = care_plan["medications"][1]
    assert paracetamol["explicit_times"] == []
    assert paracetamol["timing_source"] == "as_needed"


def test_revoked_and_restored_patient_plan_enforces_api_gate(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source_text = "Type 2 diabetes.\nMetformin 500 mg by mouth at 8:00 AM daily."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {"text": "Type 2 diabetes.", "source_quote": "Type 2 diabetes."},
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "at 8:00 AM",
                    "explicit_times": ["08:00"],
                    "source_quote": "Metformin 500 mg by mouth at 8:00 AM daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    monkeypatch.setattr(web, "PATIENT_ACCOUNTS_PATH", tmp_path / "patient-accounts.jsonl")
    web._write_patient_accounts(
        [
            {
                "id": "patient-created-revokable",
                "name": "Revoke Target",
                "dataId": "patient-created-revokable",
                "language": "en",
                "diagnosis": "Type 2 diabetes.",
                "summary_id": "H2S-REV1",
                "verified": True,
                "revoked": False,
                "review_flags": [],
                "plan_json": plan.model_dump_json(),
                "source_text": source_text,
                "english_plan": "Take Metformin 500 mg.",
                "telugu_plan": "Metformin 500 mg తీసుకోండి.",
                "timetable": [],
                "fridge_sheet": "data:application/pdf;base64,JVBERi0xLjQ=",
            }
        ]
    )
    client = TestClient(app)
    csrf = _login_clinician(client)

    revoke_resp = client.post(
        "/patients/patient-created-revokable/revoke",
        data={"csrf_token": csrf, "reason": "Clinician spotted a dosing change."},
    )
    assert revoke_resp.status_code == 200

    api_after_revoke = next(
        row
        for row in client.get("/api/patients").json()["patients"]
        if row["id"] == "patient-created-revokable"
    )
    assert api_after_revoke["generation"]["status"] == "failed"
    assert "carePlan" not in api_after_revoke["generation"]
    assert "english" not in api_after_revoke["generation"]
    assert "diagnosis" not in api_after_revoke

    restore_resp = client.post(
        "/patients/patient-created-revokable/restore",
        data={"csrf_token": csrf},
    )
    assert restore_resp.status_code == 200
    api_after_restore = next(
        row
        for row in client.get("/api/patients").json()["patients"]
        if row["id"] == "patient-created-revokable"
    )
    assert api_after_restore["generation"]["status"] == "ready"
    care_plan = api_after_restore["generation"]["carePlan"]
    assert care_plan["diagnosis_summary"]["text"] == "Type 2 diabetes."


def test_provenance_mapping_detects_pages_sections_and_missing_evidence() -> None:
    paginated_source = (
        "--- Page 1 ---\n"
        "DISCHARGE DIAGNOSIS:\n"
        "Type 2 diabetes.\n"
        "--- Page 2 ---\n"
        "DISCHARGE MEDICATIONS:\n"
        "- Metformin 500 mg BD with food."
    )
    segments = number_segments(paginated_source)
    markers = provenance.detect_page_markers(paginated_source)
    ev = provenance.locate_quote_evidence(
        paginated_source,
        "- Metformin 500 mg BD with food.",
        segments,
        markers,
    )
    assert ev["grounded"] is True
    assert ev["page_number"] == 2
    assert ev["section"] == "DISCHARGE MEDICATIONS"
    assert len(ev["segment_ids"]) >= 1

    # Never fabricate page numbers for unpaginated text.
    unpaginated = "DISCHARGE DIAGNOSIS:\nStable.\nDISCHARGE MEDICATIONS:\n- Metformin 500 mg BD."
    assert provenance.detect_page_markers(unpaginated) == []
    unpaginated_ev = provenance.locate_quote_evidence(
        unpaginated,
        "- Metformin 500 mg BD.",
        number_segments(unpaginated),
        [],
    )
    assert unpaginated_ev["page_number"] is None

    # Missing/ungrounded quote flags cleanly as missing_evidence.
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {"text": "Stable.", "source_quote": "Stable."},
            "medications": [
                {
                    "name": "Metformin",
                    "dose": None,
                    "frequency": "BD",
                    "source_quote": "- Metformin 500 mg BD.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": unpaginated},
    )
    rows = provenance.build_plan_provenance(
        plan,
        unpaginated,
        summary_id="H2S-PROV",
        source_document="summary.txt",
    )
    dose_row = next(r for r in rows if r["field_path"] == "medications[0].dose")
    assert dose_row["review_status"] == "missing_evidence"
    assert dose_row["source_document"] == "summary.txt (H2S-PROV)"


def test_clinician_correction_preserves_original_and_logs_history(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source_text = "Type 2 diabetes.\nDISCHARGE MEDICATIONS:\n- Metformin 500 mg twice daily."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {"text": "Type 2 diabetes.", "source_quote": "Type 2 diabetes."},
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "source_quote": "- Metformin 500 mg twice daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source_text},
    )
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", tmp_path / "reviews.jsonl")
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", tmp_path / "pending.jsonl")
    web._EDITABLE_WEB_RUNS.clear()
    web._PENDING_WEB_RUNS.clear()
    web._ASSIGNABLE_WEB_RUNS.clear()

    client = TestClient(app)
    csrf = _login_clinician(client)
    edit_token = "test-edit-token"
    run_result = web._evaluate_plan_into_result(
        plan,
        source_text,
        summary_id="H2S-EDIT",
        source_document="Pasted discharge summary",
        translate=False,
        translations=None,
        existing_edit_token=edit_token,
    )
    pending = web._PendingWebRun(
        run_result,
        plan,
        source_text,
        original_plan=plan,
        history=list(run_result.correction_history),
        translate=False,
    )
    web._EDITABLE_WEB_RUNS[edit_token] = pending

    response = client.post(
        "/correct",
        data={
            "csrf_token": csrf,
            "edit_token": edit_token,
            "field_path": "medications[0].dose",
            "corrected_value": "250 mg",
            "correction_note": "Reduced dose per renal function review.",
        },
    )
    assert response.status_code == 200
    assert "Original extracted value:" in response.text
    assert "500 mg" in response.text
    assert "250 mg" in response.text
    assert "Reduced dose per renal function review." in response.text
    assert pending.original_plan is not None
    assert pending.original_plan.medications[0].dose == "500 mg"
    assert pending.plan.medications[0].dose == "250 mg"
    assert any(event["action"] == "manual_correction" for event in pending.history)


def test_readability_scoring_covers_english_and_telugu_without_cross_formula() -> None:
    simple_en = "Take Metformin 500 mg with breakfast. Call your doctor for chest pain."
    en_simple = assess_english_readability(simple_en)
    assert en_simple["language"] == "en"
    assert en_simple["score"] <= 8.5
    assert "not medical accuracy" in en_simple["disclaimer"].casefold()

    dense_en = (
        "Administer antihypertensive pharmacotherapy BD PO alongside daily monitoring "
        "for postoperative hyperglycemia, acute dyspnea, recurrent vomiting, and "
        "anticoagulation complications whenever new symptoms suddenly worsen."
    )
    en_dense = assess_english_readability(dense_en)
    assert en_dense["rating"] == "Needs simplification"
    assert any(flag["category"] == "unclear_abbreviation" for flag in en_dense["flags"])
    assert any(flag["category"] == "long_sentence" for flag in en_dense["flags"])
    assert any(flag["category"] == "complex_terminology" for flag in en_dense["flags"])

    # Verify Telugu akshara counting and Telugu heuristic flags.
    assert count_telugu_aksharas("మందు") == 2
    simple_te = "మీ ఆరోగ్యం స్థిరంగా ఉంది.\n- Metformin 500 mg: రోజుకు రెండు సార్లు భోజనంతో తీసుకోండి."
    te_simple = assess_telugu_readability(simple_te)
    assert te_simple["language"] == "te"
    assert "not Flesch-Kincaid" in te_simple["method"]
    assert te_simple["rating"] == "Easy to read"

    formal_untranslated_te = "రోగి ఈ ఔషధం twice daily సేవించండి. Please follow-up with food."
    te_dense = assess_telugu_readability(formal_untranslated_te)
    assert te_dense["rating"] == "Needs simplification"
    assert any(f["category"] == "formal_register" for f in te_dense["flags"])
    assert any(f["category"] == "untranslated_english" for f in te_dense["flags"])

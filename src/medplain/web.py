"""Minimal web UI for medplain.

Paste or upload a discharge summary, then read the English and Telugu care plan
side by side with the faithfulness verdict. Start it with:

    python -m uvicorn medplain.web:app --host 0.0.0.0 --port 8000

The steps mirror `src/medplain/cli.py` (extract, translate, render, check), so
the page and the command line cannot drift apart.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal, Sequence

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request

from medplain import review
from medplain.check import FaithfulnessReport, check_faithfulness
from medplain.fridge_sheet import (
    _PATIENT_NAME,
    build_fridge_sheet_pdf,
    build_timetable,
    summary_id_from_text,
)
from medplain.model import create_model_client
from medplain.paths import repo_root
from medplain.planner import NeedsReview, extract_care_plan
from medplain.provenance import apply_plan_correction, build_plan_provenance
from medplain.readability import assess_english_readability, assess_telugu_readability
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.schema import CarePlan
from medplain.timing import serialize_patient_care_plan
from medplain.translate_te import translate_plan_items, translation_review_reasons

MAX_UPLOAD_BYTES = 200_000
PROJECT_ROOT = repo_root()
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"
PATIENT_ACCOUNTS_PATH = PROJECT_ROOT / ".cache" / "patient-accounts.jsonl"
_PATIENT_ACCOUNTS_LOCK = threading.RLock()
_BASE_PATIENT_ACCOUNTS: tuple[dict[str, Any], ...] = (
    {
        "id": "patient-a",
        "name": "Patient A · తెలుగు",
        "role": "patient",
        "dataId": "patient-a",
        "language": "te",
    },
    {
        "id": "patient-b",
        "name": "Patient B · English",
        "role": "patient",
        "dataId": "patient-b",
        "language": "en",
    },
)

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
app = FastAPI(title="medplain")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv(
        "MEDPLAIN_SESSION_SECRET",
        "medplain-local-session-secret-change-me",
    ),
    session_cookie="medplain_session",
    same_site="lax",
    https_only=False,
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class PlanRequest(BaseModel):
    """Input for generating a patient-facing care plan."""

    model_config = ConfigDict(extra="forbid")

    language: Literal["en", "te"]
    diagnosis: str = Field(min_length=1, max_length=500)
    discharge_summary: str = Field(min_length=1, max_length=MAX_UPLOAD_BYTES)

    @field_validator("diagnosis", "discharge_summary")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class TimetableSlots(BaseModel):
    morning: str
    afternoon: str
    night: str
    as_needed: str = Field(alias="asNeeded", serialization_alias="asNeeded")


class TimetableEntry(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    medicine: str
    dose: str
    frequency: str
    duration: str
    slots: TimetableSlots | None
    explicit_times: list[str] | None = Field(
        default=None, alias="explicitTimes", serialization_alias="explicitTimes"
    )
    timing_source: Literal[
        "explicit_clock",
        "explicit_period",
        "inferred",
        "as_needed",
        "unmapped",
    ] | None = Field(
        default=None, alias="timingSource", serialization_alias="timingSource"
    )
    start_date: str | None = Field(
        default=None, alias="startDate", serialization_alias="startDate"
    )
    end_date: str | None = Field(
        default=None, alias="endDate", serialization_alias="endDate"
    )


class PlanResponse(BaseModel):
    """JSON response; artifacts are omitted unless the faithfulness check passes."""

    language: Literal["en", "te"]
    diagnosis: str
    faithfulness_status: Literal["verified", "flagged"]
    english_plan: str | None = None
    telugu_plan: str | None = None
    timetable: list[TimetableEntry] | None = None
    fridge_sheet: str | None = None
    flag_reasons: list[str] | None = None


class PatientAccountResponse(BaseModel):
    """Patient login entry and only the plan artifacts currently cleared for release."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    role: Literal["patient"] = "patient"
    data_id: str = Field(alias="dataId")
    language: Literal["en", "te"]
    age: int | None = None
    diagnosis: str | None = None
    generation: dict[str, Any] | None = None


class PatientAccountsResponse(BaseModel):
    patients: list[PatientAccountResponse]


@dataclass
class Panel:
    """One rendered output (English or Telugu) with its faithfulness report."""

    title: str
    lang: str
    body_html: str
    status: str
    verified: bool
    coverage: str
    unverified_tokens: list[str]
    unused_safety: list[str]
    unused_segments: list[str]
    clinical_history_segments: list[str]


@dataclass
class RunResult:
    """Everything the page shows for one submitted summary."""

    verdict: str
    headline: str
    verified: bool = False
    reasons: list[str] = field(default_factory=list)
    panels: list[Panel] = field(default_factory=list)
    internal_diagnostics: list[str] = field(default_factory=list)
    plan_json: str = ""
    raw_model_output: str = ""
    backend: str = ""
    fridge_sheet_data_uri: str = ""
    summary_id: str = ""
    review_required: bool = False
    review_flags: list[str] = field(default_factory=list)
    review_token: str = ""
    reviewer: str = ""
    review_timestamp: str = ""
    review_note: str = ""
    generated_at: str = ""
    english_plan: str = ""
    telugu_plan: str = ""
    timetable: list[dict[str, Any]] = field(default_factory=list)
    patient_name: str = ""
    assignment_token: str = ""
    assigned_patient: str = ""
    edit_token: str = ""
    source_document: str = "Pasted discharge summary"
    readability_en: dict[str, Any] | None = None
    readability_te: dict[str, Any] | None = None
    provenance: list[dict[str, Any]] = field(default_factory=list)
    correction_history: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _PendingWebRun:
    result: RunResult
    plan: CarePlan
    source_text: str
    source_document: str = "Pasted discharge summary"
    original_plan: CarePlan | None = None
    translations: dict[str, Any] | None = None
    corrections: dict[str, dict[str, Any]] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    assigned_patient_id: str | None = None
    translate: bool = True


_PENDING_WEB_RUNS: dict[str, _PendingWebRun] = {}
_ASSIGNABLE_WEB_RUNS: dict[str, _PendingWebRun] = {}
_EDITABLE_WEB_RUNS: dict[str, _PendingWebRun] = {}


def _patient_name_from_text(source_text: str) -> str | None:
    """Return a patient name from the source header, if it has one."""
    match = _PATIENT_NAME.search(source_text)
    return match.group(1).strip(" \t-") if match else None


def _summary_id_from_text(source_text: str) -> str:
    fallback = "WEB-" + hashlib.sha256(source_text.encode("utf-8")).hexdigest()[:24].upper()
    return summary_id_from_text(source_text, fallback=fallback)


def _read_patient_accounts() -> list[dict[str, Any]]:
    path = PATIENT_ACCOUNTS_PATH
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number} is malformed JSON") from error
            if not isinstance(record, dict):
                raise ValueError(f"{path}:{line_number} must contain a JSON object")
            records.append(record)
    return records


def _write_patient_accounts(records: list[dict[str, Any]]) -> None:
    path = PATIENT_ACCOUNTS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f"{path.name}.tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    temporary_path.replace(path)


def _ready_patient_generation(
    record: dict[str, Any],
    fridge_sheet: str,
) -> dict[str, Any]:
    english = record.get("english_plan")
    telugu = record.get("telugu_plan")
    timetable = record.get("timetable")
    if (
        not isinstance(english, str)
        or not english.strip()
        or not isinstance(telugu, str)
        or not telugu.strip()
        or not isinstance(timetable, list)
        or not fridge_sheet.startswith("data:application/pdf;base64,")
    ):
        raise ValueError(f"Released patient plan {record.get('id')} has incomplete artifacts.")

    assigned_at = record.get("assigned_at")
    issued_date = (
        assigned_at[:10]
        if isinstance(assigned_at, str) and len(assigned_at) >= 10
        else None
    )
    care_plan_payload: dict[str, Any] | None = None
    source_text = record.get("source_text")
    plan_json = record.get("plan_json")
    if isinstance(source_text, str) and isinstance(plan_json, str) and plan_json.strip():
        plan = CarePlan.model_validate_json(plan_json, context={"source_text": source_text})
        timetable = build_timetable(
            plan,
            source_text=source_text,
            fallback_start_date=issued_date,
        )
        care_plan_payload = serialize_patient_care_plan(
            plan,
            source_text,
            timetable=timetable,
            plan_issued_date=issued_date,
        )

    payload: dict[str, Any] = {
        "status": "ready",
        "english": english,
        "telugu": telugu,
        "timetable": timetable,
        "pdf": fridge_sheet,
    }
    if care_plan_payload is not None:
        payload["carePlan"] = care_plan_payload
    return payload


def _patient_generation(record: dict[str, Any]) -> dict[str, Any]:
    if record.get("revoked") is True:
        raw_reasons = record.get("revoke_reasons")
        reasons = (
            [reason for reason in raw_reasons if isinstance(reason, str) and reason.strip()]
            if isinstance(raw_reasons, list)
            else []
        )
        return {
            "status": "failed",
            "message": "This plan was held or revoked by a clinician.",
            "flags": reasons or ["Held by a clinician for further review."],
        }

    if record.get("verified") is True:
        fridge_sheet = record.get("fridge_sheet")
        if not isinstance(fridge_sheet, str):
            raise ValueError(f"Verified patient plan {record.get('id')} has no fridge sheet.")
        return _ready_patient_generation(record, fridge_sheet)

    summary_id = record.get("summary_id")
    flags = record.get("review_flags")
    if (
        not isinstance(summary_id, str)
        or not isinstance(flags, list)
        or any(not isinstance(flag, str) for flag in flags)
        or not flags
    ):
        return {
            "status": "failed",
            "message": "The server flagged this plan and withheld its artifacts.",
            "flags": flags if isinstance(flags, list) else [],
        }

    review_record = review.load_review_record(
        summary_id,
        path=review.REVIEW_LOG_PATH,
    )
    if review_record is None or review_record.flagged != tuple(flags):
        return {
            "status": "failed",
            "message": "The server flagged this plan and withheld its artifacts.",
            "flags": flags,
        }

    source_text = record.get("source_text")
    plan_json = record.get("plan_json")
    if not isinstance(source_text, str) or not isinstance(plan_json, str):
        raise ValueError(f"Reviewed patient plan {record.get('id')} is missing its source data.")
    plan = CarePlan.model_validate_json(plan_json, context={"source_text": source_text})
    fridge_pdf = build_fridge_sheet_pdf(
        plan,
        source_text,
        summary_id,
        review_attribution=review.review_attribution(review_record),
        review_flags=tuple(flags),
    )
    return _ready_patient_generation(
        record,
        "data:application/pdf;base64," + base64.b64encode(fridge_pdf).decode("ascii"),
    )


def _patient_account_rows() -> list[dict[str, Any]]:
    with _PATIENT_ACCOUNTS_LOCK:
        assigned_accounts = _read_patient_accounts()
    accounts = [dict(account) for account in _BASE_PATIENT_ACCOUNTS]
    for record in assigned_accounts:
        generation = _patient_generation(record)
        account = {
            "id": record["id"],
            "name": record["name"],
            "role": "patient",
            "dataId": record["dataId"],
            "language": record.get("language", "en"),
            "generation": generation,
        }
        if generation["status"] == "ready":
            account["diagnosis"] = record.get("diagnosis")
        if isinstance(record.get("age"), int):
            account["age"] = record["age"]
        accounts.append(account)
    return accounts


def _needle_pattern(needle: str) -> str:
    """Match a source sentence even when the render wrapped it across lines."""
    return r"\s+".join(re.escape(part) for part in needle.split())


def _mark_spans(
    text: str, tokens: Sequence[str], sentences: Sequence[str]
) -> list[tuple[int, int]]:
    """Character ranges in `text` that the checker could not trace to the source."""
    spans: list[tuple[int, int]] = []
    for token in tokens:
        if not token:
            continue
        if token[0].isdigit():
            pattern = rf"(?<!\d){re.escape(token)}(?!\d)"
        else:
            pattern = re.escape(token)
        spans.extend((match.start(), match.end()) for match in re.finditer(pattern, text))
    for sentence in sentences:
        pattern = _needle_pattern(sentence)
        if pattern:
            found = re.finditer(pattern, text, flags=re.IGNORECASE)
            spans.extend((match.start(), match.end()) for match in found)
    return spans


def _merge(spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def highlight(text: str, tokens: Sequence[str], sentences: Sequence[str]) -> str:
    """Escape `text` and wrap the untraceable parts in <mark> tags."""
    spans = _merge(_mark_spans(text, tokens, sentences))
    if not spans:
        return html.escape(text)
    pieces: list[str] = []
    position = 0
    for start, end in spans:
        pieces.append(html.escape(text[position:start]))
        pieces.append(f'<mark class="flag">{html.escape(text[start:end])}</mark>')
        position = end
    pieces.append(html.escape(text[position:]))
    return "".join(pieces)


def _panel(title: str, lang: str, text: str, report: FaithfulnessReport) -> Panel:
    safety = [segment.text for segment in report.unused_safety_segments]
    return Panel(
        title=title,
        lang=lang,
        body_html=highlight(text, report.unverified_tokens, safety),
        status=report.status,
        verified=report.verified,
        coverage=report.coverage_summary,
        unverified_tokens=list(report.unverified_tokens),
        unused_safety=safety,
        unused_segments=[
            f"{segment.id}: {segment.text}" for segment in report.unused_instruction_segments
        ],
        clinical_history_segments=[
            f"{segment.id}: {segment.text}" for segment in report.clinical_history_segments
        ],
    )


def _assigned_accounts_summary() -> list[dict[str, Any]]:
    """Summarize stored created patient accounts for authenticated clinician oversight."""
    with _PATIENT_ACCOUNTS_LOCK:
        try:
            records = _read_patient_accounts()
        except ValueError:
            return []
    items: list[dict[str, Any]] = []
    for record in records:
        patient_id = record.get("id")
        name = record.get("name")
        if not isinstance(patient_id, str) or not isinstance(name, str):
            continue
        generation = _patient_generation(record)
        revoked = record.get("revoked") is True
        if revoked:
            status = "revoked"
        elif generation.get("status") == "ready":
            status = "ready"
        else:
            status = "held"
        items.append(
            {
                "id": patient_id,
                "name": name,
                "diagnosis": record.get("diagnosis") or "",
                "status": status,
                "revoked": revoked,
                "assigned_at": record.get("assigned_at") or "",
                "flags": list(generation.get("flags") or []),
            }
        )
    return items


def _evaluate_plan_into_result(
    plan: CarePlan,
    source_text: str,
    *,
    summary_id: str,
    source_document: str,
    translate: bool,
    translations: dict[str, Any] | None,
    backend: str = "",
    original_plan: CarePlan | None = None,
    corrections: dict[str, dict[str, Any]] | None = None,
    history: list[dict[str, Any]] | None = None,
    existing_review_token: str = "",
    existing_assignment_token: str = "",
    existing_edit_token: str = "",
    assigned_patient: str = "",
) -> RunResult:
    english_text = render_english(plan, translations)
    english_report = check_faithfulness(plan, english_text, source_text)
    telugu_text = render_telugu(plan, translations)
    translation_reasons = translation_review_reasons(translations) if translate else ()
    telugu_report = check_faithfulness(
        plan,
        telugu_text,
        source_text,
        check_text_fields=False,
        translation_review_reasons=translation_reasons,
    )

    verified = english_report.verified and telugu_report.verified
    flags = list(
        dict.fromkeys(
            flag
            for report in (english_report, telugu_report)
            for flag in review.report_flags(report)
        )
    )
    panels = [
        _panel("English", "en", english_text, english_report),
        _panel("Telugu", "te", telugu_text, telugu_report),
    ]
    reasons = [f"{panel.title}: {panel.status}" for panel in panels if not panel.verified]
    if not translate:
        verified = False
        flag = "Telugu free text was not translated."
        flags.append(flag)
        reasons.append(
            "Telugu free text was not translated (box unchecked), so those lines are "
            "marked needs_translation_review."
        )
    if not verified and not flags:
        flags.append("Faithfulness check was not verified.")
    if verified:
        headline = (
            "Every number and safety sentence in both outputs traces back to the discharge summary."
        )
    else:
        headline = "At least one output contains text the checker could not trace to the source."

    try:
        review_record = review.authorize_export(
            summary_id,
            tuple(flags),
            review_path=review.REVIEW_LOG_PATH,
            pending_path=review.PENDING_REVIEW_PATH,
        )
    except review.HumanReviewRequired:
        review_record = None
    review_required = not verified and review_record is None
    fridge_data_uri = ""
    if not review_required:
        fridge_pdf = build_fridge_sheet_pdf(
            plan,
            source_text,
            summary_id,
            review_attribution=review.review_attribution(review_record),
            review_flags=tuple(flags),
        )
        fridge_data_uri = "data:application/pdf;base64," + base64.b64encode(fridge_pdf).decode(
            "ascii"
        )

    timetable = build_timetable(
        plan,
        source_text=source_text,
        fallback_start_date=date.today().isoformat(),
    )
    all_unverified = tuple(
        dict.fromkeys((*english_report.unverified_tokens, *telugu_report.unverified_tokens))
    )
    provenance_rows = build_plan_provenance(
        plan,
        source_text,
        summary_id=summary_id,
        source_document=source_document,
        original_plan=original_plan,
        corrections=corrections,
        timetable=timetable,
        unverified_tokens=all_unverified,
        telugu_translations=translations,
    )
    history_list = list(history or [])
    if not history_list:
        history_list.append(
            {
                "timestamp": datetime.now(timezone.utc)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z"),
                "action": "extracted",
                "clinician": "",
                "reviewer": "",
                "field_path": "care_plan",
                "previous_value": "",
                "new_value": f"Extracted {len(plan.medications)} medicine(s)",
                "note": "Initial grounded extraction",
            }
        )
    if review_record is not None and not any(
        entry.get("action") == "review_signed_off"
        and entry.get("timestamp") == review_record.timestamp
        for entry in history_list
    ):
        history_list.append(
            {
                "timestamp": review_record.timestamp,
                "action": "review_signed_off",
                "clinician": review_record.clinician or "",
                "reviewer": review_record.reviewer,
                "field_path": "review_gate",
                "previous_value": "held",
                "new_value": "released",
                "note": review_record.note,
            }
        )

    return RunResult(
        verdict="VERIFIED" if verified else "FLAGGED",
        headline=headline,
        verified=verified,
        reasons=reasons,
        panels=panels,
        internal_diagnostics=[w.text for w in plan.warnings if w.diagnostic],
        plan_json=plan.model_dump_json(indent=2),
        backend=backend,
        fridge_sheet_data_uri=fridge_data_uri,
        summary_id=summary_id,
        review_required=review_required,
        review_flags=flags,
        review_token=existing_review_token if review_required else "",
        reviewer=review_record.reviewer if review_record is not None else "",
        review_timestamp=review_record.timestamp if review_record is not None else "",
        review_note=review_record.note if review_record is not None else "",
        generated_at=datetime.now().strftime("%d %b %Y, %H:%M"),
        english_plan=english_text,
        telugu_plan=telugu_text,
        timetable=timetable,
        patient_name=_patient_name_from_text(source_text) or "",
        assignment_token=existing_assignment_token,
        assigned_patient=assigned_patient,
        edit_token=existing_edit_token,
        source_document=source_document,
        readability_en=assess_english_readability(english_text),
        readability_te=assess_telugu_readability(telugu_text),
        provenance=provenance_rows,
        correction_history=history_list,
    )


def run_pipeline(source_text: str, translate: bool = True) -> RunResult:
    """Run the same steps as `python -m medplain run --lang te [--translate]`."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)
    client = create_model_client()
    result = extract_care_plan(source_text, client=client)
    backend = client.last_attempt.label if client.last_attempt is not None else ""
    if isinstance(result, NeedsReview):
        return RunResult(
            verdict="NEEDS REVIEW",
            headline="The model output did not validate, so there is no care plan to check.",
            reasons=[
                "Extraction failed validation twice. The page shows the raw output "
                "instead of guessing at a plan."
            ],
            raw_model_output=result.raw_model_output,
            backend=backend,
        )

    translations = translate_plan_items(result, client=client) if translate else None
    summary_id = _summary_id_from_text(source_text)
    run_result = _evaluate_plan_into_result(
        result,
        source_text,
        summary_id=summary_id,
        source_document="Pasted discharge summary",
        translate=translate,
        translations=dict(translations) if translations is not None else None,
        backend=backend,
    )
    if run_result.review_required:
        token = secrets.token_urlsafe(24)
        run_result.review_token = token
        _PENDING_WEB_RUNS[token] = _PendingWebRun(
            run_result,
            result,
            source_text,
            translations=dict(translations) if translations is not None else None,
            history=list(run_result.correction_history),
            translate=translate,
        )
    return run_result


def _explain_failure(error: Exception) -> str:
    message = (str(error).strip() or error.__class__.__name__).rstrip(".")
    return (
        f"The run failed: {message}. Check that the model backend is reachable "
        "(GEMINI_API_KEYS, GROQ_API_KEY, and LLM_PROVIDER_ORDER) and try again."
    )


def _context(**overrides: object) -> dict[str, object]:
    context: dict[str, object] = {
        "result": None,
        "source_text": "",
        "error": "",
        "translate": True,
        "backend": "",
    }
    context.update(overrides)
    return context


def _clinician_name(request: Request) -> str | None:
    clinician = request.session.get("clinician_user")
    return clinician if isinstance(clinician, str) and clinician else None


def _dashboard_login_redirect(request: Request) -> RedirectResponse | None:
    if _clinician_name(request) is not None:
        return None
    return RedirectResponse("/clinician/login", status_code=303)


def _page(request: Request, context: dict[str, object], status_code: int = 200) -> HTMLResponse:
    page_context = dict(context)
    clinician = _clinician_name(request)
    if clinician is not None:
        csrf_token = request.session.get("csrf_token")
        if not isinstance(csrf_token, str) or not csrf_token:
            csrf_token = secrets.token_urlsafe(32)
            request.session["csrf_token"] = csrf_token
        page_context["clinician_name"] = clinician
        page_context["csrf_token"] = csrf_token
        page_context["assigned_accounts"] = _assigned_accounts_summary()
    else:
        page_context["clinician_name"] = ""
        page_context["csrf_token"] = ""
        page_context["assigned_accounts"] = []
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=page_context,
        status_code=status_code,
    )


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> Response:
    if _clinician_name(request) is None:
        return RedirectResponse("/clinician/login", status_code=303)
    return _page(request, _context())


def _login_page(
    request: Request,
    *,
    error: str = "",
    review_token: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="clinician_login.html",
        context={"error": error, "review_token": review_token},
        status_code=status_code,
    )


@app.get("/clinician/login", response_class=HTMLResponse)
def clinician_login_page(request: Request, review_token: str = "") -> HTMLResponse:
    if _clinician_name(request) is not None:
        pending = _PENDING_WEB_RUNS.get(review_token)
        if pending is not None:
            return _page(
                request,
                _context(result=pending.result, source_text=pending.source_text),
            )
        return RedirectResponse("/", status_code=303)
    return _login_page(request, review_token=review_token)


@app.post("/clinician/login", response_class=HTMLResponse)
async def clinician_login(request: Request) -> HTMLResponse:
    form = await request.form()
    username = form.get("username")
    password = form.get("password")
    review_token = form.get("review_token")
    token = review_token if isinstance(review_token, str) else ""
    expected_user = os.getenv("MEDPLAIN_CLINICIAN_USER", "clinician")
    expected_password = os.getenv("MEDPLAIN_CLINICIAN_PASSWORD", "medplain-demo")
    valid_user = isinstance(username, str) and hmac.compare_digest(username, expected_user)
    valid_password = isinstance(password, str) and hmac.compare_digest(
        password,
        expected_password,
    )
    if not valid_user or not valid_password:
        return _login_page(
            request,
            error="The clinician username or password is not correct.",
            review_token=token,
            status_code=401,
        )

    request.session.clear()
    request.session["clinician_user"] = expected_user
    request.session["csrf_token"] = secrets.token_urlsafe(32)
    pending = _PENDING_WEB_RUNS.get(token)
    if pending is not None:
        return _page(
            request,
            _context(result=pending.result, source_text=pending.source_text),
        )
    return RedirectResponse("/", status_code=303)


@app.post("/clinician/logout")
async def clinician_logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse("/clinician/login", status_code=303)


@app.post(
    "/api/plan",
    response_model=PlanResponse,
    response_model_exclude_none=True,
)
async def api_plan(payload: PlanRequest) -> PlanResponse:
    result = await run_in_threadpool(run_pipeline, payload.discharge_summary, True)
    if not result.verified:
        return PlanResponse(
            language=payload.language,
            diagnosis=payload.diagnosis,
            faithfulness_status="flagged",
            flag_reasons=result.review_flags or result.reasons or ["Plan could not be verified."],
        )
    return PlanResponse(
        language=payload.language,
        diagnosis=payload.diagnosis,
        faithfulness_status="verified",
        english_plan=result.english_plan,
        telugu_plan=result.telugu_plan,
        timetable=result.timetable,
        fridge_sheet=result.fridge_sheet_data_uri,
    )


@app.get(
    "/api/patients",
    response_model=PatientAccountsResponse,
    response_model_exclude_none=True,
)
def api_patients() -> PatientAccountsResponse:
    """Return patient login accounts and only plans cleared for patient use."""
    return PatientAccountsResponse(
        patients=[PatientAccountResponse.model_validate(row) for row in _patient_account_rows()]
    )


@app.post("/run", response_class=HTMLResponse)
async def run_form(request: Request) -> Response:
    redirect = _dashboard_login_redirect(request)
    if redirect is not None:
        return redirect
    form = await request.form()
    summary = form.get("summary")
    text = summary.strip() if isinstance(summary, str) else ""
    source_document = "Pasted discharge summary"
    upload = form.get("upload")
    if isinstance(upload, UploadFile) and upload.filename:
        data = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            message = f"That file is bigger than {MAX_UPLOAD_BYTES // 1000} KB. Paste the text."
            return _page(request, _context(source_text=text, error=message), status_code=400)
        file_text = data.decode("utf-8", errors="replace").strip()
        if file_text:
            text = file_text
            source_document = f"Uploaded file: {Path(upload.filename).name}"
    if not text:
        message = "Paste a discharge summary or choose a .txt file first."
        return _page(request, _context(error=message), status_code=400)

    use_translation = form.get("translate") is not None
    try:
        result = await run_in_threadpool(run_pipeline, text, use_translation)
        result.summary_id = result.summary_id or _summary_id_from_text(text)
        result.patient_name = _patient_name_from_text(text) or ""
        result.source_document = source_document
        if result.english_plan and result.readability_en is None:
            result.readability_en = assess_english_readability(result.english_plan)
        if result.telugu_plan and result.readability_te is None:
            result.readability_te = assess_telugu_readability(result.telugu_plan)
        if result.plan_json:
            plan = CarePlan.model_validate_json(
                result.plan_json,
                context={"source_text": text},
            )
            result.internal_diagnostics = [
                warning.text for warning in plan.warnings if warning.diagnostic
            ]
            if not result.provenance:
                result.provenance = build_plan_provenance(
                    plan,
                    text,
                    summary_id=result.summary_id,
                    source_document=source_document,
                    timetable=result.timetable,
                )
            existing_pending = (
                _PENDING_WEB_RUNS.get(result.review_token)
                if result.review_token
                else None
            )
            assign_token = secrets.token_urlsafe(24)
            edit_token = secrets.token_urlsafe(24)
            result.assignment_token = assign_token
            result.edit_token = edit_token
            pending = existing_pending or _PendingWebRun(
                result,
                plan,
                text,
                source_document=source_document,
                history=list(result.correction_history),
                translate=use_translation,
            )
            pending.source_document = source_document
            pending.plan = plan
            if pending.original_plan is None:
                pending.original_plan = plan
            _ASSIGNABLE_WEB_RUNS[assign_token] = pending
            _EDITABLE_WEB_RUNS[edit_token] = pending
            if result.review_token:
                _PENDING_WEB_RUNS[result.review_token] = pending
    except Exception as error:  # show the failure instead of an empty 500 page
        return _page(
            request,
            _context(source_text=text, error=_explain_failure(error)),
            status_code=500,
        )
    return _page(request, _context(result=result, source_text=text, translate=use_translation))


@app.post("/assign", response_class=HTMLResponse)
async def assign_patient(request: Request) -> Response:
    redirect = _dashboard_login_redirect(request)
    if redirect is not None:
        return redirect
    form = await request.form()
    token = form.get("assignment_token")
    pending = _ASSIGNABLE_WEB_RUNS.get(token) if isinstance(token, str) else None
    if pending is None:
        return _page(
            request,
            _context(error="This generated plan is no longer available to assign."),
            status_code=400,
        )

    patient_name = form.get("patient_name")
    name = patient_name.strip() if isinstance(patient_name, str) else ""
    if not name or len(name) > 200:
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error="Enter a patient name of 1 to 200 characters.",
            ),
            status_code=400,
        )

    try:
        with _PATIENT_ACCOUNTS_LOCK:
            records = _read_patient_accounts()
            patient_id = f"patient-created-{uuid.uuid4().hex}"
            while any(record.get("id") == patient_id for record in records):
                patient_id = f"patient-created-{uuid.uuid4().hex}"
            account = {
                "id": patient_id,
                "name": name,
                "dataId": patient_id,
                "language": "en",
                "diagnosis": pending.plan.diagnosis_summary.text,
                "summary_id": pending.result.summary_id,
                "verified": pending.result.verified,
                "revoked": False,
                "assigned_at": datetime.now(timezone.utc)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z"),
                "review_flags": list(pending.result.review_flags),
                "plan_json": pending.plan.model_dump_json(),
                "original_plan_json": (pending.original_plan or pending.plan).model_dump_json(),
                "correction_history": list(pending.history or pending.result.correction_history),
                "source_document": pending.source_document,
                "source_text": pending.source_text,
                "english_plan": pending.result.english_plan,
                "telugu_plan": pending.result.telugu_plan,
                "timetable": pending.result.timetable,
                "fridge_sheet": pending.result.fridge_sheet_data_uri,
            }
            records.append(account)
            _write_patient_accounts(records)
            pending.assigned_patient_id = patient_id
    except (OSError, ValueError, KeyError) as error:
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error=f"Could not assign this plan: {error}",
            ),
            status_code=500,
        )

    pending.result.assigned_patient = name
    _ASSIGNABLE_WEB_RUNS.pop(token, None)
    return _page(
        request,
        _context(result=pending.result, source_text=pending.source_text, translate=True),
    )


@app.post("/review", response_class=HTMLResponse)
async def submit_review(request: Request) -> HTMLResponse:
    clinician = _clinician_name(request)
    if clinician is None:
        raise HTTPException(status_code=401, detail="Clinician login is required.")
    form = await request.form()
    csrf_token = form.get("csrf_token")
    expected_csrf_token = request.session.get("csrf_token")
    if (
        not isinstance(csrf_token, str)
        or not isinstance(expected_csrf_token, str)
        or not hmac.compare_digest(csrf_token, expected_csrf_token)
    ):
        raise HTTPException(status_code=403, detail="CSRF token is invalid.")
    token = form.get("review_token")
    pending = _PENDING_WEB_RUNS.get(token) if isinstance(token, str) else None
    if pending is None:
        return _page(
            request,
            _context(error="This flagged plan is no longer available for review."),
            status_code=400,
        )
    reviewer = form.get("reviewer")
    raw_note = form.get("review_note") if "review_note" in form else form.get("note")
    if not isinstance(reviewer, str) or not isinstance(raw_note, str):
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error="Enter a reviewer name and review note.",
            ),
            status_code=400,
        )
    if len(raw_note) > 2000:
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error="Review note must be 2000 characters or fewer.",
            ),
            status_code=400,
        )
    note = raw_note
    try:
        record = review.append_review_record(
            pending.result.summary_id,
            reviewer,
            note,
            review_path=review.REVIEW_LOG_PATH,
            pending_path=review.PENDING_REVIEW_PATH,
            flagged=tuple(pending.result.review_flags),
            clinician=clinician,
        )
        fridge_pdf = build_fridge_sheet_pdf(
            pending.plan,
            pending.source_text,
            pending.result.summary_id,
            review_attribution=review.review_attribution(record),
            review_flags=tuple(pending.result.review_flags),
        )
    except (OSError, RuntimeError, ValueError) as error:
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error=f"Could not approve export: {error}",
            ),
            status_code=400,
        )

    pending.result.review_required = False
    pending.result.reviewer = record.reviewer
    pending.result.review_timestamp = record.timestamp
    pending.result.review_note = note.strip()
    pending.result.fridge_sheet_data_uri = "data:application/pdf;base64," + base64.b64encode(
        fridge_pdf
    ).decode("ascii")
    review_event = {
        "timestamp": record.timestamp,
        "action": "review_signed_off",
        "clinician": clinician,
        "reviewer": record.reviewer,
        "field_path": "review_gate",
        "previous_value": "held",
        "new_value": "released",
        "note": note.strip(),
    }
    pending.history.append(review_event)
    pending.result.correction_history = list(pending.history)
    _PENDING_WEB_RUNS.pop(token, None)
    return _page(
        request,
        _context(
            result=pending.result,
            source_text=pending.source_text,
            translate=True,
        ),
    )


def _require_clinician_and_csrf(request: Request, csrf_token: Any) -> str:
    clinician = _clinician_name(request)
    if clinician is None:
        raise HTTPException(status_code=401, detail="Clinician login is required.")
    expected_csrf_token = request.session.get("csrf_token")
    if (
        not isinstance(csrf_token, str)
        or not isinstance(expected_csrf_token, str)
        or not hmac.compare_digest(csrf_token, expected_csrf_token)
    ):
        raise HTTPException(status_code=403, detail="CSRF token is invalid.")
    return clinician


@app.post("/correct", response_class=HTMLResponse)
async def submit_correction(request: Request) -> HTMLResponse:
    form = await request.form()
    clinician = _require_clinician_and_csrf(request, form.get("csrf_token"))
    edit_token = form.get("edit_token")
    pending = _EDITABLE_WEB_RUNS.get(edit_token) if isinstance(edit_token, str) else None
    if pending is None:
        return _page(
            request,
            _context(error="This generated plan is no longer available to edit."),
            status_code=400,
        )

    field_path = form.get("field_path")
    corrected_value = form.get("corrected_value")
    note = form.get("correction_note")
    reviewer = form.get("reviewer")
    reviewer_name = (
        reviewer.strip() if isinstance(reviewer, str) and reviewer.strip() else clinician
    )
    note_text = note.strip() if isinstance(note, str) else ""
    if not isinstance(field_path, str) or not isinstance(corrected_value, str) or not note_text:
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error="Enter a field value and clinician correction note.",
            ),
            status_code=400,
        )

    try:
        if pending.original_plan is None:
            pending.original_plan = pending.plan
        updated_plan, previous_value = apply_plan_correction(
            pending.plan,
            pending.source_text,
            field_path,
            corrected_value,
        )
    except ValueError as error:
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error=f"Could not apply correction: {error}",
            ),
            status_code=400,
        )

    timestamp = (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    pending.plan = updated_plan
    pending.corrections[field_path] = {
        "extracted_value": previous_value,
        "corrected_value": corrected_value.strip(),
        "reviewer": reviewer_name,
        "clinician": clinician,
        "timestamp": timestamp,
        "note": note_text,
    }
    pending.history.append(
        {
            "timestamp": timestamp,
            "action": "manual_correction",
            "clinician": clinician,
            "reviewer": reviewer_name,
            "field_path": field_path,
            "previous_value": previous_value or "Not specified",
            "new_value": corrected_value.strip() or "Cleared",
            "note": note_text,
        }
    )

    translations = dict(pending.translations) if pending.translations is not None else None
    if pending.translate:
        try:
            client = create_model_client()
            retranslated = await run_in_threadpool(
                translate_plan_items,
                updated_plan,
                client=client,
            )
            translations = dict(retranslated)
        except Exception:
            # Keep deterministic fallback without fabricating translations if offline.
            pass
    pending.translations = translations

    old_review_token = pending.result.review_token
    review_token = old_review_token or secrets.token_urlsafe(24)
    updated_result = _evaluate_plan_into_result(
        updated_plan,
        pending.source_text,
        summary_id=pending.result.summary_id or _summary_id_from_text(pending.source_text),
        source_document=pending.source_document,
        translate=pending.translate,
        translations=translations,
        backend=pending.result.backend,
        original_plan=pending.original_plan,
        corrections=pending.corrections,
        history=pending.history,
        existing_review_token=review_token,
        existing_assignment_token=pending.result.assignment_token,
        existing_edit_token=edit_token,
        assigned_patient=pending.result.assigned_patient,
    )
    pending.result = updated_result
    if updated_result.review_required:
        _PENDING_WEB_RUNS[review_token] = pending
    elif old_review_token:
        _PENDING_WEB_RUNS.pop(old_review_token, None)

    if pending.assigned_patient_id:
        with _PATIENT_ACCOUNTS_LOCK:
            records = _read_patient_accounts()
            for record in records:
                if record.get("id") == pending.assigned_patient_id:
                    record["diagnosis"] = updated_plan.diagnosis_summary.text
                    record["verified"] = updated_result.verified
                    record["review_flags"] = list(updated_result.review_flags)
                    record["plan_json"] = updated_plan.model_dump_json()
                    record["correction_history"] = list(pending.history)
                    record["english_plan"] = updated_result.english_plan
                    record["telugu_plan"] = updated_result.telugu_plan
                    record["timetable"] = updated_result.timetable
                    record["fridge_sheet"] = updated_result.fridge_sheet_data_uri
                    break
            _write_patient_accounts(records)

    return _page(
        request,
        _context(
            result=updated_result,
            source_text=pending.source_text,
            translate=pending.translate,
        ),
    )


@app.post("/patients/{patient_id}/revoke", response_class=HTMLResponse)
async def revoke_patient_plan(patient_id: str, request: Request) -> Response:
    form = await request.form()
    clinician = _require_clinician_and_csrf(request, form.get("csrf_token"))
    raw_reason = form.get("reason")
    reason = (
        raw_reason.strip()
        if isinstance(raw_reason, str) and raw_reason.strip()
        else "Held or revoked by clinician for further review."
    )
    timestamp = (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    with _PATIENT_ACCOUNTS_LOCK:
        records = _read_patient_accounts()
        found = False
        for record in records:
            if record.get("id") == patient_id:
                found = True
                record["revoked"] = True
                record["revoke_reasons"] = [reason]
                history = list(record.get("correction_history") or [])
                history.append(
                    {
                        "timestamp": timestamp,
                        "action": "revoked",
                        "clinician": clinician,
                        "reviewer": clinician,
                        "field_path": "release_status",
                        "previous_value": "released",
                        "new_value": "revoked",
                        "note": reason,
                    }
                )
                record["correction_history"] = history
                break
        if not found:
            raise HTTPException(status_code=404, detail="Patient account not found.")
        _write_patient_accounts(records)
    return _page(request, _context())


@app.post("/patients/{patient_id}/restore", response_class=HTMLResponse)
async def restore_patient_plan(patient_id: str, request: Request) -> Response:
    form = await request.form()
    clinician = _require_clinician_and_csrf(request, form.get("csrf_token"))
    timestamp = (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )
    with _PATIENT_ACCOUNTS_LOCK:
        records = _read_patient_accounts()
        found = False
        for record in records:
            if record.get("id") == patient_id:
                found = True
                record["revoked"] = False
                record.pop("revoke_reasons", None)
                history = list(record.get("correction_history") or [])
                history.append(
                    {
                        "timestamp": timestamp,
                        "action": "restored",
                        "clinician": clinician,
                        "reviewer": clinician,
                        "field_path": "release_status",
                        "previous_value": "revoked",
                        "new_value": "active_gate",
                        "note": (
                            "Clinician cleared manual revocation; subject to "
                            "verification/review gate."
                        ),
                    }
                )
                record["correction_history"] = history
                break
        if not found:
            raise HTTPException(status_code=404, detail="Patient account not found.")
        _write_patient_accounts(records)
    return _page(request, _context())


def run() -> None:
    """Start the HTTP server on all interfaces for same-network clients."""
    import uvicorn

    uvicorn.run("medplain.web:app", host="0.0.0.0", port=8000)
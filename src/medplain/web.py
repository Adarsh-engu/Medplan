"""Minimal web UI for medplain.

Paste or upload a discharge summary, then read the English and Telugu care plan
side by side with the faithfulness verdict. Start it with:

    python -m uvicorn medplain.web:app --host 0.0.0.0 --port 8000

The steps mirror `src/medplain/cli.py` (extract, translate, render, check), so
the page and the command line cannot drift apart.
"""

from __future__ import annotations

import base64
import html
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Sequence

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.requests import Request

from medplain import review
from medplain.check import FaithfulnessReport, check_faithfulness
from medplain.fridge_sheet import build_fridge_sheet_pdf, build_timetable, summary_id_from_text
from medplain.model import create_model_client
from medplain.planner import NeedsReview, extract_care_plan
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.schema import CarePlan
from medplain.translate_te import translate_plan_items, translation_review_reasons

MAX_UPLOAD_BYTES = 200_000
PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
app = FastAPI(title="medplain")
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
    medicine: str
    dose: str
    frequency: str
    duration: str
    slots: TimetableSlots | None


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


@dataclass
class _PendingWebRun:
    result: RunResult
    plan: CarePlan
    source_text: str


_PENDING_WEB_RUNS: dict[str, _PendingWebRun] = {}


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
    english_text = render_english(result, translations)
    english_report = check_faithfulness(result, english_text, source_text)
    telugu_text = render_telugu(result, translations)
    translation_reasons = translation_review_reasons(translations) if translate else ()
    telugu_report = check_faithfulness(
        result,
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
    summary_id = summary_id_from_text(source_text)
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
            result,
            source_text,
            summary_id,
            review_attribution=review.review_attribution(review_record),
            review_flags=tuple(flags),
        )
        fridge_data_uri = "data:application/pdf;base64," + base64.b64encode(fridge_pdf).decode(
            "ascii"
        )
    run_result = RunResult(
        verdict="VERIFIED" if verified else "FLAGGED",
        headline=headline,
        verified=verified,
        reasons=reasons,
        panels=panels,
        plan_json=result.model_dump_json(indent=2),
        backend=backend,
        fridge_sheet_data_uri=fridge_data_uri,
        summary_id=summary_id,
        review_required=review_required,
        review_flags=flags,
        reviewer=review_record.reviewer if review_record is not None else "",
        review_timestamp=review_record.timestamp if review_record is not None else "",
        generated_at=datetime.now().strftime("%d %b %Y, %H:%M"),
        english_plan=english_text,
        telugu_plan=telugu_text,
        timetable=build_timetable(result),
    )
    if review_required:
        token = secrets.token_urlsafe(24)
        run_result.review_token = token
        _PENDING_WEB_RUNS[token] = _PendingWebRun(run_result, result, source_text)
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


def _page(request: Request, context: dict[str, object], status_code: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=context,
        status_code=status_code,
    )


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return _page(request, _context())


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


@app.post("/run", response_class=HTMLResponse)
async def run_form(request: Request) -> HTMLResponse:
    form = await request.form()
    summary = form.get("summary")
    text = summary.strip() if isinstance(summary, str) else ""
    upload = form.get("upload")
    if isinstance(upload, UploadFile) and upload.filename:
        data = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            message = f"That file is bigger than {MAX_UPLOAD_BYTES // 1000} KB. Paste the text."
            return _page(request, _context(source_text=text, error=message), status_code=400)
        file_text = data.decode("utf-8", errors="replace").strip()
        if file_text:
            text = file_text
    if not text:
        message = "Paste a discharge summary or choose a .txt file first."
        return _page(request, _context(error=message), status_code=400)

    use_translation = form.get("translate") is not None
    try:
        result = await run_in_threadpool(run_pipeline, text, use_translation)
    except Exception as error:  # show the failure instead of an empty 500 page
        return _page(
            request,
            _context(source_text=text, error=_explain_failure(error)),
            status_code=500,
        )
    return _page(request, _context(result=result, source_text=text, translate=use_translation))


@app.post("/review", response_class=HTMLResponse)
async def submit_review(request: Request) -> HTMLResponse:
    form = await request.form()
    token = form.get("review_token")
    pending = _PENDING_WEB_RUNS.get(token) if isinstance(token, str) else None
    if pending is None:
        return _page(
            request,
            _context(error="This flagged plan is no longer available for review."),
            status_code=400,
        )
    reviewer = form.get("reviewer")
    note = form.get("note")
    if not isinstance(reviewer, str) or not isinstance(note, str):
        return _page(
            request,
            _context(
                result=pending.result,
                source_text=pending.source_text,
                error="Enter a reviewer name and review note.",
            ),
            status_code=400,
        )
    try:
        record = review.append_review_record(
            pending.result.summary_id,
            reviewer,
            note,
            review_path=review.REVIEW_LOG_PATH,
            pending_path=review.PENDING_REVIEW_PATH,
            flagged=tuple(pending.result.review_flags),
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
    _PENDING_WEB_RUNS.pop(token, None)
    return _page(
        request,
        _context(
            result=pending.result,
            source_text=pending.source_text,
            translate=True,
        ),
    )


def run() -> None:
    """Start the HTTP server on all interfaces for same-network clients."""
    import uvicorn

    uvicorn.run("medplain.web:app", host="0.0.0.0", port=8000)

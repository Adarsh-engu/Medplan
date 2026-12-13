"""Minimal FastAPI interface for extracting and reviewing care plans."""

import html
import re
from pathlib import Path
from typing import Any

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.concurrency import run_in_threadpool

from medplain.check import FaithfulnessReport, check_faithfulness
from medplain.model import create_model_client
from medplain.planner import NeedsReview, extract_care_plan
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.translate_te import (
    translate_plan_items,
    translation_review_reasons,
)

app = FastAPI(title="medplain")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
_NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*")


def _highlight_unverified_numbers(
    rendered: str,
    report: FaithfulnessReport,
) -> Markup:
    """Escape rendered output and highlight numbers identified as unverified."""
    numbers = {
        number
        for token in report.unverified_tokens
        for number in _NUMBER.findall(token)
    }
    escaped = html.escape(rendered)
    if not numbers:
        return Markup(escaped)

    pattern = re.compile(
        "|".join(re.escape(number) for number in sorted(numbers, key=len, reverse=True))
    )
    highlighted = pattern.sub(
        lambda match: f'<mark class="unverified">{match.group(0)}</mark>',
        escaped,
    )
    return Markup(highlighted)


def _run_pipeline(source_text: str) -> dict[str, Any]:
    """Run the same extraction, translation, rendering, and checks as the CLI."""
    project_root = Path(__file__).resolve().parents[2]
    load_dotenv(dotenv_path=project_root / ".env", override=False)
    client = create_model_client()
    plan = extract_care_plan(source_text, client=client)
    if isinstance(plan, NeedsReview):
        return {
            "needs_review": True,
            "raw_model_output": plan.raw_model_output,
            "verdict": "FLAGGED",
        }

    translations = translate_plan_items(plan, client=client)
    english_text = render_english(plan, translations)
    english_report = check_faithfulness(plan, english_text, source_text)
    telugu_text = render_telugu(plan, translations)
    telugu_report = check_faithfulness(
        plan,
        telugu_text,
        source_text,
        check_text_fields=False,
        translation_review_reasons=translation_review_reasons(translations),
    )
    verified = english_report.verified and telugu_report.verified
    needs_review = english_report.needs_review or telugu_report.needs_review

    return {
        "needs_review": False,
        "plan_json": plan.model_dump_json(indent=2),
        "english_html": _highlight_unverified_numbers(english_text, english_report),
        "telugu_html": _highlight_unverified_numbers(telugu_text, telugu_report),
        "english_coverage": english_report.coverage_summary,
        "telugu_coverage": telugu_report.coverage_summary,
        "telugu_status": "NEEDS REVIEW" if telugu_report.needs_review else telugu_report.status,
        "telugu_why": "; ".join(telugu_report.translation_review_reasons),
        "verdict": (
            "NEEDS REVIEW"
            if needs_review
            else "VERIFIED"
            if verified
            else "FLAGGED"
        ),
        "source_text": source_text,
    }


def _page(
    request: Request,
    *,
    source_text: str = "",
    result: dict[str, Any] | None = None,
    error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "source_text": source_text,
            "result": result,
            "error": error,
        },
        status_code=status_code,
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return _page(request)


@app.post("/", response_class=HTMLResponse)
async def process_summary(
    request: Request,
    summary_text: str = Form(default=""),
    summary_file: UploadFile | None = File(default=None),
) -> Response:
    source_text = summary_text
    if summary_file is not None and summary_file.filename:
        if Path(summary_file.filename).suffix.casefold() != ".txt":
            return PlainTextResponse("Please upload a .txt file.", status_code=400)
        try:
            source_text = (await summary_file.read()).decode("utf-8-sig")
        except UnicodeDecodeError:
            return PlainTextResponse(
                "The uploaded file must be UTF-8 encoded text.",
                status_code=400,
            )

    if not source_text.strip():
        return PlainTextResponse(
            "Paste a discharge summary or upload a non-empty .txt file.",
            status_code=400,
        )

    try:
        result = await run_in_threadpool(_run_pipeline, source_text)
    except Exception as error:
        return _page(
            request,
            source_text=source_text,
            error=f"Processing failed: {error}",
            status_code=500,
        )

    return _page(request, source_text=source_text, result=result)


def run() -> None:
    """Start the local web application."""
    uvicorn.run("medplain.web:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    run()

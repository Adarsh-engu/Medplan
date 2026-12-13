"""Command-line entry point for care-plan extraction and verification."""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from medplain.check import FaithfulnessReport, check_faithfulness
from medplain.model import ModelUnavailableError, create_model_client
from medplain.planner import NeedsReview, extract_care_plan
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.translate_te import (
    translate_plan_items,
    translation_review_reasons,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(prog="medplain")
    commands = parser.add_subparsers(dest="command", required=True)
    run_command = commands.add_parser("run", help="extract and verify a discharge summary")
    run_command.add_argument("summary", type=Path, help="path to a discharge summary text file")
    run_command.add_argument("--lang", choices=["en", "te"], default="en")
    run_command.add_argument("--translate", action="store_true")
    run_command.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    if args.translate and args.lang != "te":
        parser.error("--translate requires --lang te")

    source_text = args.summary.read_text(encoding="utf-8")
    client = create_model_client()
    try:
        if args.debug:
            result = extract_care_plan(
                source_text,
                client=client,
                raw_output_callback=_print_raw_ollama_string,
            )
        else:
            result = extract_care_plan(source_text, client=client)
    except ModelUnavailableError as error:
        print(str(error), file=sys.stderr)
        return 1
    model_attempt = client.last_attempt
    model_label = model_attempt.label if model_attempt is not None else None
    if model_label is not None:
        print(f"model: {model_label}")
    print("JSON plan")
    if isinstance(result, NeedsReview):
        print("(unavailable: planner output needs review)")
        print("Raw model output")
        print(result.raw_model_output)
        print("\nEnglish render")
        print("(unavailable: no validated care plan)")
        print("FLAGGED (needs review; no validated plan to check)")
        print("Translation model calls: 0; cache hits: 0")
        return 1

    plan_data = result.model_dump()
    plan_data["model"] = model_label
    print(json.dumps(plan_data, ensure_ascii=False, indent=2))
    try:
        translations = (
            translate_plan_items(result, client=client)
            if args.lang == "te"
            else None
        )
    except ModelUnavailableError as error:
        print(str(error), file=sys.stderr)
        return 1
    english_render = render_english(result, translations)
    english_report = check_faithfulness(result, english_render, source_text)
    print("\nEnglish render")
    print(english_render)
    _print_report(english_report)

    reports_verified = english_report.verified
    if args.lang == "te":
        telugu_render = render_telugu(result, translations)
        telugu_report = check_faithfulness(
            result,
            telugu_render,
            source_text,
            check_text_fields=False,
            translation_review_reasons=translation_review_reasons(translations),
        )
        print("\nTelugu render")
        print(telugu_render)
        _print_report(telugu_report)
        reports_verified = reports_verified and telugu_report.verified

    print(
        "Translation model calls: "
        f"{getattr(translations, 'model_calls', 0)}; "
        f"cache hits: {getattr(translations, 'cache_hits', 0)}"
    )
    return 0 if reports_verified else 1


def _print_report(report: FaithfulnessReport) -> None:
    print(report.coverage_summary)
    print("Unused segments:")
    if report.unused_segments:
        for segment in report.unused_segments:
            print(f"{segment.id}: {segment.text}")
    else:
        print("(none)")
    print(report.status)
    if report.translation_review_reasons:
        print("Why: " + "; ".join(report.translation_review_reasons))


def _print_raw_ollama_string(raw_output: str) -> None:
    sys.stdout.write("RAW OLLAMA STRING\n")
    sys.stdout.write(raw_output)
    if not raw_output.endswith("\n"):
        sys.stdout.write("\n")

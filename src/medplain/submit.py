"""Export and validate organiser JSONL submissions."""

import json
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from medplain.model import create_model_client
from medplain.organizer_data import load_summary, load_summary_ids
from medplain.planner import NeedsReview, extract_care_plan
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.schema import CarePlan, Medication
from medplain.translate_te import translate_plan_items

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DATE_CANDIDATE = re.compile(
    r"\b(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|"
    r"\d{1,2}-[A-Za-z]{3}-\d{2,4})\b"
)
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d-%b-%y",
    "%d-%b-%Y",
)
_DOCTOR_NAME = re.compile(r"\bDr\.?\s+[A-Z][A-Za-z'.-]*")
_ACTIVITY_OR_INSTRUCTIONS = re.compile(
    r"^\s*(?P<label>ACTIVITY\s+AND\s+LIMITATIONS|DISCHARGE\s+INSTRUCTIONS)"
    r"\s*[:,-]",
    re.IGNORECASE | re.MULTILINE,
)
_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*|\d+(?:\.\d+)?")
_VOWEL_GROUP = re.compile(r"[aeiouy]+", re.IGNORECASE)

_TOP_LEVEL_KEYS = {
    "summary_id",
    "care_plan",
    "plain_text_en",
    "translation",
    "readability",
}
_CARE_PLAN_KEYS = {
    "medicines",
    "stop_medicines",
    "warning_signs",
    "diet",
    "activity",
    "follow_ups",
    "wound_care",
    "other_advice",
    "continue_previous_medications",
}
_MEDICINE_KEYS = {
    "name",
    "dose",
    "frequency",
    "timing",
    "duration",
    "how_to_take_plain",
}
_FOLLOW_UP_KEYS = {"date", "with_whom", "purpose", "bring"}
_LARGE_STRING_PATHS = {
    ("plain_text_en",),
    ("translation", "text"),
}
_LARGE_CARE_PLAN_FIELDS = {"warning_signs", "diet", "activity"}
_LARGE_STRING_LIMIT = 100_000
_DEFAULT_STRING_LIMIT = 300


def _date_as_iso(value: str) -> str:
    for candidate in _DATE_CANDIDATE.findall(value):
        for date_format in _DATE_FORMATS:
            try:
                return datetime.strptime(candidate, date_format).date().isoformat()
            except ValueError:
                continue
    return ""


def _instruction_category(source_text: str, quote: str) -> str:
    quote_start = source_text.find(quote)
    if quote_start < 0:
        return "other_advice"
    last_label = None
    for match in _ACTIVITY_OR_INSTRUCTIONS.finditer(source_text, 0, quote_start):
        last_label = match.group("label").casefold()
    return "activity" if last_label and last_label.startswith("activity") else "other_advice"


def _medication_how_to_take(medication: Medication) -> str:
    parts = ["Take"]
    if medication.dose:
        parts.append(medication.dose)
    route = (medication.route or "").casefold()
    route_text = {
        "po": "by mouth",
        "oral": "by mouth",
        "iv": "into a vein",
        "intravenously": "into a vein",
        "im": "into a muscle",
        "intramuscularly": "into a muscle",
        "subcu": "under the skin",
        "subcutaneously": "under the skin",
    }.get(route, medication.route)
    if route_text:
        parts.append(route_text)
    if medication.frequency:
        parts.append(medication.frequency)
    if medication.with_food is True:
        parts.append("with food")
    elif medication.with_food is False:
        parts.append("without food")
    duration = medication.duration_text
    if not duration and medication.duration_days is not None:
        duration = f"{medication.duration_days} days"
    if duration:
        duration = duration.strip()
        if duration.casefold().startswith("x "):
            duration = duration[2:].strip()
        if not duration.casefold().startswith("for "):
            duration = f"for {duration}"
        parts.append(duration)
    if len(parts) == 1:
        return medication.name
    return " ".join(parts).rstrip(".") + "."


def _flesch_kincaid_grade(text: str) -> float:
    words = [word for word in _WORD.findall(text) if any(char.isalpha() for char in word)]
    if not words:
        return 0.0
    sentence_count = max(1, len(re.findall(r"[.!?]+", text)))
    syllables = sum(_syllable_count(word) for word in words)
    grade = (
        0.39 * len(words) / sentence_count
        + 11.8 * syllables / len(words)
        - 15.59
    )
    return round(grade, 2)


def _syllable_count(word: str) -> int:
    normalized = re.sub(r"[^a-z]", "", word.casefold())
    if not normalized:
        return 0
    count = len(_VOWEL_GROUP.findall(normalized))
    if normalized.endswith("e") and not normalized.endswith(("le", "ye")) and count > 1:
        count -= 1
    if normalized.endswith("le") and len(normalized) > 2 and normalized[-3] not in "aeiouy":
        count += 1
    return max(1, count)


def _prediction_object(
    summary_id: str,
    source_text: str,
    plan: CarePlan,
    plain_text_en: str,
    translation_text: str,
) -> dict[str, Any]:
    medicines = []
    for medication in plan.medications:
        duration = medication.duration_text or (
            f"{medication.duration_days} days"
            if medication.duration_days is not None
            else ""
        )
        medicines.append(
            {
                "name": medication.name,
                "dose": medication.dose or "",
                "frequency": medication.frequency or "",
                "timing": (
                    "with food"
                    if medication.with_food is True
                    else "without food"
                    if medication.with_food is False
                    else ""
                ),
                "duration": duration,
                "how_to_take_plain": _medication_how_to_take(medication),
            }
        )

    activity: list[str] = []
    other_advice: list[str] = []
    for item in [
        *plan.other_advice,
        *plan.lifestyle_advice,
        *plan.condition_on_discharge,
    ]:
        if item.text not in other_advice:
            other_advice.append(item.text)
    for instruction in plan.instructions:
        destination = _instruction_category(source_text, instruction.source_quote)
        if destination == "activity":
            activity.append(instruction.text)
        elif instruction.text not in other_advice:
            other_advice.append(instruction.text)

    follow_ups = []
    for item in plan.follow_ups:
        date_source = " ".join(part for part in (item.when or "", item.instruction) if part)
        follow_ups.append(
            {
                "date": _date_as_iso(date_source),
                "with_whom": (
                    _DOCTOR_NAME.search(item.instruction).group(0)
                    if _DOCTOR_NAME.search(item.instruction)
                    else ""
                ),
                "purpose": item.instruction,
                "bring": item.bring,
            }
        )

    return {
        "summary_id": summary_id,
        "care_plan": {
            "medicines": medicines,
            "stop_medicines": [item.text for item in plan.stop_medicines],
            "warning_signs": [
                warning.text for warning in plan.warnings if not warning.diagnostic
            ],
            "diet": [item.text for item in plan.diet],
            "activity": activity,
            "follow_ups": follow_ups,
            "wound_care": [item.text for item in plan.wound_care],
            "other_advice": other_advice,
            "continue_previous_medications": plan.continue_previous_medications,
        },
        "plain_text_en": plain_text_en,
        "translation": {"language_code": "te", "text": translation_text},
        "readability": {
            "metric": "flesch_kincaid_grade",
            "score": _flesch_kincaid_grade(plain_text_en),
        },
    }


def _minimal_prediction(summary_id: str) -> dict[str, Any]:
    return {
        "summary_id": summary_id,
        "care_plan": {
            "medicines": [],
            "stop_medicines": [],
            "warning_signs": [],
            "diet": [],
            "activity": [],
            "follow_ups": [],
            "wound_care": [],
            "other_advice": [],
            "continue_previous_medications": False,
        },
        "plain_text_en": "",
        "translation": {"language_code": "te", "text": ""},
        "readability": {"metric": "flesch_kincaid_grade", "score": 0.0},
    }


def _required_key_errors(value: Any, required: set[str], path: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{path} must be an object"]
    missing = sorted(required.difference(value))
    return [f"{path} is missing required key {key!r}" for key in missing]


def _string_limit(path: tuple[str, ...]) -> int:
    if path in _LARGE_STRING_PATHS or (
        path and path[-1] == "how_to_take_plain"
    ):
        return _LARGE_STRING_LIMIT
    if (
        len(path) >= 3
        and path[0] == "care_plan"
        and path[1] in _LARGE_CARE_PLAN_FIELDS
    ):
        return _LARGE_STRING_LIMIT
    return _DEFAULT_STRING_LIMIT


def _string_length_errors(value: Any, path: tuple[str, ...] = ()) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            errors.extend(_string_length_errors(child, (*path, str(key))))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_string_length_errors(child, (*path, str(index))))
    elif isinstance(value, str):
        limit = _string_limit(path)
        if len(value) > limit:
            errors.append(f"{'.'.join(path)} exceeds {limit} characters")
    return errors


def _prediction_errors(prediction: Any, expected_id: str | None = None) -> list[str]:
    errors = _required_key_errors(prediction, _TOP_LEVEL_KEYS, "prediction")
    if not isinstance(prediction, dict):
        return errors
    if not isinstance(prediction.get("summary_id"), str) or not prediction["summary_id"]:
        errors.append("summary_id must be a non-empty string")
    if expected_id is not None and prediction.get("summary_id") != expected_id:
        errors.append(f"summary_id does not match expected id {expected_id!r}")
    if not isinstance(prediction.get("plain_text_en"), str):
        errors.append("plain_text_en must be a string")

    care_plan = prediction.get("care_plan")
    errors.extend(_required_key_errors(care_plan, _CARE_PLAN_KEYS, "care_plan"))
    if isinstance(care_plan, dict):
        medicines = care_plan.get("medicines")
        if isinstance(medicines, list):
            for index, medicine in enumerate(medicines):
                errors.extend(
                    _required_key_errors(medicine, _MEDICINE_KEYS, f"care_plan.medicines[{index}]")
                )
                if isinstance(medicine, dict):
                    for key in _MEDICINE_KEYS:
                        if not isinstance(medicine.get(key), str):
                            errors.append(
                                f"care_plan.medicines[{index}].{key} must be a string"
                            )
        else:
            errors.append("care_plan.medicines must be an array")
        follow_ups = care_plan.get("follow_ups")
        if isinstance(follow_ups, list):
            for index, item in enumerate(follow_ups):
                errors.extend(
                    _required_key_errors(
                        item,
                        _FOLLOW_UP_KEYS,
                        f"care_plan.follow_ups[{index}]",
                    )
                )
                if isinstance(item, dict):
                    for key in _FOLLOW_UP_KEYS - {"bring"}:
                        if not isinstance(item.get(key), str):
                            errors.append(
                                f"care_plan.follow_ups[{index}].{key} must be a string"
                            )
                    date_value = item.get("date")
                    if isinstance(date_value, str) and date_value:
                        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_value) is None:
                            errors.append(
                                f"care_plan.follow_ups[{index}].date must use YYYY-MM-DD"
                            )
                        else:
                            try:
                                datetime.strptime(date_value, "%Y-%m-%d")
                            except ValueError:
                                errors.append(
                                    f"care_plan.follow_ups[{index}].date is not a valid date"
                                )
                    bring = item.get("bring")
                    if not isinstance(bring, list) or not all(
                        isinstance(value, str) for value in bring
                    ):
                        errors.append(
                            f"care_plan.follow_ups[{index}].bring must be an array of strings"
                        )
        else:
            errors.append("care_plan.follow_ups must be an array")
        for field in (
            "stop_medicines",
            "warning_signs",
            "diet",
            "activity",
            "wound_care",
            "other_advice",
        ):
            values = care_plan.get(field)
            if not isinstance(values, list) or not all(
                isinstance(value, str) for value in values
            ):
                errors.append(f"care_plan.{field} must be an array of strings")
        if not isinstance(care_plan.get("continue_previous_medications"), bool):
            errors.append("care_plan.continue_previous_medications must be a boolean")

    errors.extend(
        _required_key_errors(
            prediction.get("translation"),
            {"language_code", "text"},
            "translation",
        )
    )
    errors.extend(
        _required_key_errors(
            prediction.get("readability"),
            {"metric", "score"},
            "readability",
        )
    )
    translation = prediction.get("translation")
    if isinstance(translation, dict):
        for key in ("language_code", "text"):
            if not isinstance(translation.get(key), str):
                errors.append(f"translation.{key} must be a string")
    readability = prediction.get("readability")
    if isinstance(readability, dict):
        if not isinstance(readability.get("metric"), str):
            errors.append("readability.metric must be a string")
        score = readability.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            errors.append("readability.score must be numeric")
    errors.extend(_string_length_errors(prediction))
    return errors


def check_submission_file(path: Path, split: str = "test") -> list[str]:
    """Validate JSONL syntax, schema keys, string limits, and expected IDs."""
    expected_ids = load_summary_ids(split)
    expected_counts = Counter(expected_ids)
    errors: list[str] = []
    if any(count != 1 for count in expected_counts.values()):
        errors.append(f"{split} ID file contains duplicate IDs")

    seen: Counter[str] = Counter()
    try:
        stream = path.open(encoding="utf-8")
    except OSError as error:
        return [f"cannot read {path}: {error}"]

    with stream:
        for line_number, line in enumerate(stream, start=1):
            try:
                prediction = json.loads(line)
            except json.JSONDecodeError as error:
                errors.append(f"line {line_number} is malformed JSON: {error.msg}")
                continue
            if not isinstance(prediction, dict):
                errors.append(f"line {line_number} must contain a JSON object")
                continue
            summary_id = prediction.get("summary_id")
            if isinstance(summary_id, str) and summary_id:
                seen[summary_id] += 1
                if summary_id not in expected_counts:
                    errors.append(f"line {line_number} has unexpected summary_id {summary_id!r}")
            errors.extend(
                f"line {line_number}: {message}"
                for message in _prediction_errors(prediction)
            )

    for summary_id, count in seen.items():
        if count > 1:
            errors.append(f"summary_id {summary_id!r} appears {count} times")
    for summary_id in expected_ids:
        if seen[summary_id] == 0:
            errors.append(f"missing summary_id {summary_id!r}")
    return errors


def _build_prediction(summary_id: str, client: Any) -> dict[str, Any]:
    source_text = load_summary(summary_id)
    result = extract_care_plan(source_text, client=client)
    if isinstance(result, NeedsReview):
        raise ValueError(f"planner needs review: {result.reason or 'no validated care plan'}")
    translations = translate_plan_items(result, client=client)
    english = render_english(result)
    telugu = render_telugu(result, translations)
    prediction = _prediction_object(summary_id, source_text, result, english, telugu)
    errors = _prediction_errors(prediction, summary_id)
    if errors:
        raise ValueError("; ".join(errors))
    return prediction


def _read_existing_predictions(
    path: Path,
    expected_ids: set[str],
) -> tuple[set[str], bool]:
    """Validate existing JSONL records and return their IDs and final-newline state."""
    if not path.exists():
        return set(), True

    existing_ids: set[str] = set()
    previous_line_ended = True
    with path.open(encoding="utf-8", newline="") as stream:
        for line_number, line in enumerate(stream, start=1):
            previous_line_ended = line.endswith(("\n", "\r"))
            try:
                prediction = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"cannot resume {path}: line {line_number} is malformed JSON"
                ) from error
            if not isinstance(prediction, dict):
                raise ValueError(
                    f"cannot resume {path}: line {line_number} must be a JSON object"
                )
            summary_id = prediction.get("summary_id")
            if not isinstance(summary_id, str) or not summary_id:
                raise ValueError(
                    f"cannot resume {path}: line {line_number} has no summary_id"
                )
            if summary_id not in expected_ids:
                raise ValueError(
                    f"cannot resume {path}: unexpected summary_id {summary_id!r}"
                )
            if summary_id in existing_ids:
                raise ValueError(
                    f"cannot resume {path}: duplicate summary_id {summary_id!r}"
                )
            errors = _prediction_errors(prediction, summary_id)
            if errors:
                raise ValueError(
                    f"cannot resume {path}: line {line_number} is invalid: "
                    + "; ".join(errors)
                )
            existing_ids.add(summary_id)
    return existing_ids, previous_line_ended


def export_submission(
    split: str,
    output_path: Path,
    *,
    resume: bool = False,
    limit: int | None = None,
    sleep_seconds: float = 0.0,
) -> int:
    """Write valid organiser records, preserving completed records when resuming."""
    if limit is not None and limit <= 0:
        raise ValueError("--limit must be greater than zero")
    if sleep_seconds < 0:
        raise ValueError("--sleep must not be negative")

    summary_ids = load_summary_ids(split)
    duplicates = [summary_id for summary_id, count in Counter(summary_ids).items() if count > 1]
    if duplicates:
        raise ValueError(f"{split} ID file contains duplicate IDs")

    output_path = output_path if output_path.is_absolute() else PROJECT_ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    expected_ids = set(summary_ids)
    existing_ids: set[str] = set()
    previous_line_ended = True
    if resume:
        try:
            existing_ids, previous_line_ended = _read_existing_predictions(
                output_path,
                expected_ids,
            )
        except (OSError, ValueError) as error:
            print(str(error), file=sys.stderr)
            return 1
    else:
        output_path.write_text("", encoding="utf-8")

    pending_ids = [summary_id for summary_id in summary_ids if summary_id not in existing_ids]
    if limit is not None:
        pending_ids = pending_ids[:limit]
    resumed = len(existing_ids)
    failed = 0

    if pending_ids:
        try:
            client = create_model_client()
            client_error: Exception | None = None
        except Exception as error:
            client = None
            client_error = error

        mode = "a" if resume else "w"
        with output_path.open(mode, encoding="utf-8", newline="\n") as stream:
            if resume and not previous_line_ended:
                stream.write("\n")
            for index, summary_id in enumerate(pending_ids, start=1):
                try:
                    if client_error is not None:
                        raise RuntimeError(f"model client unavailable: {client_error}")
                    if client is None:
                        raise RuntimeError("model client unavailable")
                    prediction = _build_prediction(summary_id, client)
                except Exception as error:
                    failed += 1
                    detail = " ".join(str(error).split())
                    print(
                        f"{summary_id}: processing failed; writing minimal object ({detail})",
                        file=sys.stderr,
                    )
                    prediction = _minimal_prediction(summary_id)
                stream.write(
                    json.dumps(prediction, ensure_ascii=False, separators=(",", ":"))
                    + "\n"
                )
                stream.flush()
                if index % 25 == 0:
                    print(
                        f"Processed {index}/{len(pending_ids)} summaries",
                        file=sys.stderr,
                    )
                if sleep_seconds and index < len(pending_ids):
                    time.sleep(sleep_seconds)

    if len(existing_ids) + len(pending_ids) == len(summary_ids):
        validation_errors = check_submission_file(output_path, split)
        if validation_errors:
            for error in validation_errors:
                print(f"Submission check failed: {error}", file=sys.stderr)
            return 1

    processed = len(pending_ids)
    print(f"processed={processed} failed={failed} resumed={resumed}")
    return 0


def default_output_path(split: str) -> Path:
    """Return the default submission destination for a split."""
    if split == "test":
        return Path("submission") / "H2_predictions.jsonl"
    return Path("submission") / "H2_dev_predictions.jsonl"

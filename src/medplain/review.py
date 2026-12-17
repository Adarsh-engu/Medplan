"""Persist human reviews and gate flagged care-plan exports."""

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from medplain.check import FaithfulnessReport
from medplain.paths import repo_root

PROJECT_ROOT = repo_root()
REVIEW_LOG_PATH = PROJECT_ROOT / "reviews.jsonl"
PENDING_REVIEW_PATH = PROJECT_ROOT / ".cache" / "review-pending.jsonl"


@dataclass(frozen=True)
class ReviewRecord:
    id: str
    reviewer: str
    timestamp: str
    flagged: tuple[str, ...]
    note: str
    clinician: str | None = None


class HumanReviewRequired(RuntimeError):
    """Raised when a flagged plan has no human review record."""

    def __init__(self, summary_id: str, flagged: tuple[str, ...]) -> None:
        self.summary_id = summary_id
        self.flagged = flagged
        super().__init__(
            f"Export refused for {summary_id}; human review is required. "
            f"Flagged: {'; '.join(flagged)}"
        )


def report_flags(report: FaithfulnessReport) -> tuple[str, ...]:
    """Return explicit reasons a faithfulness report is not verified."""
    flags = [
        *(f"Unverified content: {token}" for token in report.unverified_tokens),
        *(f"Unused safety instruction: {item.text}" for item in report.unused_safety_segments),
        *(f"Missing required section: {section}" for section in report.missing_required_sections),
        *(f"Translation needs review: {reason}" for reason in report.translation_review_reasons),
    ]
    if not flags and not report.verified:
        flags.append(report.status)
    return tuple(flags)


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    records: list[dict[str, object]] = []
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


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f"{path.name}.tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    temporary_path.replace(path)


def save_pending_flags(
    summary_id: str,
    flagged: tuple[str, ...],
    *,
    path: Path = PENDING_REVIEW_PATH,
) -> None:
    if not summary_id or not flagged:
        raise ValueError("a summary ID and at least one flag are required")
    records = [record for record in _read_jsonl(path) if record.get("id") != summary_id]
    records.append({"id": summary_id, "flagged": list(flagged)})
    _write_jsonl(path, records)


def load_review_record(
    summary_id: str,
    *,
    path: Path = REVIEW_LOG_PATH,
) -> ReviewRecord | None:
    matching = [record for record in _read_jsonl(path) if record.get("id") == summary_id]
    if not matching:
        return None
    record = matching[-1]
    reviewer = record.get("reviewer")
    timestamp = record.get("timestamp")
    note = record.get("note")
    flagged = record.get("flagged")
    clinician = record.get("clinician")
    if (
        not isinstance(reviewer, str)
        or not reviewer.strip()
        or not isinstance(timestamp, str)
        or not timestamp.strip()
        or not isinstance(note, str)
        or not note.strip()
        or not isinstance(flagged, list)
        or any(not isinstance(item, str) for item in flagged)
        or not flagged
        or (
            clinician is not None
            and (not isinstance(clinician, str) or not clinician.strip())
        )
    ):
        return None
    return ReviewRecord(summary_id, reviewer, timestamp, tuple(flagged), note, clinician)


def authorize_export(
    summary_id: str,
    flagged: tuple[str, ...],
    *,
    review_path: Path = REVIEW_LOG_PATH,
    pending_path: Path = PENDING_REVIEW_PATH,
) -> ReviewRecord | None:
    """Require a named review when the current faithfulness report is flagged."""
    if not flagged:
        return None
    save_pending_flags(summary_id, flagged, path=pending_path)
    record = load_review_record(summary_id, path=review_path)
    if record is None or record.flagged != flagged:
        raise HumanReviewRequired(summary_id, flagged)
    return record


def append_review_record(
    summary_id: str,
    reviewer: str,
    note: str,
    *,
    review_path: Path = REVIEW_LOG_PATH,
    pending_path: Path = PENDING_REVIEW_PATH,
    flagged: tuple[str, ...] | None = None,
    clinician: str | None = None,
) -> ReviewRecord:
    reviewer = reviewer.strip()
    note = note.strip()
    clinician = clinician.strip() if clinician is not None else None
    if not summary_id.strip() or not reviewer or not note:
        raise ValueError("summary ID, reviewer name, and review note are required")
    if clinician == "":
        raise ValueError("clinician name must not be blank")
    if flagged is None:
        pending = next(
            (record for record in _read_jsonl(pending_path) if record.get("id") == summary_id),
            None,
        )
        pending_flags = pending.get("flagged") if pending is not None else None
        if (
            not isinstance(pending_flags, list)
            or not pending_flags
            or any(not isinstance(item, str) for item in pending_flags)
        ):
            raise ValueError(f"no pending faithfulness flags found for {summary_id}")
        flagged = tuple(pending_flags)
    if not flagged:
        raise ValueError(f"no pending faithfulness flags found for {summary_id}")
    record = ReviewRecord(
        summary_id,
        reviewer,
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        flagged,
        note,
        clinician,
    )
    existing = [entry for entry in _read_jsonl(review_path) if entry.get("id") != summary_id]
    existing.append(asdict(record) | {"flagged": list(record.flagged)})
    _write_jsonl(review_path, existing)
    return record


def review_attribution(record: ReviewRecord | None) -> str:
    if record is None:
        return ""
    return f"Human review: {record.reviewer} at {record.timestamp}"

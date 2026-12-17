"""Safe access to the competition organiser pack configured by H2_DATA_DIR."""

import csv
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from medplain.paths import repo_root

PROJECT_ROOT = repo_root()
DEFAULT_H2_DATA_DIR = Path("data") / "H2_Discharge_Summary_to_Care_Plan"
_SUMMARY_ID = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class DrugReferenceEntry:
    """Names and patient-friendly purpose for one organiser drug record."""

    generic_name: str
    aliases: tuple[str, ...]
    plain_language_purpose: str | None
    strengths: tuple[str, ...] = ()


def organiser_pack_root() -> Path:
    """Resolve the configured pack root, loading only the project-root .env."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)
    configured = os.getenv("H2_DATA_DIR")
    path = Path(configured) if configured else DEFAULT_H2_DATA_DIR
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def organiser_data_path(*parts: str, required: bool = True) -> Path:
    """Resolve a file or directory under pack_root/data and optionally require it."""
    root = organiser_pack_root()
    data_directory = (root / "data").resolve()
    path = data_directory.joinpath(*parts).resolve()
    if not path.is_relative_to(data_directory):
        raise ValueError(f"Organiser data path escapes the configured pack: {path}")
    if required and not path.exists():
        raise FileNotFoundError(f"Required organiser data is missing: {path}")
    return path


def load_summary_ids(split: str) -> list[str]:
    """Read dev or test IDs from the configured organiser data directory."""
    if split not in {"dev", "test"}:
        raise ValueError("split must be 'dev' or 'test'")
    path = organiser_data_path(f"{split}_ids.csv")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if "summary_id" not in (reader.fieldnames or []):
            raise ValueError(f"Expected a summary_id column in organiser file: {path}")
        return [row["summary_id"] for row in reader if row.get("summary_id")]


def load_summary(summary_id: str) -> str:
    """Read one summary by ID from the configured summaries directory."""
    if not _SUMMARY_ID.fullmatch(summary_id):
        raise ValueError(f"Invalid organiser summary ID: {summary_id!r}")
    path = organiser_data_path("summaries", f"{summary_id}.txt")
    return path.read_text(encoding="utf-8-sig")


def _normalize_drug_name(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def load_drug_reference(*, required: bool = True) -> dict[str, DrugReferenceEntry]:
    """Load drug names, aliases, and purposes from the configured CSV."""
    path = organiser_data_path("drug_reference.csv", required=required)
    if not path.exists():
        return {}
    entries: dict[str, DrugReferenceEntry] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required_columns = {"generic_name", "common_brands", "also_known_as"}
        missing_columns = required_columns.difference(reader.fieldnames or [])
        if missing_columns:
            raise ValueError(
                f"Missing columns {', '.join(sorted(missing_columns))} in organiser file: {path}"
            )
        for row in reader:
            generic_name = (row.get("generic_name") or "").strip()
            strength_values = [
                (row.get(column) or "").strip()
                for column in (
                    "known_strengths",
                    "typical_strengths",
                    "strengths",
                    "common_strengths",
                    "strength",
                )
                if (row.get(column) or "").strip()
            ]
            strengths = tuple(
                strength.strip()
                for value in strength_values
                for strength in re.split(r"[;|]+", value)
                if strength.strip()
            )
            aliases = tuple(
                alias.strip()
                for field in ("generic_name", "common_brands", "also_known_as")
                for alias in re.split(r"[;,|]+", row.get(field) or "")
                if alias.strip()
            )
            entry = DrugReferenceEntry(
                generic_name=generic_name,
                aliases=aliases,
                plain_language_purpose=(row.get("plain_language_purpose") or "").strip() or None,
                strengths=strengths,
            )
            for alias in aliases:
                normalized = _normalize_drug_name(alias)
                if normalized:
                    entries.setdefault(normalized, entry)
    return entries

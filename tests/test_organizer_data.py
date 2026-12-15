import csv

import pytest

from medplain.organizer_data import (
    load_drug_reference,
    load_summary,
    load_summary_ids,
    organiser_data_path,
)


def _write_csv(path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_organiser_reads_all_pack_files_from_h2_data_dir(tmp_path, monkeypatch) -> None:
    pack = tmp_path / "pack"
    data = pack / "data"
    monkeypatch.setenv("H2_DATA_DIR", str(pack))
    _write_csv(
        data / "dev_ids.csv",
        ["summary_id"],
        [{"summary_id": "H2S-001"}],
    )
    _write_csv(
        data / "test_ids.csv",
        ["summary_id"],
        [{"summary_id": "H2S-002"}],
    )
    _write_csv(
        data / "drug_reference.csv",
        [
            "generic_name",
            "common_brands",
            "also_known_as",
            "plain_language_purpose",
            "typical_strengths",
        ],
        [
            {
                "generic_name": "metformin",
                "common_brands": "Brand X;Brand Y",
                "also_known_as": "Glucophage",
                "plain_language_purpose": "helps control blood sugar",
                "typical_strengths": "25 mcg;50 mcg",
            }
        ],
    )
    summaries = data / "summaries"
    summaries.mkdir()
    (summaries / "H2S-001.txt").write_text("Synthetic summary.", encoding="utf-8")

    assert load_summary_ids("dev") == ["H2S-001"]
    assert load_summary_ids("test") == ["H2S-002"]
    assert load_summary("H2S-001") == "Synthetic summary."
    assert load_drug_reference()["brand y"].plain_language_purpose == ("helps control blood sugar")
    assert load_drug_reference()["brand y"].strengths == ("25 mcg", "50 mcg")
    assert organiser_data_path("summaries", "H2S-001.txt").is_absolute()


def test_missing_organiser_file_error_includes_resolved_path(tmp_path, monkeypatch) -> None:
    pack = tmp_path / "missing-pack"
    monkeypatch.setenv("H2_DATA_DIR", str(pack))

    with pytest.raises(FileNotFoundError) as error:
        load_summary_ids("test")

    assert str((pack / "data" / "test_ids.csv").resolve()) in str(error.value)

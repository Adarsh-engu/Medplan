import re
from datetime import date
from types import SimpleNamespace

import pytest
from reportlab.platypus import Paragraph, Table

from medplain import fridge_sheet, review
from medplain.fridge_sheet import (
    _build_pdf,
    _follow_up_line,
    _make_story,
    _warning_translation,
    build_fridge_sheet_pdf,
    build_timetable,
    medicine_time_cells,
)
from medplain.review import HumanReviewRequired
from medplain.schema import CarePlan, WarningItem


def _plan_with_medicines(count: int = 1) -> tuple[CarePlan, str]:
    lines = ["SYNTHETIC FAMILY HOSPITAL", "Patient: Alex Example", "DISCHARGE MEDICATIONS:"]
    medicines = []
    frequencies = ("OD", "BD", "TDS", "SOS", "HS")
    for index in range(count):
        frequency = frequencies[index % len(frequencies)]
        quote = f"Tab. Medicine{index + 1} 100 mg PO {frequency} with food."
        lines.append(quote)
        medicines.append(
            {
                "name": f"Medicine{index + 1}",
                "dose": "100 mg",
                "frequency": frequency,
                "route": "PO",
                "with_food": True,
                "source_quote": quote,
            }
        )
    warning_quote = "Seek urgent care for chest pain or difficulty breathing."
    lines.append(warning_quote)
    source = "\n".join(lines)
    return (
        CarePlan.model_validate(
            {
                "diagnosis_summary": {
                    "text": "Synthetic diagnosis.",
                    "source_quote": "SYNTHETIC FAMILY HOSPITAL",
                },
                "medications": medicines,
                "warnings": [
                    {
                        "text": "Seek urgent care for chest pain or difficulty breathing.",
                        "source_quote": warning_quote,
                    }
                ],
                "follow_ups": [],
                "lifestyle_advice": [],
            },
            context={"source_text": source},
        ),
        source,
    )


def test_time_table_dose_cells_follow_supported_frequency_mapping() -> None:
    for frequency, expected in (
        ("OD", ("100 mg", "", "", "")),
        ("once daily", ("100 mg", "", "", "")),
        ("BD", ("100 mg", "", "100 mg", "")),
        ("twice daily", ("100 mg", "", "100 mg", "")),
        ("TDS", ("100 mg", "100 mg", "100 mg", "")),
        ("three times daily", ("100 mg", "100 mg", "100 mg", "")),
        ("SOS", None),
        ("as needed", None),
        ("once daily as needed", None),
        ("HS", ("", "", "100 mg", "")),
    ):
        plan, _ = _plan_with_medicines()
        medication = plan.medications[0].model_copy(
            update={"frequency": frequency, "dose": "100 mg"}
        )

        assert medicine_time_cells(medication) == expected


def test_unknown_frequency_is_not_mapped_to_a_guessed_time() -> None:
    plan, _ = _plan_with_medicines()
    medication = plan.medications[0].model_copy(update={"frequency": "every morning"})

    assert medicine_time_cells(medication) is None


def test_as_needed_medicine_has_its_own_entry_not_a_time_slot() -> None:
    plan, source = _plan_with_medicines()
    medication = plan.medications[0].model_copy(
        update={"frequency": "once daily as needed"}
    )
    plan = plan.model_copy(update={"medications": [medication]})

    assert medicine_time_cells(medication) is None
    assert build_timetable(plan)[0]["slots"] is None

    story = _make_story(
        plan,
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=False,
        cell_padding=0.7,
    )
    paragraphs = "\n".join(
        element.getPlainText() for element in story if isinstance(element, Paragraph)
    )
    assert "As-needed medicines / అవసరమైనప్పుడు" in paragraphs
    assert "Medicine1" in paragraphs


def test_follow_up_line_uses_the_clinic_after_a_dash() -> None:
    follow_up = SimpleNamespace(
        instruction="BP review with home BP chart - OBG OPD on 03/07/2026 (Fri)",
        when="2026-07-03",
        bring=["home BP chart"],
    )

    assert _follow_up_line(follow_up) == "2026-07-03 - OBG OPD - Bring: home BP chart"


def test_follow_up_without_bring_items_omits_the_bring_clause() -> None:
    follow_up = SimpleNamespace(
        instruction="Review at OBG OPD on 03/07/2026.",
        when="2026-07-03",
        bring=[],
    )

    assert "Bring" not in _follow_up_line(follow_up)


def test_two_warnings_render_as_separate_telugu_bullets() -> None:
    plan, source = _plan_with_medicines()
    warning_quotes = ("Chest pain.", "Fever.")
    source += "\n" + "\n".join(warning_quotes)
    plan = plan.model_copy(
        update={
            "warnings": [
                WarningItem.model_validate(
                    {"text": quote, "source_quote": quote},
                    context={"source_text": source},
                )
                for quote in warning_quotes
            ]
        }
    )

    story = _make_story(
        plan,
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=True,
        cell_padding=0.7,
    )
    warning_table = next(
        element for element in story if isinstance(element, Table) and len(element._cellvalues) == 4
    )
    telugu_heading = warning_table._cellvalues[2][0]
    telugu_bullets = warning_table._cellvalues[3][0]

    assert isinstance(telugu_heading, Paragraph)
    assert telugu_heading.text == "తెలుగు: ఈ లక్షణాలు ఉంటే వెంటనే ఆసుపత్రికి వెళ్లండి:"
    assert isinstance(telugu_bullets, Paragraph)
    assert telugu_bullets.text == "• ఛాతీ నొప్పి<br/>• జ్వరం"


def test_telugu_warning_keeps_source_numbers_in_latin_script() -> None:
    translated = _warning_translation("BP 150/100 mmHg or higher; soaking more than 1 pad.")

    assert "150/100" in translated
    assert "1" in translated


def test_twelve_medicines_fit_on_one_a4_page(tmp_path, monkeypatch) -> None:
    plan, source = _plan_with_medicines(12)
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", tmp_path / "reviews.jsonl")
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", tmp_path / "pending.jsonl")

    _, bilingual_page_count = _build_pdf(
        plan,
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=True,
        cell_padding=0.7,
    )
    pdf = build_fridge_sheet_pdf(
        plan,
        source,
        "H2S-SYNTHETIC",
        generated_on=date(2026, 12, 13),
    )

    assert pdf.startswith(b"%PDF-")
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
    assert bilingual_page_count == 1


def test_fridge_pdf_uses_bundled_font_without_host_fonts(tmp_path, monkeypatch) -> None:
    plan, source = _plan_with_medicines()
    monkeypatch.setenv("WINDIR", str(tmp_path / "no-system-fonts"))
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", tmp_path / "reviews.jsonl")
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", tmp_path / "pending.jsonl")
    with monkeypatch.context() as font_registry:
        font_registry.setattr(fridge_sheet.pdfmetrics, "getRegisteredFontNames", lambda: [])
        fridge_sheet._register_fonts.cache_clear()
        assert fridge_sheet._register_fonts() == ("MedplainTelugu", "MedplainTeluguBold")

    pdf = build_fridge_sheet_pdf(plan, source, "H2S-SYNTHETIC")

    assert pdf.startswith(b"%PDF-")
    assert fridge_sheet._TELUGU_FONT_PATH.is_file()
    assert fridge_sheet._TELUGU_BOLD_FONT_PATH.is_file()


def test_missing_bundled_font_has_a_clear_error(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(fridge_sheet, "_TELUGU_FONT_PATH", tmp_path / "missing.ttf")
    fridge_sheet._register_fonts.cache_clear()

    with pytest.raises(RuntimeError, match="bundled Telugu font is missing"):
        fridge_sheet._register_fonts()


def test_fridge_export_requires_review_for_a_flagged_plan(
    tmp_path,
    monkeypatch,
) -> None:
    plan, source = _plan_with_medicines()
    warning = plan.warnings[0].model_copy(update={"text": "Unexpected warning text."})
    plan = plan.model_copy(update={"warnings": [warning]})
    review_path = tmp_path / "reviews.jsonl"
    pending_path = tmp_path / "pending.jsonl"
    monkeypatch.setattr(review, "REVIEW_LOG_PATH", review_path)
    monkeypatch.setattr(review, "PENDING_REVIEW_PATH", pending_path)
    summary_id = "H2S-FLAGGED-FRIDGE"

    with pytest.raises(HumanReviewRequired, match="Unexpected warning text"):
        build_fridge_sheet_pdf(plan, source, summary_id)

    review_record = review.append_review_record(
        summary_id,
        "Dr. Example",
        "Confirmed the warning against the source.",
        review_path=review_path,
        pending_path=pending_path,
    )
    notices: list[str] = []

    def build_one_page(*args, review_attribution: str, **kwargs):
        notices.append(review_attribution)
        return b"%PDF-reviewed", 1

    monkeypatch.setattr("medplain.fridge_sheet._build_pdf", build_one_page)

    assert build_fridge_sheet_pdf(plan, source, summary_id) == b"%PDF-reviewed"
    assert notices[0] == review.review_attribution(review_record)

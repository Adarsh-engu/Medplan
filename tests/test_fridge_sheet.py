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
        ("SOS", ("", "", "", "100 mg")),
        ("as needed", ("", "", "", "100 mg")),
        ("once daily as needed", ("", "", "", "100 mg")),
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


def test_build_timetable_keeps_names_and_maps_time_and_as_needed_slots() -> None:
    plan, _ = _plan_with_medicines()
    medication = plan.medications[0]
    twice_daily = medication.model_copy(
        update={"name": "Metformin", "frequency": "twice daily"}
    )
    as_needed = medication.model_copy(
        update={"name": "Rescue medicine", "frequency": "once daily as needed"}
    )

    rows = build_timetable(plan.model_copy(update={"medications": [twice_daily, as_needed]}))
    twice_slots = rows[0]["slots"]
    as_needed_slots = rows[1]["slots"]

    assert rows[0]["medicine"] == twice_daily.name
    assert twice_slots == {
        "morning": "100 mg",
        "afternoon": "",
        "night": "100 mg",
        "asNeeded": "",
    }
    assert rows[1]["medicine"] == as_needed.name
    assert rows[1]["dose"] == "100 mg"
    assert as_needed_slots == {
        "morning": "",
        "afternoon": "",
        "night": "",
        "asNeeded": "100 mg",
    }


def test_four_medicine_story_contains_names_and_doses_in_latin_cells() -> None:
    plan, source = _plan_with_medicines(4)
    story = _make_story(
        plan,
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=True,
        cell_padding=0.7,
    )
    content = []
    for element in story:
        if isinstance(element, Paragraph):
            content.append(element.getPlainText())
        elif isinstance(element, Table):
            content.extend(
                cell.getPlainText()
                for row in element._cellvalues
                for cell in row
                if isinstance(cell, Paragraph)
            )
    story_text = "\n".join(content)

    assert fridge_sheet._styles()["cell"].fontName == "Helvetica"
    assert fridge_sheet._styles()["cell_center"].fontName == "Helvetica"
    assert fridge_sheet._styles()["table_header"].fontName == "Helvetica-Bold"
    table = next(element for element in story if isinstance(element, Table))
    headers = [cell.getPlainText() for cell in table._cellvalues[0]]
    assert "Medicine" in headers[0]
    assert "Morning" in headers[1]
    for medication in plan.medications:
        assert medication.name in story_text
        assert medication.dose in story_text


def test_reloaded_frequency_diagnostic_stays_internal_in_all_patient_renders() -> None:
    from medplain.render_english import render_english
    from medplain.render_telugu import render_telugu

    summary = (
        "Synthetic diagnosis.\n"
        "DISCHARGE MEDICATIONS:\nCholecalciferol (Vit D3) 1000 IU."
    )
    medication_quote = "Cholecalciferol (Vit D3) 1000 IU."
    diagnostic_text = (
        "Medication Cholecalciferol (Vit D3) in source segment S31 "
        "has no parseable frequency."
    )
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Synthetic diagnosis.",
                "source_quote": "Synthetic diagnosis.",
            },
            "medications": [
                {
                    "name": "Cholecalciferol (Vit D3)",
                    "dose": "1000 IU",
                    "frequency": None,
                    "source_quote": medication_quote,
                }
            ],
            "warnings": [
                {
                    "text": diagnostic_text,
                    "source_quote": medication_quote,
                    "diagnostic": True,
                }
            ],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": summary},
    )
    reloaded = CarePlan.model_validate_json(
        plan.model_dump_json(),
        context={"source_text": summary},
    )
    story = _make_story(
        reloaded,
        summary,
        "H2S-SYNTHETIC",
        date(2026, 12, 18),
        include_telugu=True,
        cell_padding=0.7,
    )
    story_text = "\n".join(
        [
            element.getPlainText()
            for element in story
            if isinstance(element, Paragraph)
        ]
        + [
            cell.getPlainText()
            for element in story
            if isinstance(element, Table)
            for row in element._cellvalues
            for cell in row
            if isinstance(cell, Paragraph)
        ]
    )

    assert reloaded.warnings[0].diagnostic
    assert diagnostic_text not in render_english(reloaded)
    assert diagnostic_text not in render_telugu(reloaded)
    assert diagnostic_text not in story_text


def test_single_tablet_dose_is_singular_in_fridge_story() -> None:
    plan, source = _plan_with_medicines()
    medication = plan.medications[0].model_copy(
        update={"name": "Iron", "dose": "1 tablets"}
    )
    story = _make_story(
        plan.model_copy(update={"medications": [medication]}),
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=True,
        cell_padding=0.7,
    )
    table = next(element for element in story if isinstance(element, Table))
    story_text = "\n".join(
        cell.getPlainText()
        for row in table._cellvalues
        for cell in row
        if isinstance(cell, Paragraph)
    )

    assert "1 tablet" in story_text
    assert "1 tablets" not in story_text


def test_follow_up_heading_stays_with_its_entries_and_bilingual_heading_renders() -> None:
    plan, source = _plan_with_medicines()
    follow_ups = [
        SimpleNamespace(
            instruction="Review with Cardiology OPD on 2026-12-30.",
            when="2026-12-30",
            bring=[],
        ),
        SimpleNamespace(
            instruction="Review at Medicine clinic on 2027-01-03.",
            when="2027-01-03",
            bring=[],
        ),
    ]
    story = _make_story(
        plan.model_copy(update={"follow_ups": follow_ups}),
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=True,
        cell_padding=0.7,
    )
    follow_up_heading = next(
        element
        for element in story
        if isinstance(element, Paragraph) and "Follow-up visits" in element.getPlainText()
    )
    rendered = "\n".join(
        element.getPlainText() for element in story if isinstance(element, Paragraph)
    )

    assert follow_up_heading.keepWithNext
    assert "తదుపరి సందర్శనలు" in follow_up_heading.text
    assert "2026-12-30 - Review with Cardiology OPD" in rendered
    assert "2027-01-03 - Review at Medicine clinic" in rendered


def test_unknown_frequency_is_printed_instead_of_hidden() -> None:
    plan, source = _plan_with_medicines()
    medication = plan.medications[0].model_copy(
        update={"frequency": "every morning"}
    )
    row = build_timetable(plan.model_copy(update={"medications": [medication]}))[0]

    assert row["medicine"] == medication.name
    assert row["dose"] == medication.dose
    assert row["frequency"] == "every morning"

    story = _make_story(
        plan.model_copy(update={"medications": [medication]}),
        source,
        "H2S-SYNTHETIC",
        date(2026, 12, 13),
        include_telugu=False,
        cell_padding=0.7,
    )
    table_text = "\n".join(
        cell.getPlainText()
        for element in story
        if isinstance(element, Table)
        for row in element._cellvalues
        for cell in row
        if isinstance(cell, Paragraph)
    )
    assert "Frequency as written: every morning." in table_text


def test_as_needed_medicine_has_pdf_group_and_web_slot() -> None:
    plan, source = _plan_with_medicines()
    medication = plan.medications[0].model_copy(
        update={"frequency": "once daily as needed"}
    )
    plan = plan.model_copy(update={"medications": [medication]})
    cells = medicine_time_cells(medication)

    assert cells == ("", "", "", "100 mg")
    assert build_timetable(plan)[0]["slots"]["asNeeded"] == "100 mg"
    assert build_timetable(plan)[0]["slots"]["morning"] == ""
    assert build_timetable(plan)[0]["slots"]["afternoon"] == ""
    assert build_timetable(plan)[0]["slots"]["night"] == ""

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
    assert "అవసరమైనప్పుడు మందులు / As-needed medicines" in paragraphs
    assert "Medicine1" in paragraphs
    assert (
        "Times are a display aid; the prescription's own wording is authoritative."
        in paragraphs
    )
    display_aid = next(
        element
        for element in story
        if isinstance(element, Paragraph)
        and "Times are a display aid" in element.getPlainText()
    )
    assert display_aid.style.fontName == "Helvetica"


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
        element for element in story if isinstance(element, Table) and len(element._cellvalues) == 3
    )
    bilingual_heading = warning_table._cellvalues[0][0]
    telugu_bullets = warning_table._cellvalues[2][0]

    assert isinstance(bilingual_heading, Paragraph)
    assert "వెంటనే ఆసుపత్రికి వెళ్లండి" in bilingual_heading.text
    assert "Go to hospital straight away if:" in bilingual_heading.text
    assert isinstance(telugu_bullets, Paragraph)
    assert telugu_bullets.text == "తెలుగు: • ఛాతీ నొప్పి<br/>• జ్వరం"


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

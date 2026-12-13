import re
from datetime import date
from types import SimpleNamespace

from medplain.fridge_sheet import (
    _build_pdf,
    _follow_up_line,
    _warning_translation,
    build_fridge_sheet_pdf,
    medicine_time_cells,
)
from medplain.schema import CarePlan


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
                        "source_quote": "Synthetic warning source.",
                    }
                ],
                "follow_ups": [],
                "lifestyle_advice": [],
            },
            context={"source_text": source + "\nSynthetic warning source."},
        ),
        source + "\nSynthetic warning source.",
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


def test_follow_up_line_uses_the_clinic_after_a_dash() -> None:
    follow_up = SimpleNamespace(
        instruction="BP review with home BP chart - OBG OPD on 03/07/2026 (Fri)",
        when="2026-07-03",
        bring=["home BP chart"],
    )

    assert _follow_up_line(follow_up) == "2026-07-03 - OBG OPD - Bring: home BP chart"


def test_telugu_warning_keeps_source_numbers_in_latin_script() -> None:
    translated = _warning_translation("BP 150/100 mmHg or higher; soaking more than 1 pad.")

    assert "150/100" in translated
    assert "1" in translated


def test_twelve_medicines_fit_on_one_a4_page() -> None:
    plan, source = _plan_with_medicines(12)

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

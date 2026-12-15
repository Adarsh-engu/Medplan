from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from medplain.organizer_data import DrugReferenceEntry
from medplain.planner import (
    _medication_dose_match,
    _MedicationExtraction,
    extract_care_plan,
    find_medication_lines,
    number_segments,
    parse_medication_segment,
    scan_medication_lines,
)
from medplain.schema import CarePlan


def discharge_summary() -> str:
    return (Path(__file__).parent / "fixtures" / "discharge_001.txt").read_text(encoding="utf-8")


def source_ids_for(summary: str, phrase: str) -> list[str]:
    normalized_phrase = " ".join(phrase.split()).casefold()
    for segment in number_segments(summary):
        if normalized_phrase in " ".join(segment.text.split()).casefold():
            return [segment.id]
    raise AssertionError(f"Could not find phrase in summary segments: {phrase}")


def diagnosis_reply(summary: str, text: str = "The discharge diagnoses are summarized.") -> str:
    diagnosis_ids = [
        segment.id for segment in number_segments(summary) if "diagnos" in segment.text.casefold()
    ]
    citation_text = " ".join(f"[{segment_id}]" for segment_id in diagnosis_ids[:2])
    return f"{text} {citation_text}".strip()


def mock_client(*outputs: str) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=output))])
        for output in outputs
    ]
    return client


def test_extracts_valid_care_plan_from_sample_using_segment_ids() -> None:
    summary = discharge_summary()
    client = mock_client(diagnosis_reply(summary))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert len(result.medications) == 2
    assert result.medications[0].source_quote in summary
    assert "Metformin 500 mg" in result.medications[0].source_quote
    request = client.chat.completions.create.call_args.kwargs
    assert "response_format" not in request
    assert request["temperature"] == 0
    assert "S1:" in request["messages"][1]["content"]
    assert "two to three sentences" in request["messages"][0]["content"].lower()
    assert "plain prose" in request["messages"][0]["content"].lower()


def test_diagnosis_summary_is_plain_text_with_inline_segment_ids() -> None:
    summary = discharge_summary()
    reply = diagnosis_reply(summary, "Type 2 diabetes mellitus was newly diagnosed.")
    client = mock_client(reply)

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert client.chat.completions.create.call_count == 1
    assert result.diagnosis_summary.text == "Type 2 diabetes mellitus was newly diagnosed."
    assert result.diagnosis_summary.source_quote in summary


def test_raw_output_callback_receives_exact_diagnosis_text() -> None:
    summary = discharge_summary()
    raw_outputs = [diagnosis_reply(summary)]
    raw_outputs_seen: list[str] = []

    result = extract_care_plan(
        summary,
        client=mock_client(*raw_outputs),
        raw_output_callback=lambda raw: raw_outputs_seen.append(raw),
    )

    assert isinstance(result, CarePlan)
    assert raw_outputs_seen == raw_outputs


def test_empty_diagnosis_response_uses_first_diagnosis_segments() -> None:
    summary = discharge_summary()
    client = mock_client("")

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert result.diagnosis_summary.text.startswith("Type 2 diabetes mellitus")
    assert result.diagnosis_summary.source_quote in summary
    assert client.chat.completions.create.call_count == 1


def test_null_medication_fields_are_parsed_from_sample_segments() -> None:
    summary = discharge_summary()
    client = mock_client(diagnosis_reply(summary))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert [
        (medication.name, medication.dose, medication.frequency)
        for medication in result.medications
    ] == [
        ("Metformin", "500 mg", "twice a day"),
        ("Amlodipine", "5 mg", "once daily"),
    ]


def test_all_detected_medications_are_built_without_model_medication_ids() -> None:
    summary = (
        "Diagnosis:\n"
        "Type 2 diabetes.\n"
        "DISCHARGE MEDICATIONS:\n"
        "Tab Metformin 500 mg 1-0-1.\n"
        "Tab Amlodipine 5 mg 1-0-0."
    )
    segments = number_segments(summary)
    medication_sources = find_medication_lines(segments)
    client = mock_client("Type 2 diabetes is listed as the diagnosis. [S2]")

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert [med.name for med in result.medications] == ["Metformin", "Amlodipine"]
    assert result.medications[1].source_quote == "Tab Amlodipine 5 mg 1-0-0."
    assert result.medications[1].frequency == "once daily"
    assert medication_sources[0].name == "Metformin"
    assert medication_sources[1].name == "Amlodipine"


def test_tab_medication_dose_schedule_parses_as_twice_a_day() -> None:
    segment = next(
        segment for segment in number_segments("Tab Metformin 500 mg 1-0-1") if segment.text
    )

    parsed = parse_medication_segment(segment)

    assert parsed is not None
    assert parsed.name == "Metformin"
    assert parsed.dose == "500 mg"
    assert parsed.frequency == "twice a day"


@pytest.mark.parametrize("marker", ("1) ", "- ", ""))
def test_list_marked_ceftum_rows_keep_the_source_dose(marker: str) -> None:
    segment = number_segments(f"{marker}T. Ceftum 500 mg BD")[0]

    parsed = parse_medication_segment(segment)

    assert parsed is not None
    assert parsed.name == "Ceftum"
    assert parsed.dose == "500 mg"
    assert parsed.frequency == "twice a day"


@pytest.mark.parametrize(
    "source",
    (
        "1) T. Ceftum (500 mg) BD",
        "1) T. Ceftum (see (note 500 mg)) BD",
    ),
)
def test_medication_dose_inside_parenthetical_is_not_extracted(source: str) -> None:
    assert _medication_dose_match(source) is None


def test_brand_and_generic_medication_rows_keep_source_doses() -> None:
    brand_reference = {
        "ceftum": DrugReferenceEntry(
            "Cefuroxime",
            ("Cefuroxime", "Ceftum"),
            "treats bacterial infection",
        )
    }
    brand_scan = scan_medication_lines(
        number_segments("DISCHARGE MEDICATIONS:\n1) T. Ceftum 500 mg BD"),
        drug_reference=brand_reference,
    )
    generic_scan = scan_medication_lines(
        number_segments("DISCHARGE MEDICATIONS:\n1) T. Cefuroxime 500 mg BD"),
        drug_reference=brand_reference,
    )

    assert [(item.name, item.dose) for item in brand_scan.medications] == [("Ceftum", "500 mg")]
    assert [(item.name, item.dose) for item in generic_scan.medications] == [
        ("Cefuroxime", "500 mg")
    ]


def test_medication_without_source_dose_is_not_given_a_dose() -> None:
    scan = scan_medication_lines(
        number_segments("DISCHARGE MEDICATIONS:\n1) T. Ceftum BD"),
        drug_reference={
            "ceftum": DrugReferenceEntry(
                "Cefuroxime",
                ("Cefuroxime", "Ceftum"),
                "treats bacterial infection",
            )
        },
    )

    assert len(scan.medications) == 1
    assert scan.medications[0].dose is None


def _validate_medication_with_model_dose(
    source: str,
    dose: str | None,
    medication_name: str | None = None,
) -> _MedicationExtraction:
    segment = number_segments(source)[0]
    return _MedicationExtraction.model_validate(
        {
            "source_ids": [segment.id],
            "name": medication_name or _parse_medication_name_for_test(source),
            "dose": dose,
        },
        context={"segments": {segment.id: segment}, "medication_ids": {segment.id}},
    )


def _parse_medication_name_for_test(source: str) -> str:
    parsed = parse_medication_segment(number_segments(source)[0])
    assert parsed is not None and parsed.name is not None
    return parsed.name


def test_model_dose_can_supply_unit_for_grounded_bare_strength() -> None:
    medication = _validate_medication_with_model_dose(
        "1) T. Ceftum 500 BD PC x 5/7",
        "500 mg",
    )

    assert medication.dose == "500 mg"


def test_bare_oral_solid_strength_uses_mg_after_excluding_other_numbers() -> None:
    examples = (
        ("1) T. Ceftum 500 BD PC x 5/7", "500 mg"),
        ("3) T. Pan 40 OD 30 min before breakfast x 5 days", "40 mg"),
        ("Tab. X 2.5 OD", "2.5 mg"),
        ("Inj. Y 12-0-6 units", "12-0-6 units"),
        ("Syp. Z 5 ml", "5 ml"),
    )

    for source, expected_dose in examples:
        parsed = parse_medication_segment(number_segments(source)[0])

        assert parsed is not None
        assert parsed.dose == expected_dose


@pytest.mark.parametrize("source", ("T. X 5/7", "Tab. X 1-0-0", "Tab. X 15-06-2026"))
def test_duration_frequency_and_date_numbers_are_not_bare_strengths(source: str) -> None:
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.dose is None


def test_drug_reference_strength_prevents_mcg_from_becoming_mg() -> None:
    reference = {
        "thyronorm": DrugReferenceEntry(
            "Levothyroxine",
            ("Levothyroxine", "Thyronorm"),
            None,
            ("25 mcg", "50 mcg", "75 mcg", "100 mcg"),
        )
    }

    summary = "DISCHARGE DIAGNOSIS:\nHypothyroidism.\nDISCHARGE MEDICATIONS:\nT. Thyronorm 50 OD"

    result = extract_care_plan(
        summary,
        client=mock_client(""),
        drug_reference=reference,
    )

    assert isinstance(result, CarePlan)
    assert result.medications[0].dose == "50 mcg"


def test_reference_strength_resolves_bare_cefuroxime_number() -> None:
    reference = {
        "cefuroxime": DrugReferenceEntry(
            "Cefuroxime",
            ("Cefuroxime",),
            None,
            ("250 mg", "500 mg"),
        )
    }

    parsed = parse_medication_segment(
        number_segments("T. Cefuroxime 500 BD")[0],
        drug_reference=reference,
    )

    assert parsed is not None
    assert parsed.dose == "500 mg"


@pytest.mark.parametrize(
    ("source", "dose"),
    (
        ("1) T. Ceftum 500 BD PC x 5/7", "650 mg"),
        ("T. Pan 40 x 5/7", "5 mg"),
    ),
)
def test_model_dose_must_not_use_unrelated_numbers(source: str, dose: str) -> None:
    with pytest.raises(ValueError, match="resolved quote does not contain dose"):
        _validate_medication_with_model_dose(source, dose)


def test_model_dose_cannot_be_taken_from_another_medicine_in_the_segment() -> None:
    with pytest.raises(ValueError, match="resolved quote does not contain dose"):
        _validate_medication_with_model_dose(
            "T. Ceftum and Pan 500 mg",
            "500 mg",
            medication_name="Ceftum",
        )


def test_absent_model_dose_and_bare_strength_stays_empty() -> None:
    medication = _validate_medication_with_model_dose(
        "1) T. Ceftum BD PC x 5/7",
        None,
    )

    assert medication.dose is None


def test_form_prefix_preserves_multiword_drug_name_and_q8h() -> None:
    segment = number_segments("Inj Insulin glargine 10 IU Q8H")[0]

    parsed = parse_medication_segment(segment)

    assert parsed is not None
    assert parsed.name == "Insulin glargine"
    assert parsed.dose == "10 IU"
    assert parsed.frequency == "every 8 hours"


def test_insulin_rows_keep_type_qualifiers_and_have_distinct_names() -> None:
    summary = (
        "DIAGNOSIS:\nType 2 diabetes.\n"
        "DISCHARGE MEDICATIONS:\n"
        "| Medicine | Details | Frequency |\n"
        "| Insulin | glargine 16 units | 1-0-0 |\n"
        "| Insulin | aspart 6 units | 1-1-1 |"
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [(item.name, item.dose) for item in result.medications] == [
        ("Insulin glargine", "16 units"),
        ("Insulin aspart", "6 units"),
    ]


def test_standalone_u_is_normalized_to_units_for_insulin_doses() -> None:
    insulin = parse_medication_segment(
        number_segments("Inj. Insulin Glargine 18 U SC at bedtime")[0]
    )
    scheduled = parse_medication_segment(number_segments("Inj. Human Mixtard 30 6-4-6 U SC")[0])
    measured = parse_medication_segment(number_segments("Tab Metformin 500 mg OD")[0])
    international_units = parse_medication_segment(number_segments("Inj. Insulin 10 IU OD")[0])

    assert insulin is not None and insulin.dose == "18 units"
    assert scheduled is not None
    assert scheduled.dose == "6-4-6 units"
    assert scheduled.frequency == "three times daily"
    assert measured is not None and measured.dose == "500 mg"
    assert international_units is not None and international_units.dose == "10 IU"


def test_u_inside_usual_is_not_a_dose_unit() -> None:
    assert _medication_dose_match("Inj. Insulin 18 usual") is None


def test_inhaler_puff_count_takes_precedence_over_canister_strength() -> None:
    source = (
        "3) MDI Asthalin 100 mcg 2 puffs SOS for breathlessness / wheeze "
        "(not more than 8 puffs in 24 h)"
    )
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.dose == "2 puffs"


def test_inhaler_without_puff_count_keeps_canister_strength() -> None:
    parsed = parse_medication_segment(number_segments("MDI Asthalin 100 mcg SOS")[0])

    assert parsed is not None
    assert parsed.dose == "100 mcg"


def test_puff_count_does_not_override_tablet_dose() -> None:
    parsed = parse_medication_segment(
        number_segments("Tab. Salbutamol 4 mg, use 1 puff if needed")[0]
    )

    assert parsed is not None
    assert parsed.dose == "4 mg"


def test_single_insulin_name_and_non_insulin_name_are_preserved() -> None:
    insulin = parse_medication_segment(number_segments("Inj. Insulin glargine 16 units OD")[0])
    non_insulin = parse_medication_segment(number_segments("Tab Metformin 500 mg OD")[0])

    assert insulin is not None
    assert insulin.name == "Insulin glargine"
    assert non_insulin is not None
    assert non_insulin.name == "Metformin"


@pytest.mark.parametrize(
    "schedule",
    ("14-0-6 IU", "12-0-6 units"),
)
def test_insulin_schedule_is_a_complete_dose_and_frequency(schedule: str) -> None:
    source = (
        f"Inj. Human Mixtard 30 {schedule} SC 30 min before breakfast and dinner till next review"
    )
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.name == "Human Mixtard 30"
    assert parsed.dose == schedule.replace("IU", "units")
    assert parsed.frequency == "twice a day"
    assert parsed.duration_text == "till review"
    assert parsed.duration_days is None


@pytest.mark.parametrize(
    ("source", "expected_dose", "expected_days"),
    (
        (
            "T. Prednisolone 30 mg 1-0-0 x 5 days, then 20 mg 1-0-0 x 5 days, "
            "then 10 mg 1-0-0 x 5 days",
            "30 mg then 20 mg then 10 mg",
            15,
        ),
        (
            "T. Wysolone 40 mg 1-0-0 x 3 days, then 30 mg 1-0-0 x 3 days, "
            "then 20 mg 1-0-0 x 3 days, then 10 mg 1-0-0 x 3 days",
            "40 mg then 30 mg then 20 mg then 10 mg",
            12,
        ),
    ),
)
def test_taper_dose_and_duration_combine_all_steps(
    source: str,
    expected_dose: str,
    expected_days: int,
) -> None:
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.dose == expected_dose
    assert parsed.duration_days == expected_days
    assert parsed.duration_text == f"{expected_days} days"


def test_taper_with_slot_schedules_and_then_stop() -> None:
    source = (
        "T. Prednisolone 30 mg 1-0-0 x 5 days, then 20 mg 1-0-0 x 5 days, "
        "then 10 mg 1-0-0 x 5 days, then stop (after breakfast)"
    )
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.dose == "30 mg then 20 mg then 10 mg"
    assert parsed.duration_text == "15 days"
    assert parsed.duration_days == 15


def test_taper_with_frequency_words_totals_all_four_durations() -> None:
    source = (
        "T. Wysolone 40 mg once daily in the morning for 3 days, "
        "then 30 mg once daily in the morning for 3 days, "
        "then 20 mg once daily in the morning for 3 days, "
        "then 10 mg once daily in the morning for 3 days"
    )
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.dose == "40 mg then 30 mg then 20 mg then 10 mg"
    assert parsed.duration_text == "12 days"
    assert parsed.duration_days == 12


def test_taper_with_fractional_first_duration_and_frequency_codes() -> None:
    source = (
        "T. Omnacortil 40 mg OD x 3/7 then 30 mg OD x 3 days "
        "then 20 mg OD x 3 days then 10 mg OD x 3 days then stop"
    )
    parsed = parse_medication_segment(number_segments(source)[0])

    assert parsed is not None
    assert parsed.dose == "40 mg then 30 mg then 20 mg then 10 mg"
    assert parsed.duration_text == "12 days"
    assert parsed.duration_days == 12


def test_single_fractional_duration_without_then_is_unchanged() -> None:
    parsed = parse_medication_segment(number_segments("T. Prednisolone 40 mg OD x 3/7")[0])

    assert parsed is not None
    assert parsed.dose == "40 mg"
    assert parsed.duration_text == "3 days"
    assert parsed.duration_days == 3


def test_single_course_without_then_is_unchanged() -> None:
    parsed = parse_medication_segment(number_segments("T. Prednisolone 30 mg x 5 days")[0])

    assert parsed is not None
    assert parsed.dose == "30 mg"
    assert parsed.duration_text == "5 days"
    assert parsed.duration_days == 5


def test_frequency_schedule_without_unit_is_not_included_in_dose() -> None:
    parsed = parse_medication_segment(number_segments("T. X 500 mg 1-0-0")[0])

    assert parsed is not None
    assert parsed.dose == "500 mg"
    assert parsed.frequency == "once daily"


def test_full_dosage_forms_and_punctuated_prefixes_are_removed_from_names() -> None:
    examples = {
        "Tablet Paracetamol 500 mg": "Paracetamol",
        "Tab: Metformin 500 mg": "Metformin",
        "Cap-Amoxicillin 250 mg": "Amoxicillin",
        "Inj. Ceftriaxone 1 g": "Ceftriaxone",
        "MDI Salbutamol 100 mcg": "Salbutamol",
        "Sachet Calcirol 60 mg": "Calcirol",
    }

    for source, expected_name in examples.items():
        parsed = parse_medication_segment(number_segments(source)[0])

        assert parsed is not None
        assert parsed.name == expected_name


def test_reference_matches_generic_with_brand_in_parentheses() -> None:
    reference = {
        "paracetamol": DrugReferenceEntry(
            "Paracetamol",
            ("Paracetamol", "Calpol"),
            "relieves pain and fever",
        )
    }
    summary = "DISCHARGE MEDICATIONS:\nTablet Paracetamol (Calpol) 500 mg twice daily."

    scan = scan_medication_lines(number_segments(summary), drug_reference=reference)

    assert len(scan.medications) == 1
    assert scan.medications[0].plain_language_purpose == "relieves pain and fever"


def test_reference_matches_release_form_suffix() -> None:
    reference = {
        "metoprolol succinate": DrugReferenceEntry(
            "Metoprolol succinate",
            ("Metoprolol succinate",),
            "helps control blood pressure",
        )
    }

    scan = scan_medication_lines(
        number_segments("DISCHARGE MEDICATIONS:\nTab Metoprolol Succinate ER 25 mg once daily."),
        drug_reference=reference,
    )

    assert len(scan.medications) == 1
    assert scan.medications[0].plain_language_purpose == "helps control blood pressure"


def test_candidate_rejections_use_non_drug_rules_and_reference_is_positive_signal(caplog) -> None:
    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "- Tab BP 10 mg daily\n"
        "- Tab sodium 10 mg daily\n"
        "- Tab Walk 10 mg daily\n"
        "- Tab Check 10 mg daily\n"
        "- BrandX\n"
        "- Lovenox 40 mg daily"
    )
    reference = {
        "brandx": DrugReferenceEntry(
            "brandx",
            ("BrandX",),
            "helps control blood sugar",
        )
    }

    scan = scan_medication_lines(
        number_segments(summary),
        drug_reference=reference,
    )

    assert [med.name for med in scan.medications] == ["BrandX", "Lovenox"]
    assert scan.medications[0].plain_language_purpose == "helps control blood sugar"
    assert {rejected.rule for rejected in scan.rejected_candidates} == {
        "non_drug_lab_or_vital",
        "non_drug_diet_or_activity",
        "non_drug_instruction",
    }
    assert "by rule non_drug_lab_or_vital" in caplog.text
    assert "by rule non_drug_diet_or_activity" in caplog.text
    assert "by rule non_drug_instruction" in caplog.text


def test_long_table_medication_quote_is_trimmed_to_verbatim_support() -> None:
    row = "| Metformin | 500 mg | twice daily | " + ("unrelated table notes; " * 20)
    summary = f"Diagnosis:\nType 2 diabetes.\nDISCHARGE MEDICATIONS:\n{row}"
    result = extract_care_plan(
        summary,
        client=mock_client("Type 2 diabetes. [S2]"),
    )

    assert isinstance(result, CarePlan)
    assert len(result.medications) == 1
    quote = result.medications[0].source_quote
    assert len(row) > 300
    assert len(quote) <= 300
    assert quote in summary
    assert "Metformin" in quote
    assert "500 mg" in quote
    assert "twice daily" in quote


def test_pipe_table_rows_are_parsed_as_individual_medications() -> None:
    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "| No | Medicine | Dose | Frequency |\n"
        "+----+----------+------+-----------+\n"
        "| 1 | Tab Metformin | 500 mg | 1-0-1 |\n"
        "| 2 | Tab Amlodipine | 5 mg | 1-0-0 |"
    )

    medications = find_medication_lines(number_segments(summary))

    assert [
        (medication.name, medication.dose, medication.frequency) for medication in medications
    ] == [
        ("Metformin", "500 mg", "twice a day"),
        ("Amlodipine", "5 mg", "once daily"),
    ]


def test_pipe_table_brand_name_stays_inside_validated_source_quote() -> None:
    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "| No | Medicine | Dose | Frequency |\n"
        "+----+----------+------+-----------+\n"
        "| 1 | Premixed Insulin 30/70 (Human Mixtard 30) | 14 units | 1-0-0 |"
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    medication = result.medications[0]
    assert medication.name == "Premixed Insulin 30/70 (Human Mixtard 30)"
    assert medication.name in medication.source_quote


def test_medication_frequency_parser_covers_abbreviations_and_schedules() -> None:
    examples = {
        "OD": "once daily",
        "BD": "twice a day",
        "BID": "twice a day",
        "TDS": "three times daily",
        "TID": "three times daily",
        "QID": "four times daily",
        "HS": "at night",
        "Q6H": "every 6 hours",
        "Q8H": "every 8 hours",
        "every 8 hours": "every 8 hours",
        "four times daily": "four times daily",
        "1-0-1": "twice a day",
        "1-0-0": "once daily",
    }

    for source_frequency, expected in examples.items():
        segment = number_segments(f"Tab Medication 500 mg {source_frequency}")[0]
        parsed = parse_medication_segment(segment)
        assert parsed is not None
        assert parsed.frequency == expected


def test_medication_heading_scopes_two_listed_medicines_without_becoming_a_medication() -> None:
    summary = (
        "Type 2 diabetes.\n"
        "DISCHARGE MEDICATIONS:\n"
        "- Tab Metformin 500 mg 1-0-1\n"
        "- Tab Amlodipine 5 mg 1-0-0"
    )
    segments = number_segments(summary)
    result = extract_care_plan(
        summary,
        client=mock_client("Type 2 diabetes is the discharge diagnosis. [S1]"),
    )

    assert isinstance(result, CarePlan)
    assert [med.name for med in result.medications] == ["Metformin", "Amlodipine"]
    assert all("DISCHARGE MEDICATIONS" not in med.source_quote for med in result.medications)
    assert [source.name for source in find_medication_lines(segments)] == [
        "Metformin",
        "Amlodipine",
    ]


def test_prose_mention_without_dose_is_not_a_medication_line() -> None:
    segments = number_segments("The patient reports taking Lasix but gives no dose.")

    assert find_medication_lines(segments) == []


def test_medication_without_dose_needs_allowed_form_and_diagnostic_stays_out_of_render(
    capsys: Any,
) -> None:
    from medplain.render_english import render_english
    from medplain.render_telugu import render_telugu

    summary = (
        "Diagnosis:\nDiabetes.\nDISCHARGE MEDICATIONS:\n"
        "Combivent nebulizer every four hours while awake for difficulty breathing.\n"
        "guaifenesin long-acting one twice a day b.i.d."
    )
    result = extract_care_plan(
        summary,
        client=mock_client("Diabetes is the diagnosis. [S2]"),
    )

    assert isinstance(result, CarePlan)
    assert [
        (medication.name, medication.dose, medication.frequency)
        for medication in result.medications
    ] == [
        ("Combivent", None, "every 4 hours"),
        ("guaifenesin", None, "twice a day"),
    ]
    diagnostic_warnings = [warning for warning in result.warnings if warning.diagnostic]
    assert [warning.text for warning in diagnostic_warnings] == [
        "Medication Combivent in source segment S4 has no parseable dose.",
        "Medication guaifenesin in source segment S5 has no parseable dose.",
    ]
    assert any(warning.text == "Watch for signs of low blood sugar." for warning in result.warnings)
    assert all(warning.diagnostic for warning in diagnostic_warnings)
    assert all("diagnostic" not in warning for warning in result.model_dump()["warnings"])
    assert "- Combivent: Take every 4 hours." in render_english(result)
    rendered = render_english(result) + render_telugu(result)
    assert "None" not in rendered
    assert "no parseable dose" not in rendered
    assert capsys.readouterr().err == ""


def test_prescription_names_without_a_drug_signal_are_rejected(caplog: Any) -> None:
    from medplain.render_english import render_english

    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "She was given prescription for Vicodin for pain and Synthroid thyroid "
        "hormone, and otherwise the appropriate wound care instructions."
    )
    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert result.medications == []
    assert "Vicodin" in caplog.text
    assert "Synthroid" in caplog.text
    assert "missing_drug_evidence" in caplog.text
    assert "Take ." not in render_english(result)


def test_run_on_medication_line_parses_three_drugs_without_rendering_diagnostics() -> None:
    from medplain.render_english import render_english
    from medplain.render_telugu import render_telugu

    summary = (
        "Diagnosis: postoperative pain.\n"
        "DISCHARGE MEDICATIONS:\n"
        "Lasix 40 mg po every morning, Lovenox 40 mg subcu daily, and "
        "Vicodin 5/500 mg po every four to six hours p.r.n."
    )
    segments = number_segments(summary)
    medications = [
        segment
        for segment in segments
        if any(name in segment.text for name in ("Lasix", "Lovenox", "Vicodin"))
    ]
    assert len(medications) == 3
    result = extract_care_plan(
        summary,
        client=mock_client("Postoperative pain is described. [S1]"),
    )

    assert isinstance(result, CarePlan)
    assert [(med.name, med.dose) for med in result.medications] == [
        ("Lasix", "40 mg"),
        ("Lovenox", "40 mg"),
        ("Vicodin", "5/500 mg"),
    ]
    assert [med.route for med in result.medications] == ["po", "subcu", "po"]
    assert [med.frequency for med in result.medications] == [
        "every morning",
        "once daily",
        "every four to six hours as needed",
    ]
    patient_text = render_english(result) + render_telugu(result)
    assert "Medication line was skipped" not in patient_text
    assert "could not be parsed safely" not in patient_text


def test_medication_scanner_ignores_medicines_outside_discharge_section() -> None:
    summary = (
        "HOSPITAL COURSE:\n"
        "Metformin 500 mg twice daily was given during admission.\n"
        "PROCEDURES:\n"
        "Aspirin 81 mg daily was used perioperatively.\n"
        "DISCHARGE MEDICATIONS:\n"
        "Amlodipine 5 mg once daily.\n"
        "FOLLOW-UP:\n"
        "Review in two weeks."
    )

    medications = find_medication_lines(number_segments(summary))

    assert [medication.name for medication in medications] == ["Amlodipine"]


def test_medication_scanner_stops_at_next_labelled_section() -> None:
    summary = (
        "Rx on discharge:\nMetformin 500 mg twice daily.\nDiet: low salt.\nAspirin 81 mg daily."
    )

    medications = find_medication_lines(number_segments(summary))

    assert [medication.name for medication in medications] == ["Metformin"]


def test_medication_scanner_stops_at_next_all_caps_heading() -> None:
    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "Metformin 500 mg twice daily.\n"
        "INVESTIGATIONS\n"
        "Aspirin 81 mg once daily."
    )

    medications = find_medication_lines(number_segments(summary))

    assert [medication.name for medication in medications] == ["Metformin"]


def test_all_caps_medication_line_does_not_end_the_discharge_section() -> None:
    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "TAB METFORMIN 500 MG TWICE DAILY\n"
        "TAB AMLODIPINE 5 MG ONCE DAILY\n"
        "FOLLOW-UP:\n"
        "Review in two weeks."
    )

    medications = find_medication_lines(number_segments(summary))

    assert [medication.name for medication in medications] == [
        "METFORMIN",
        "AMLODIPINE",
    ]


def test_discharge_medication_heading_variants_are_recognized() -> None:
    headings = (
        "DISCHARGE MEDICATIONS:",
        "MEDICATIONS ON DISCHARGE:",
        "Rx on discharge:",
        "Medications at Discharge:",
        "TREATMENT ADVISED ON DISCHARGE:",
        "DISCHARGE ADVICE - MEDICINES:",
        "ADV ON DISCHARGE -",
    )

    for heading in headings:
        medications = find_medication_lines(
            number_segments(f"{heading}\nTab Metformin 500 mg twice daily.")
        )
        assert [medication.name for medication in medications] == ["Metformin"], heading


def test_stopped_medications_heading_is_not_a_discharge_medication_section() -> None:
    medications = find_medication_lines(
        number_segments("MEDICINES TO BE STOPPED:\nTab Aspirin 81 mg daily.")
    )

    assert medications == []


def test_post_pass_fills_safety_lifestyle_and_follow_up_items() -> None:
    summary = discharge_summary()
    client = mock_client(diagnosis_reply(summary))

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    warning_texts = [warning.text for warning in result.warnings]
    assert (
        "Call your clinician for persistent vomiting or unusually high home blood sugar."
        in warning_texts
    )
    assert "Seek urgent care for chest pain or difficulty breathing." in warning_texts
    assert "Watch for signs of low blood sugar." in warning_texts
    assert "Contact your clinician if your blood pressure remains high." in warning_texts
    assert len(result.lifestyle_advice) == 1
    assert len(result.follow_ups) == 1
    assert result.follow_ups[0].when == "in 2 weeks"
    assert " ".join(result.follow_ups[0].instruction.split()) == " ".join(
        result.follow_ups[0].source_quote.split()
    )


def test_labeled_followup_and_condition_segments_are_counted_as_used() -> None:
    from medplain.check import check_faithfulness
    from medplain.render_english import render_english

    summary = (
        "ADMISSION DIAGNOSIS: , Right tibial fracture.\n"
        "DISCHARGE MEDICATIONS:\nTab Aspirin 81 mg daily.\n"
        "FOLLOWUP: , Follow up with Dr. Y in 7 to 10 days in office.\n"
        "CONDITION ON DISCHARGE:, Stable."
    )
    result = extract_care_plan(summary, client=mock_client(""))
    assert isinstance(result, CarePlan)

    report = check_faithfulness(result, render_english(result), summary)

    used_texts = {
        segment.text
        for segment in number_segments(summary)
        if segment.id in report.used_segment_ids
    }
    assert any("in 7 to 10 days" in text for text in used_texts)
    assert any("Stable." in text for text in used_texts)


def test_stopped_medicine_keeps_name_and_strength_but_not_reason() -> None:
    summary = (
        "Diagnosis:\nType 2 diabetes.\n"
        "MEDICINES TO BE STOPPED:\n"
        "- Tab Metformin 500 mg - due to side effects.\n"
        "DISCHARGE MEDICATIONS:\n"
        "Tab Amlodipine 5 mg once daily."
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [(item.text, item.source_quote) for item in result.stop_medicines] == [
        ("Metformin 500 mg", "- Tab Metformin 500 mg - due to side effects.")
    ]
    assert [item.name for item in result.medications] == ["Amlodipine"]


@pytest.mark.parametrize(
    ("heading", "medicine_line"),
    (
        ("PLEASE STOP:", "- Tab. Propranolol 10 mg (can precipitate bronchospasm)"),
        ("MEDICINES TO BE STOPPED:", "- Tab. Propranolol 10 mg"),
        ("STOPPED MEDICATIONS:", "- Tab. Propranolol 10 mg"),
    ),
)
def test_stopped_medicine_heading_variants_are_extracted(
    heading: str,
    medicine_line: str,
) -> None:
    summary = f"Diagnosis:\nHypertension.\n{heading}\n{medicine_line}"

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [item.text for item in result.stop_medicines] == ["Propranolol 10 mg"]


def test_inline_stop_instruction_in_advice_is_extracted() -> None:
    summary = "Diagnosis:\nHypertension.\nADVICE:\nStop Tab. Propranolol 10 mg."

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [item.text for item in result.stop_medicines] == ["Propranolol 10 mg"]


def test_empty_please_stop_section_has_no_stopped_medicines() -> None:
    summary = "Diagnosis:\nHypertension.\nPLEASE STOP:\nFOLLOWUP:\nReview in two weeks."

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert result.stop_medicines == []


def test_wound_care_and_other_advice_are_extracted_from_bullets() -> None:
    summary = (
        "Diagnosis:\nType 2 diabetes.\n"
        "DISCHARGE INSTRUCTIONS:\n"
        "- Take temperature daily.\n"
        "Wound care:\n"
        "- Keep dressing clean and dry.\n"
        "GENERAL ADVICE:\n"
        "- Keep a daily record of glucose.\n"
        "FOLLOWUP:\n"
        "Review in two weeks. Bring your glucose log and medication list."
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [item.text for item in result.wound_care] == ["Keep dressing clean and dry."]
    assert [item.text for item in result.other_advice] == [
        "Take temperature daily.",
        "Keep a daily record of glucose.",
    ]
    assert result.follow_ups[0].bring == ["glucose log", "medication list"]


def test_absent_stopped_medicines_and_wound_care_default_empty() -> None:
    summary = "Diagnosis:\nType 2 diabetes.\nFOLLOWUP:\nReview in two weeks."

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert result.stop_medicines == []
    assert result.wound_care == []
    assert result.other_advice == []
    assert result.continue_previous_medications is False
    assert result.follow_ups[0].bring == []


def test_resume_home_medicines_instruction_lists_named_medicines() -> None:
    summary = (
        "DISCHARGE DIAGNOSIS:\nType 2 diabetes mellitus.\n"
        "Comorbidity: Hypertension.\n"
        "DISCHARGE MEDICATIONS:\nTab Metformin 500 mg twice daily with food.\n"
        "DISCHARGE INSTRUCTIONS:\n"
        "- Resume home medications: Metformin 500 mg twice daily and "
        "Glimepiride 2 mg once daily."
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    resume_instruction = next(
        instruction
        for instruction in result.instructions
        if "Resume home medications" in instruction.text
    )
    assert "Metformin 500 mg" in resume_instruction.text
    assert "Glimepiride 2 mg" in resume_instruction.text
    assert resume_instruction.source_quote in summary
    assert [medication.name for medication in result.medications] == ["Metformin"]


def test_pain_management_from_hospital_course_is_preserved_in_other_advice() -> None:
    summary = (
        "ADMISSION DIAGNOSIS:\nHypertension.\n"
        "DISCHARGE INSTRUCTIONS:\nResume home medications as directed.\n"
        "HOSPITAL COURSE:\nThe fictional patient received analgesia for pain control."
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert any("analgesia for pain control" in item.text for item in result.other_advice)
    assert any("Resume home medications" in item.text for item in result.instructions)


def test_comorbidities_add_condition_specific_diet_and_warning_advice() -> None:
    summary = (
        "ADMISSION DIAGNOSIS:\n"
        "Type 2 diabetes and hypertension.\n"
        "CONSULTATION:\nHypothyroidism and heart failure were noted.\n"
        "DISCHARGE INSTRUCTIONS:\nResume home medications as directed.\n"
        "DIET:\nRegular."
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    diet_texts = [item.text for item in result.diet]
    warning_texts = [item.text for item in result.warnings]
    assert "Regular." not in diet_texts
    assert any("sugary" in item.casefold() for item in diet_texts)
    assert any("salt" in item.casefold() for item in diet_texts)
    assert any("hypothyroidism" in item.casefold() for item in diet_texts)
    assert any("fluid limit" in item.casefold() for item in diet_texts)
    assert any("low blood sugar" in item.casefold() for item in warning_texts)
    assert any("blood pressure" in item.casefold() for item in warning_texts)
    assert any("hypothyroidism" in item.casefold() for item in warning_texts)
    assert any("weight gain" in item.casefold() for item in warning_texts)
    assert all(item.source_quote in summary for item in result.diet)
    assert all(item.source_quote in summary for item in result.warnings)


def test_continue_previous_medications_requires_explicit_source_text() -> None:
    for instruction, expected in (
        ("Continue previous medicines as advised.", True),
        ("Do not continue previous medicines.", False),
        ("No instruction about previous medicines.", False),
    ):
        summary = f"Diagnosis:\nType 2 diabetes.\n{instruction}"

        result = extract_care_plan(summary, client=mock_client(""))

        assert isinstance(result, CarePlan)
        assert result.continue_previous_medications is expected


def test_diagnosis_summary_deduplicates_identical_and_contained_sentences() -> None:
    cases = (
        (
            "Type 2 diabetes mellitus and hypertension.",
            "Type 2 diabetes mellitus and hypertension.",
        ),
        (
            "Type 2 diabetes mellitus and hypertension.",
            "Type 2 diabetes mellitus, hypertension, and hyperglycemia.",
        ),
    )
    for admission, discharge in cases:
        summary = f"ADMISSION DIAGNOSIS: , {admission}\nDISCHARGE DIAGNOSIS: , {discharge}"
        response = (
            f"{admission} {discharge} "
            f"[{source_ids_for(summary, admission)[0]}] "
            f"[{source_ids_for(summary, discharge)[0]}]"
        )

        result = extract_care_plan(summary, client=mock_client(response))

        assert isinstance(result, CarePlan)
        assert result.diagnosis_summary.text == discharge


def test_invalid_diagnosis_citation_falls_back_to_diagnosis_segments() -> None:
    summary = discharge_summary()
    client = mock_client("The diagnoses are listed here. [S9999]")

    result = extract_care_plan(summary, client=client)

    assert isinstance(result, CarePlan)
    assert result.diagnosis_summary.text.startswith("Type 2 diabetes mellitus")
    assert "S9999" not in result.diagnosis_summary.source_quote
    assert client.chat.completions.create.call_count == 1


def test_model_response_cannot_add_medications() -> None:
    summary = "Diagnosis:\nType 2 diabetes.\nDISCHARGE MEDICATIONS:\nTab Metformin 500 mg 1-0-1."
    response = "The diagnosis is diabetes. Do not add FakeDrug 999 mg. [S2]"

    result = extract_care_plan(summary, client=mock_client(response))

    assert isinstance(result, CarePlan)
    assert [med.name for med in result.medications] == ["Metformin"]
    assert all(med.name != "FakeDrug" for med in result.medications)


def test_labelled_sections_are_stripped_and_mapped_to_plan_fields() -> None:
    from medplain.render_english import render_english

    summary = (
        "ADMISSION DIAGNOSIS: , Right tibial fracture.\n"
        "DISCHARGE INSTRUCTIONS: , Keep the leg elevated.\n"
        "DIET:, Regular.\n"
        "ACTIVITY AND LIMITATIONS: , Do not bear weight.\n"
        "FOLLOWUP: , Follow up in 1 week.\n"
        "CONDITION ON DISCHARGE:, Stable."
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [item.text for item in result.instructions] == [
        "Keep the leg elevated.",
        "Do not bear weight.",
    ]
    assert [item.source_quote for item in result.instructions] == [
        "Keep the leg elevated.",
        "Do not bear weight.",
    ]
    assert [item.text for item in result.diet] == ["Regular."]
    assert [item.instruction for item in result.follow_ups] == ["Follow up in 1 week."]
    assert result.follow_ups[0].when == "in 1 week"
    assert [item.text for item in result.condition_on_discharge] == ["Stable."]
    assert "ADMISSION DIAGNOSIS" not in result.diagnosis_summary.text
    assert " , " not in result.diagnosis_summary.text
    rendered = render_english(result)
    assert "Instructions\n- Keep the leg elevated.\n- Do not bear weight." in rendered
    assert "Daily habits\n- Diet: Regular." in rendered
    assert "Your next visit\n- Follow up in 1 week." in rendered
    assert "Condition on discharge\n- Stable." in rendered


def test_inline_discharge_advice_subheadings_route_sections_correctly() -> None:
    summary = (Path(__file__).parent / "fixtures" / "adv_on_discharge_inline.txt").read_text(
        encoding="utf-8"
    )

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [(item.instruction, item.when) for item in result.follow_ups] == [
        ("Attend clinic on 12/01/2026.", "2026-01-12"),
        ("Return to the clinic on 26-01-2026.", "2026-01-26"),
    ]
    assert [item.text for item in result.warnings] == [
        "Report chest pain.",
        "Report difficulty breathing.",
    ]
    assert [item.text for item in result.diet] == [
        "Follow a low-sugar diet.",
        "Low-salt meals.",
    ]
    assert [item.text for item in result.stop_medicines] == ["Aspirin 75 mg"]
    assert [item.text for item in result.instructions] == ["Walk as tolerated."]
    assert [item.text for item in result.other_advice] == ["Bring your medication list."]


def test_follow_up_dates_are_normalized_day_first_for_each_separator() -> None:
    for source_date, expected_date in (
        ("12/01/2026", "2026-01-12"),
        ("12-01-2026", "2026-01-12"),
        ("12.01.2026", "2026-01-12"),
    ):
        summary = (
            "DIAGNOSIS:\nMinor sprain.\n"
            "DISCHARGE MEDICATIONS:\nTab Metformin 500 mg daily.\n"
            f"FOLLOW-UP:\nReview at the clinic on {source_date}."
        )

        result = extract_care_plan(summary, client=mock_client(""))

        assert isinstance(result, CarePlan)
        assert [item.when for item in result.follow_ups] == [expected_date]


def test_follow_up_abbreviation_headings_and_month_name_dates_are_parsed() -> None:
    for heading, source_date, expected_date in (
        ("F/U:", "17th September 2026", "2026-09-17"),
        ("FU:", "21st October 2026", "2026-10-21"),
        ("F.U. -", "20 Jul 2026", "2026-07-20"),
    ):
        summary = (
            "DIAGNOSIS:\nMinor sprain.\n"
            "DISCHARGE MEDICATIONS:\nTab Metformin 500 mg daily.\n"
            f"{heading}\nReview at the clinic on {source_date} (POD 8)."
        )

        result = extract_care_plan(summary, client=mock_client(""))

        assert isinstance(result, CarePlan)
        assert [item.when for item in result.follow_ups] == [expected_date]


def test_standalone_stop_medication_line_is_not_extracted_as_active_medication() -> None:
    summary = "DISCHARGE DIAGNOSIS:\nMinor sprain.\nADV ON DISCHARGE -\n• Stop Tab. Aspirin 75 mg."

    result = extract_care_plan(summary, client=mock_client(""))

    assert isinstance(result, CarePlan)
    assert [item.text for item in result.stop_medicines] == ["Aspirin 75 mg"]
    assert all(item.name != "Aspirin" for item in result.medications)


def test_one_week_medication_duration_is_seven_days() -> None:
    for instruction in ("one week", "for one week"):
        parsed = parse_medication_segment(
            number_segments(f"Zithromax {instruction} 250 mg daily")[0]
        )

        assert parsed is not None
        assert parsed.name == "Zithromax"
        assert parsed.duration_days == 7


def test_sos_frequency_is_parsed_as_needed() -> None:
    parsed = parse_medication_segment(
        number_segments("Tab. Paracetamol 650 mg PO SOS for fever")[0],
        in_medication_section=True,
    )

    assert parsed is not None
    assert parsed.frequency == "as needed"


def test_combination_medication_keeps_parenthetical_name_and_tablet_count_dose() -> None:
    summary = (
        "DISCHARGE MEDICATIONS:\n"
        "- Tab. Iron + Folic acid (IFA) 1 tab PO OD\n"
        "- Tab. IFA (Iron 60 mg + Folic acid 500 mcg) 1 tab PO OD"
    )

    medications = scan_medication_lines(number_segments(summary)).medications

    assert len(medications) == 2
    assert medications[0].name == "Iron + Folic acid (IFA)"
    assert medications[0].dose == "1 tablets"
    assert medications[1].name == "IFA (Iron 60 mg + Folic acid 500 mcg)"
    assert medications[1].dose == "1 tablets"
    for medication in medications:
        for opening, closing in (("(", ")"), ("[", "]"), ("{", "}")):
            assert medication.name.count(opening) == medication.name.count(closing)


def test_common_tablet_capsule_sachet_puff_drop_and_unit_counts_are_doses() -> None:
    for dose, expected in (
        ("1 tablet", "1 tablets"),
        ("2 tabs", "2 tablets"),
        ("1 cap", "1 cap"),
        ("2 capsules", "2 capsules"),
        ("1 sachet", "1 sachet"),
        ("2 puffs", "2 puffs"),
        ("1 drop", "1 drops"),
        ("1 unit", "1 units"),
    ):
        parsed = parse_medication_segment(
            number_segments(f"Tab. Iron {dose} PO OD")[0],
            in_medication_section=True,
        )

        assert parsed is not None
        assert parsed.dose == expected


def test_count_dose_preserves_full_number_and_uses_organizer_unit_spelling() -> None:
    examples = (
        ("Tab. Iron 1 tab PO OD", "1 tablets"),
        ("Tab. Iron 3 tabs PO OD", "3 tablets"),
        ("Sachet Cholecalciferol 60,000 IU weekly", "60000 IU"),
        ("Inhaler Salbutamol 1 puff SOS", "1 puffs"),
        ("Inj Insulin 10 units BD", "10 units"),
        ("Inj Insulin 16 units BD", "16 units"),
    )
    for summary_line, expected_dose in examples:
        parsed = parse_medication_segment(
            number_segments(summary_line)[0],
            in_medication_section=True,
        )

        assert parsed is not None
        assert parsed.dose == expected_dose


def test_medication_duration_parses_local_abbreviations_and_text() -> None:
    for instruction, expected_text, expected_days in (
        ("x 1/12", "1 month", 30),
        ("x 2/52", "2 weeks", 14),
        ("x 7/7", "1 week", 7),
        ("x 1/52", "1 week", 7),
        ("x 5 days", "5 days", 5),
        ("x 2 wks", "2 weeks", 14),
        ("x 3 months", "3 months", 90),
        ("for 6 months", "6 months", 180),
        ("x 1 yr", "1 year", 365),
        ("1 year", "1 year", 365),
        ("till review", "till review", None),
        ("till next visit", "till review", None),
        ("until the next visit", "till review", None),
        ("till next review", "till review", None),
        ("life long", "lifelong", None),
        ("lifelong", "lifelong", None),
    ):
        parsed = parse_medication_segment(
            number_segments(f"Tab. Iron 1 tab PO OD {instruction}")[0],
            in_medication_section=True,
        )

        assert parsed is not None
        assert parsed.duration_text == expected_text
        assert parsed.duration_days == expected_days


def test_summary_segments_preserve_exact_original_substrings() -> None:
    summary = "First sentence.  Second sentence.\n- A list line.\n"

    segments = number_segments(summary)

    assert [segment.id for segment in segments] == ["S1", "S2", "S3"]
    assert [summary[segment.start : segment.end] for segment in segments] == [
        "First sentence.",
        "Second sentence.",
        "- A list line.",
    ]


def test_segments_keep_bullets_headings_and_wrapped_sentences_separate() -> None:
    summary = (
        "- First item wraps\n"
        "  across this line. Second sentence.\n"
        "- Second item.\n"
        "Section heading:\n"
        "A final sentence."
    )

    segments = number_segments(summary)

    assert [segment.text for segment in segments] == [
        "- First item wraps\n  across this line.",
        "Second sentence.",
        "- Second item.",
        "Section heading:",
        "A final sentence.",
    ]


def test_sample_medications_each_use_their_own_segment() -> None:
    summary = discharge_summary()
    segments = {segment.id: segment for segment in number_segments(summary)}
    medication_sources = find_medication_lines(list(segments.values()))

    assert [source.name for source in medication_sources] == ["Metformin", "Amlodipine"]
    metformin_id = medication_sources[0].segment.id
    amlodipine_id = medication_sources[1].segment.id
    assert metformin_id != amlodipine_id
    assert "Metformin" in segments[metformin_id].text
    assert "Amlodipine" not in segments[metformin_id].text
    assert "Amlodipine" in segments[amlodipine_id].text
    assert "Metformin" not in segments[amlodipine_id].text

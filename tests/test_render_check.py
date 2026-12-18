from medplain.check import check_faithfulness
from medplain.render_english import render_english
from medplain.schema import CarePlan

SOURCE_TEXT = (
    "Type 2 diabetes mellitus. Metformin 500 mg by mouth twice daily with food. "
    "Amlodipine 5 mg by mouth once daily. "
    "Call your clinician for persistent vomiting. "
    "See your primary care clinician in 2 weeks. "
    "Choose balanced meals and drink water regularly."
)


def make_plan(*, dose: str = "500 mg") -> CarePlan:
    return CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": "Type 2 diabetes mellitus.",
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": dose,
                    "frequency": "twice daily",
                    "with_food": True,
                    "source_quote": "Metformin 500 mg by mouth twice daily with food.",
                },
                {
                    "name": "Amlodipine",
                    "dose": "5 mg",
                    "frequency": "once daily",
                    "with_food": None,
                    "source_quote": "Amlodipine 5 mg by mouth once daily.",
                },
            ],
            "warnings": [
                {
                    "text": "Call your clinician for persistent vomiting.",
                    "source_quote": "Call your clinician for persistent vomiting.",
                }
            ],
            "follow_ups": [
                {
                    "instruction": "See your primary care clinician",
                    "when": "in 2 weeks",
                    "source_quote": "See your primary care clinician in 2 weeks.",
                }
            ],
            "lifestyle_advice": [
                {
                    "text": "Choose balanced meals and drink water regularly.",
                    "source_quote": "Choose balanced meals and drink water regularly.",
                }
            ],
        },
        context={"source_text": SOURCE_TEXT},
    )


def test_renderer_matches_golden_output() -> None:
    assert render_english(make_plan()) == (
        "Diagnosis: Type 2 diabetes mellitus.\n"
        "Your medicines\n"
        "- Metformin: Take 500 mg twice daily with food.\n"
        "- Amlodipine: Take 5 mg once daily.\n"
        "\nWatch out for\n"
        "- Call your clinician for persistent vomiting.\n"
        "\nYour next visit\n"
        "- In 2 weeks: See your primary care clinician.\n"
        "\nDaily habits\n"
        "- Choose balanced meals and drink water regularly."
    )


def test_reference_purpose_is_included_in_patient_render() -> None:
    plan = make_plan()
    medication = plan.medications[0].model_copy(
        update={"plain_language_purpose": "helps control blood sugar"}
    )
    plan = plan.model_copy(update={"medications": [medication, *plan.medications[1:]]})

    rendered = render_english(plan)

    assert "- Metformin (helps control blood sugar): Take 500 mg" in rendered


def test_checker_verifies_rendered_facts() -> None:
    plan = make_plan()

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert report.verified
    assert report.status == "VERIFIED"
    assert report.coverage_summary == "Coverage: 5/5 instruction-bearing source segments used"
    assert report.unused_segments == ()


def test_checker_accepts_common_medical_word_forms_but_rejects_invented_words() -> None:
    source = f"{SOURCE_TEXT} Patient is hypothyroid."
    plan = make_plan()
    advice = plan.lifestyle_advice[0].model_copy(
        update={"text": "hypothyroidism", "source_quote": "Patient is hypothyroid."}
    )
    faithful_plan = plan.model_copy(update={"lifestyle_advice": [advice]})

    faithful_report = check_faithfulness(
        faithful_plan,
        render_english(faithful_plan),
        source,
    )

    assert faithful_report.verified

    invented_advice = advice.model_copy(update={"text": "hyperthyroidism"})
    invented_plan = plan.model_copy(update={"lifestyle_advice": [invented_advice]})
    invented_report = check_faithfulness(
        invented_plan,
        render_english(invented_plan),
        source,
    )

    assert not invented_report.verified
    assert "hyperthyroidism" in invented_report.unverified_tokens


def test_duration_uses_for_and_visit_timing_is_not_duplicated() -> None:
    plan = make_plan()
    medications = list(plan.medications)
    medications[0] = medications[0].model_copy(
        update={"duration_days": 7, "duration_text": "one week"}
    )
    follow_ups = list(plan.follow_ups)
    follow_ups[0] = follow_ups[0].model_copy(
        update={
            "instruction": "See your primary care clinician in 2 weeks.",
            "when": "in 2 weeks",
        }
    )

    rendered = render_english(
        plan.model_copy(update={"medications": medications, "follow_ups": follow_ups})
    )

    assert "- Metformin: Take 500 mg twice daily with food for one week." in rendered
    assert "- See your primary care clinician in 2 weeks." in rendered
    assert "- In 2 weeks:" not in rendered


def test_missing_warning_flags_unused_safety_sentence() -> None:
    plan = make_plan().model_copy(update={"warnings": []})

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert not report.verified
    assert "unused safety sentence: Call your clinician for persistent vomiting." in report.status
    assert any(
        segment.text == "Call your clinician for persistent vomiting."
        for segment in report.unused_safety_segments
    )
    assert report.coverage_summary == "Coverage: 4/5 instruction-bearing source segments used"
    assert report.unused_segments[0].text == "Call your clinician for persistent vomiting."


def test_bulleted_diet_quote_counts_toward_coverage_and_safety() -> None:
    source = (
        "Type 2 diabetes mellitus.\n"
        "DISCHARGE MEDICATIONS:\nTab X 500 mg once daily.\n"
        "DIET:\n• Avoid sugary drinks."
    )
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": "Type 2 diabetes mellitus.",
            },
            "medications": [
                {
                    "name": "X",
                    "dose": "500 mg",
                    "frequency": "once daily",
                    "source_quote": "Tab X 500 mg once daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
            "diet": [
                {"text": "Avoid sugary drinks.", "source_quote": "Avoid sugary drinks."}
            ],
        },
        context={"source_text": source},
    )

    report = check_faithfulness(plan, render_english(plan), source)

    assert report.verified
    assert report.coverage_summary == "Coverage: 2/2 instruction-bearing source segments used"
    assert report.unused_safety_segments == ()


def test_source_food_abbreviations_support_rendered_with_food() -> None:
    source = "Type 2 diabetes mellitus.\nTab. X 500 mg PC x 5 days."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": "Type 2 diabetes mellitus.",
            },
            "medications": [
                {
                    "name": "X",
                    "dose": "500 mg",
                    "with_food": True,
                    "source_quote": "Tab. X 500 mg PC x 5 days.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source},
    )

    report = check_faithfulness(plan, render_english(plan), source)

    assert report.verified
    assert report.unverified_tokens == ()


def test_food_wording_exception_does_not_allow_empty_stomach_advice() -> None:
    source = "Type 2 diabetes mellitus.\nTab. X 500 mg PC x 5 days."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": "Type 2 diabetes mellitus.",
            },
            "medications": [
                {
                    "name": "X",
                    "dose": "500 mg",
                    "with_food": True,
                    "source_quote": "Tab. X 500 mg PC x 5 days.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [
                {
                    "text": "Take on an empty stomach.",
                    "source_quote": "Tab. X 500 mg PC x 5 days.",
                }
            ],
        },
        context={"source_text": source},
    )

    report = check_faithfulness(plan, render_english(plan), source)

    assert not report.verified
    assert report.unverified_tokens == ("Take on an empty stomach.",)


def test_coverage_excludes_diagnosis_and_history_segments() -> None:
    source = (
        "Patient history: a fictional remote condition.\n"
        "DISCHARGE DIAGNOSIS:\nType 2 diabetes mellitus.\n"
        "DISCHARGE MEDICATIONS:\nTab Metformin 500 mg twice daily.\n"
        "DIET:\nLimit sugary drinks."
    )
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": "Type 2 diabetes mellitus.",
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "source_quote": "Tab Metformin 500 mg twice daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
            "diet": [
                {
                    "text": "Limit sugary drinks.",
                    "source_quote": "Limit sugary drinks.",
                }
            ],
        },
        context={"source_text": source},
    )

    report = check_faithfulness(plan, render_english(plan), source)

    assert report.coverage_summary == "Coverage: 2/2 instruction-bearing source segments used"
    history_texts = [segment.text for segment in report.clinical_history_segments]
    assert any("Patient history" in text for text in history_texts)
    assert any("Type 2 diabetes mellitus" in text for text in history_texts)


def test_checker_flags_number_missing_from_source_quotes() -> None:
    plan = make_plan(dose="777 mg")

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert not report.verified
    assert "777 mg" in report.unverified_tokens
    assert "777" in report.unverified_tokens
    assert report.status.startswith("FLAGGED")


def test_checker_accepts_rendered_digit_matching_source_number_word() -> None:
    plan = make_plan()
    medication = plan.medications[0].model_copy(
        update={
            "name": "Combivent",
            "dose": None,
            "frequency": "every 4 hours",
            "with_food": None,
            "source_quote": "Combivent every four hours.",
        }
    )
    plan = plan.model_copy(update={"medications": [medication, *plan.medications[1:]]})
    source = f"{SOURCE_TEXT} Combivent every four hours."

    report = check_faithfulness(plan, render_english(plan), source)

    assert report.verified


def test_empty_sections_are_not_rendered_or_filled_with_placeholders() -> None:
    plan = make_plan().model_copy(update={"warnings": [], "follow_ups": [], "lifestyle_advice": []})

    rendered = render_english(plan)

    assert "Not extracted" not in rendered
    assert "Watch out for" not in rendered
    assert "Your next visit" not in rendered
    assert "Daily habits" not in rendered


def test_missing_required_labeled_section_means_needs_review() -> None:
    plan = make_plan().model_copy(update={"diet": []})
    source = f"{SOURCE_TEXT}\nDIET:, Regular."

    report = check_faithfulness(plan, render_english(plan), source)

    assert report.needs_review
    assert not report.verified
    assert report.status.startswith("NEEDS REVIEW")
    assert "Diet" in report.missing_required_sections


def test_plan_without_any_medication_means_needs_review() -> None:
    plan = make_plan().model_copy(update={"medications": []})

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert report.needs_review
    assert not report.verified
    assert "medications" in report.missing_required_sections


def test_checker_accepts_literal_day_first_date_as_iso_but_not_a_different_date() -> None:
    quote = "Attend clinic on 12/01/2026."
    source = f"{SOURCE_TEXT} {quote}"
    plan = make_plan()
    for when, verified in (("2026-01-12", True), ("2026-12-01", False)):
        follow_up = plan.follow_ups[0].model_copy(
            update={"instruction": "Attend clinic", "when": when, "source_quote": quote}
        )
        updated = plan.model_copy(update={"follow_ups": [follow_up]})
        report = check_faithfulness(updated, render_english(updated), source)
        assert report.verified == verified


def test_checker_accepts_equal_mass_and_does_not_accept_wrong_amount() -> None:
    plan = make_plan()
    for dose, verified in (("0.5 g", True), ("5 g", False)):
        medicine = plan.medications[0].model_copy(update={"dose": dose})
        updated = plan.model_copy(update={"medications": [medicine, *plan.medications[1:]]})
        report = check_faithfulness(updated, render_english(updated), SOURCE_TEXT)
        assert report.verified == verified

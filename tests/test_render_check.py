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


def test_checker_verifies_rendered_facts() -> None:
    plan = make_plan()

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert report.verified
    assert report.status == "VERIFIED"
    assert report.coverage_summary == "Coverage: 6/6 source segments used"
    assert report.unused_segments == ()


def test_missing_warning_flags_unused_safety_sentence() -> None:
    plan = make_plan().model_copy(update={"warnings": []})

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert not report.verified
    assert "unused safety sentence: Call your clinician for persistent vomiting." in report.status
    assert any(
        segment.text == "Call your clinician for persistent vomiting."
        for segment in report.unused_safety_segments
    )
    assert report.coverage_summary == "Coverage: 5/6 source segments used"
    assert report.unused_segments[0].text == "Call your clinician for persistent vomiting."


def test_checker_flags_number_missing_from_source_quotes() -> None:
    plan = make_plan(dose="777 mg")

    report = check_faithfulness(plan, render_english(plan), SOURCE_TEXT)

    assert not report.verified
    assert "777 mg" in report.unverified_tokens
    assert "777" in report.unverified_tokens
    assert report.status.startswith("FLAGGED")


def test_empty_sections_prompt_original_summary_check() -> None:
    plan = make_plan().model_copy(update={"warnings": [], "follow_ups": [], "lifestyle_advice": []})

    rendered = render_english(plan)

    assert rendered.count("- Not extracted, check the original summary.") == 3

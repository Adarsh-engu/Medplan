import re
from pathlib import Path

from medplain.check import check_faithfulness
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.schema import CarePlan
from medplain.translate_te import TranslationResult


def sample_text() -> str:
    return (Path(__file__).parents[1] / "samples" / "discharge_001.txt").read_text(
        encoding="utf-8"
    )


def discharge_plan() -> CarePlan:
    summary = sample_text()
    return CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": (
                    "Type 2 diabetes mellitus, newly diagnosed, with hyperglycemia."
                ),
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "with_food": True,
                    "source_quote": (
                        "- Metformin 500 mg by mouth twice daily with food."
                    ),
                },
                {
                    "name": "Amlodipine",
                    "dose": "5 mg",
                    "frequency": "once daily",
                    "with_food": None,
                    "source_quote": (
                        "- Amlodipine 5 mg by mouth once daily for blood pressure."
                    ),
                },
            ],
            "warnings": [
                {
                    "text": "Call the clinician if vomiting continues.",
                    "source_quote": (
                        "Call your clinician for persistent vomiting or unusually "
                        "high home blood sugar."
                    ),
                },
                {
                    "text": "Get urgent care for chest pain.",
                    "source_quote": (
                        "Seek urgent care for chest pain or difficulty breathing."
                    ),
                },
            ],
            "follow_ups": [
                {
                    "instruction": "Review blood sugar readings with your clinician.",
                    "when": "in 2 weeks",
                    "source_quote": (
                        "See your primary care clinician in 2 weeks to review "
                        "blood sugar readings and\nmedications."
                    ),
                }
            ],
            "lifestyle_advice": [
                {
                    "text": "Eat balanced meals and walk often.",
                    "source_quote": (
                        "Choose balanced meals, limit sugary drinks, and take a short "
                        "walk most days as\ntolerated."
                    ),
                },
                {
                    "text": "Drink water regularly.",
                    "source_quote": "Drink water regularly.",
                },
            ],
        },
        context={"source_text": summary},
    )


def test_telugu_renderer_matches_discharge_sample_golden_output() -> None:
    assert render_telugu(discharge_plan()) == (
        "మీ మందులు\n"
        "- Metformin 500 mg: రోజుకు రెండు సార్లు, భోజనంతో తీసుకోండి.\n"
        "- Amlodipine 5 mg: రోజుకు ఒకసారి తీసుకోండి.\n"
        "\nజాగ్రత్తగా ఉండండి\n"
        "- మూల వాక్యం: Call your clinician for persistent vomiting or unusually "
        "high home blood sugar. (needs_translation_review)\n"
        "- మూల వాక్యం: Seek urgent care for chest pain or difficulty breathing. "
        "(needs_translation_review)\n"
        "\nతదుపరి సందర్శన\n"
        "- మూల వాక్యం: See your primary care clinician in 2 weeks to review "
        "blood sugar readings and\nmedications. (needs_translation_review)\n"
        "\nరోజువారీ అలవాట్లు\n"
        "- మూల వాక్యం: Choose balanced meals, limit sugary drinks, and take a short "
        "walk most days as\ntolerated. (needs_translation_review)\n"
        "- మూల వాక్యం: Drink water regularly. (needs_translation_review)"
    )


def test_unknown_frequency_is_bracketed_and_flagged_for_review() -> None:
    plan = discharge_plan()
    medications = list(plan.medications)
    medications[0] = medications[0].model_copy(update={"frequency": "every morning"})
    plan = plan.model_copy(update={"medications": medications})

    rendered = render_telugu(plan)

    assert "[every morning]" in rendered
    assert "(needs_review)" in rendered


def test_telugu_render_keeps_same_numbers_as_english_and_passes_number_check() -> None:
    plan = discharge_plan()
    english = render_english(plan)
    telugu = render_telugu(plan)
    numbers = re.compile(r"\d+(?:[.,:/-]\d+)*")

    assert set(numbers.findall(telugu)) == set(numbers.findall(english))
    report = check_faithfulness(
        plan,
        telugu,
        sample_text(),
        check_text_fields=False,
    )
    assert not report.unverified_tokens


def test_empty_telugu_sections_are_omitted_without_placeholders() -> None:
    plan = discharge_plan().model_copy(
        update={"warnings": [], "follow_ups": [], "lifestyle_advice": []}
    )

    rendered = render_telugu(plan)

    assert "వివరాలు లేవు" not in rendered
    assert "జాగ్రత్తగా ఉండండి" not in rendered
    assert "తదుపరి సందర్శన" not in rendered
    assert "రోజువారీ అలవాట్లు" not in rendered


def test_machine_translated_items_are_marked_in_english_and_telugu() -> None:
    plan = discharge_plan()
    translations = {
        "diagnosis_summary": TranslationResult("Type 2 diabetes Telugu.", True, True),
        "warning:0": TranslationResult("Call your clinician Telugu.", True, True),
        "warning:1": TranslationResult("Seek urgent care Telugu.", True, True),
        "follow_up:0": TranslationResult("See your clinician Telugu.", True, True),
        "lifestyle_advice:0": TranslationResult("Choose balanced meals Telugu.", True, True),
        "lifestyle_advice:1": TranslationResult("Drink water Telugu.", True, True),
    }

    telugu = render_telugu(plan, translations)
    english = render_english(plan, translations)

    assert "మీ ఆరోగ్యం: Type 2 diabetes Telugu. (machine translated, please verify)" in telugu
    assert telugu.count("(machine translated, please verify)") == 6
    assert english.count("(machine translated, please verify)") == 6
    assert "Metformin 500 mg:" in telugu
    assert "Metformin: Take 500 mg twice daily with food." in english

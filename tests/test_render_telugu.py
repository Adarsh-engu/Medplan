import re
from pathlib import Path

from medplain.check import check_faithfulness
from medplain.render_english import render_english
from medplain.render_telugu import render_telugu
from medplain.schema import CarePlan, QuotedText
from medplain.telugu_terms import TELUGU_TERMS
from medplain.translate_te import (
    TranslationResult,
    translation_review_reasons,
)


def sample_text() -> str:
    return (Path(__file__).parent / "fixtures" / "discharge_001.txt").read_text(encoding="utf-8")


def discharge_plan() -> CarePlan:
    summary = sample_text()
    return CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes mellitus.",
                "source_quote": ("Type 2 diabetes mellitus, newly diagnosed, with hyperglycemia."),
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "with_food": True,
                    "source_quote": ("- Metformin 500 mg by mouth twice daily with food."),
                },
                {
                    "name": "Amlodipine",
                    "dose": "5 mg",
                    "frequency": "once daily",
                    "with_food": None,
                    "source_quote": ("- Amlodipine 5 mg by mouth once daily for blood pressure."),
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
                    "source_quote": ("Seek urgent care for chest pain or difficulty breathing."),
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
        "- Type 2 diabetes mellitus, newly diagnosed, with hyperglycemia.\n"
        "మీ మందులు\n"
        "- Metformin 500 mg: రోజుకు రెండు సార్లు, భోజనంతో తీసుకోండి.\n"
        "- Amlodipine 5 mg: రోజుకు ఒకసారి వాడండి.\n"
        "\nజాగ్రత్తగా ఉండండి\n"
        "- Call your clinician for persistent vomiting or unusually high home blood sugar.\n"
        "- Seek urgent care for chest pain or difficulty breathing.\n"
        "\nతదుపరి సందర్శన\n"
        "- See your primary care clinician in 2 weeks to review blood sugar readings and "
        "medications.\n"
        "\nరోజువారీ అలవాట్లు\n"
        "- Choose balanced meals, limit sugary drinks, and take a short walk most days as "
        "tolerated.\n"
        "- Drink water regularly."
    )


def test_spoken_medicine_lines_address_the_patient_without_formal_words() -> None:
    rendered = render_telugu(discharge_plan())
    medicine_lines = [
        line
        for line in rendered.splitlines()
        if line.startswith("- Metformin") or line.startswith("- Amlodipine")
    ]

    assert medicine_lines
    assert all(not line.removeprefix("- ").startswith("రోగి") for line in medicine_lines)
    assert "ఔషధం" not in rendered
    assert "సేవించండి" not in rendered


def test_unknown_frequency_falls_back_to_whole_english_item() -> None:
    plan, _ = _untranslated_medication_plan()

    rendered = render_telugu(plan)

    assert "- Lasix 80 mg every morning." in rendered
    assert "Lasix 80 mg: [every morning]" not in rendered
    assert "needs_review" not in rendered
    assert "needs_translation_review" not in rendered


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


def test_telugu_renders_stop_medicine_reason_and_continue_section() -> None:
    plan = discharge_plan()
    stopped_medicine = QuotedText.model_validate(
        {
            "text": "Aspirin 81 mg",
            "source_quote": "- Tab. Aspirin 81 mg - due to bleeding.",
        },
        context={"source_text": sample_text() + "\n- Tab. Aspirin 81 mg - due to bleeding."},
    )
    plan = plan.model_copy(
        update={
            "stop_medicines": [stopped_medicine],
            "continue_previous_medications": True,
        }
    )
    translations = {
        "stop_medicine:0": TranslationResult(
            "Aspirin 81 mg రక్తస్రావం కారణంగా ఆపండి.",
            True,
            False,
        )
    }

    rendered = render_telugu(plan, translations)
    english = render_english(plan)

    assert "\nఆపాల్సిన మందులు\n- Aspirin 81 mg రక్తస్రావం కారణంగా ఆపండి." in rendered
    assert "\nమునుపటి మందులు\n- ఇప్పటికే వాడుతున్న మందులను మునుపటిలాగే కొనసాగించండి." in rendered
    assert "Aspirin 81 mg - due to bleeding." in english
    assert "Continue previous medicines" in english


def test_review_markers_are_not_rendered_in_patient_lines() -> None:
    plan = discharge_plan()
    translations = {
        "diagnosis_summary": TranslationResult("టైప్ 2 మధుమేహం.", True, False),
        "warning:0": TranslationResult("వాంతులు ఆగకపోతే వైద్యుడిని కలవండి.", True, False),
        "warning:1": TranslationResult("ఛాతీ నొప్పి వస్తే వెంటనే ఆసుపత్రికి వెళ్లండి.", True, False),
        "follow_up:0": TranslationResult("రెండు వారాల్లో వైద్యుడిని కలవండి.", True, False),
        "lifestyle_advice:0": TranslationResult("సమతుల్యమైన భోజనం తినండి.", True, False),
        "lifestyle_advice:1": TranslationResult("నీళ్లు తాగుతూ ఉండండి.", True, False),
    }

    telugu = render_telugu(plan, translations)
    english = render_english(plan, translations)

    assert "మీ ఆరోగ్యం: టైప్ 2 మధుమేహం." in telugu
    assert "machine translated" not in telugu
    assert "needs_translation_review" not in telugu
    assert "needs_review" not in telugu
    assert "machine translated" not in english
    assert "needs_translation_review" not in english
    assert "Metformin 500 mg:" in telugu
    assert "Metformin: Take 500 mg twice daily with food." in english


def test_segment_citations_stay_in_plan_but_not_patient_renders() -> None:
    plan = discharge_plan()
    diagnosis = plan.diagnosis_summary.model_copy(
        update={"text": "Type 2 diabetes mellitus [S1, S2, S3]."}
    )
    plan = plan.model_copy(update={"diagnosis_summary": diagnosis})
    translations = {
        "diagnosis_summary": TranslationResult(
            "టైప్ 2 మధుమేహం [S1, S2, S3].",
            True,
            False,
        )
    }

    english = render_english(plan, translations)
    telugu = render_telugu(plan, translations)
    citation = re.compile(r"\[\s*S\d+(?:\s*,\s*S\d+)*\s*\]")

    assert "[S1, S2, S3]" in plan.diagnosis_summary.text
    assert citation.search(english) is None
    assert citation.search(telugu) is None


def _untranslated_medication_plan() -> tuple[CarePlan, str]:
    source = "Type 2 diabetes.\nLasix 80 mg every morning."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes.",
                "source_quote": "Type 2 diabetes.",
            },
            "medications": [
                {
                    "name": "Lasix",
                    "dose": "80 mg",
                    "frequency": "every morning",
                    "source_quote": "Lasix 80 mg every morning.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": source},
    )
    return plan, source


def test_untranslated_frequency_means_needs_review_not_verified() -> None:
    plan, source = _untranslated_medication_plan()
    translations = {
        "diagnosis_summary": TranslationResult("టైప్ 2 మధుమేహం.", True, False),
        "medication_frequency:0": TranslationResult(
            "every morning",
            False,
            True,
            review_reason="untranslated English words: every, morning",
        ),
    }

    telugu = render_telugu(plan, translations)
    report = check_faithfulness(
        plan,
        telugu,
        source,
        check_text_fields=False,
        translation_review_reasons=translation_review_reasons(translations),
    )

    assert report.status == "NEEDS REVIEW"
    assert not report.verified
    assert "- Lasix 80 mg every morning." in telugu
    assert all(
        "needs_review" not in line and "needs_translation_review" not in line
        for line in telugu.splitlines()
    )


def test_fully_translated_telugu_is_verified_and_protects_drug_and_dose(
    monkeypatch,
) -> None:
    plan, source = _untranslated_medication_plan()
    monkeypatch.setitem(TELUGU_TERMS, "lasix", "లాసిక్స్")
    translations = {
        "diagnosis_summary": TranslationResult("టైప్ 2 మధుమేహం.", True, False),
        "medication_frequency:0": TranslationResult("ప్రతి ఉదయం", True, False),
    }

    telugu = render_telugu(plan, translations)
    report = check_faithfulness(
        plan,
        telugu,
        source,
        check_text_fields=False,
        translation_review_reasons=translation_review_reasons(translations),
    )

    assert report.status == "VERIFIED"
    assert report.verified
    assert "Lasix" in telugu
    assert "80 mg" in telugu
    assert "లాసిక్స్" not in telugu


WOUND_SOURCE = (
    "Acute appendicitis, treated with laparoscopic appendectomy. "
    "Keep the incision clean and dry. "
    "Remove the dressing after 24 hours. "
    "Do not\nsoak the wound until it has healed. "
    "- Ibuprofen 200 mg - discontinue because it is no longer needed. "
    "Bring your medication list."
)


def wound_care_plan() -> CarePlan:
    return CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Acute appendicitis.",
                "source_quote": "Acute appendicitis, treated with laparoscopic appendectomy.",
            },
            "medications": [],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
            "wound_care": [
                {
                    "text": "Keep the incision clean and dry.",
                    "source_quote": "Keep the incision clean and dry.",
                },
                {
                    "text": "Remove the dressing after 24 hours.",
                    "source_quote": "Remove the dressing after 24 hours.",
                },
                {
                    "text": "Do not soak the wound until it has healed.",
                    "source_quote": "Do not\nsoak the wound until it has healed.",
                },
            ],
            "other_advice": [
                {
                    "text": "Bring your medication list.",
                    "source_quote": "Bring your medication list.",
                }
            ],
        },
        context={"source_text": WOUND_SOURCE},
    )


def wound_care_translations() -> dict[str, TranslationResult]:
    return {
        "wound_care:0": TranslationResult("గాయాన్ని శుభ్రంగా, పొడిగా ఉంచండి.", False, False),
        "wound_care:1": TranslationResult("24 గంటల తర్వాత కట్టును తీసేయండి.", False, False),
        "wound_care:2": TranslationResult("గాయం మానే వరకు నీటిలో నానబెట్టకండి.", False, False),
    }


def test_telugu_renders_wound_care():
    text = render_telugu(wound_care_plan(), wound_care_translations())
    assert "గాయం సంరక్షణ" in text
    for translation in wound_care_translations().values():
        assert translation.text in text


def test_telugu_wound_care_falls_back_line_by_line():
    text = render_telugu(wound_care_plan(), None)
    assert "గాయం సంరక్షణ" in text
    assert "- Keep the incision clean and dry." in text
    assert "- Do not soak the wound until it has healed." in text


def test_telugu_never_doubles_a_list_marker():
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Acute appendicitis.",
                "source_quote": "Acute appendicitis, treated with laparoscopic appendectomy.",
            },
            "medications": [],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
            "stop_medicines": [
                {
                    "text": "Ibuprofen 200 mg",
                    "source_quote": (
                        "- Ibuprofen 200 mg - discontinue because it is no longer needed."
                    ),
                }
            ],
        },
        context={"source_text": WOUND_SOURCE},
    )
    translations = {
        "stop_medicine:0": TranslationResult(
            "- Ibuprofen 200 mg - ఈ మందు ఇకపై అవసరం లేదు కాబట్టి ఆపేయండి.",
            False,
            False,
        )
    }
    text = render_telugu(plan, translations)
    assert "- - " not in text
    assert "- Ibuprofen 200 mg - ఈ మందు" in text


def test_telugu_collapses_wrapped_source_lines():
    text = render_telugu(wound_care_plan(), None)
    assert "Do not\nsoak" not in text
    for line in text.splitlines():
        assert line == line.strip()


def test_english_renders_wound_care_and_other_advice():
    text = render_english(wound_care_plan())

    assert "\nWound care\n- Keep the incision clean and dry." in text
    assert "\nOther advice\n- Bring your medication list." in text


def test_both_renderers_include_every_nonempty_patient_field() -> None:
    source = (
        "Type 2 diabetes.\n"
        "Metformin 500 mg by mouth twice daily with food for 7 days.\n"
        "Seek care for persistent vomiting.\n"
        "Review with Dr Smith in 2 weeks; bring glucose log.\n"
        "Walk daily.\n"
        "Avoid heavy lifting.\n"
        "Stable at discharge.\n"
        "Choose balanced meals.\n"
        "Stop Aspirin 81 mg.\n"
        "Keep dressing clean and dry.\n"
        "Bring a medication list.\n"
    )
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Type 2 diabetes.",
                "source_quote": "Type 2 diabetes.",
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "duration_days": 7,
                    "route": "by mouth",
                    "with_food": True,
                    "plain_language_purpose": "helps control blood sugar",
                    "source_quote": (
                        "Metformin 500 mg by mouth twice daily with food for 7 days."
                    ),
                }
            ],
            "warnings": [
                {
                    "text": "Seek care for persistent vomiting.",
                    "source_quote": "Seek care for persistent vomiting.",
                }
            ],
            "follow_ups": [
                {
                    "instruction": "Review with Dr Smith",
                    "when": "in 2 weeks",
                    "bring": ["glucose log"],
                    "source_quote": "Review with Dr Smith in 2 weeks; bring glucose log.",
                }
            ],
            "lifestyle_advice": [
                {"text": "Walk daily.", "source_quote": "Walk daily."}
            ],
            "instructions": [
                {"text": "Avoid heavy lifting.", "source_quote": "Avoid heavy lifting."}
            ],
            "condition_on_discharge": [
                {"text": "Stable at discharge.", "source_quote": "Stable at discharge."}
            ],
            "diet": [
                {"text": "Choose balanced meals.", "source_quote": "Choose balanced meals."}
            ],
            "stop_medicines": [
                {
                    "text": "Aspirin 81 mg",
                    "source_quote": "Stop Aspirin 81 mg.",
                }
            ],
            "wound_care": [
                {
                    "text": "Keep dressing clean and dry.",
                    "source_quote": "Keep dressing clean and dry.",
                }
            ],
            "other_advice": [
                {
                    "text": "Bring a medication list.",
                    "source_quote": "Bring a medication list.",
                }
            ],
            "continue_previous_medications": True,
        },
        context={"source_text": source},
    )
    translated = {
        "diagnosis_summary": TranslationResult("Type 2 diabetes.", False, False),
        "medication_purpose:0": TranslationResult(
            "helps control blood sugar", False, False
        ),
        "medication_frequency:0": TranslationResult("twice daily", False, False),
        "medication_route:0": TranslationResult("by mouth", False, False),
        "medication_food:0": TranslationResult("with food", False, False),
        "medication_duration:0": TranslationResult("for 7 days", False, False),
        "warning:0": TranslationResult(
            "Seek care for persistent vomiting.", False, False
        ),
        "follow_up:0": TranslationResult(
            "Review with Dr Smith in 2 weeks.", False, False
        ),
        "instruction:0": TranslationResult("Avoid heavy lifting.", False, False),
        "wound_care:0": TranslationResult(
            "Keep dressing clean and dry.", False, False
        ),
        "other_advice:0": TranslationResult("Bring a medication list.", False, False),
        "lifestyle_advice:0": TranslationResult("Walk daily.", False, False),
        "diet:0": TranslationResult("Choose balanced meals.", False, False),
        "condition_on_discharge:0": TranslationResult(
            "Stable at discharge.", False, False
        ),
        "stop_medicine:0": TranslationResult("Stop Aspirin 81 mg.", False, False),
    }

    english = render_english(plan)
    telugu = render_telugu(plan, translated)
    for value in (
        "Type 2 diabetes.",
        "Metformin",
        "500 mg",
        "twice daily",
        "by mouth",
        "with food",
        "7 days",
        "helps control blood sugar",
        "Seek care for persistent vomiting.",
        "Review with Dr Smith",
        "glucose log",
        "Walk daily.",
        "Avoid heavy lifting.",
        "Stable at discharge.",
        "Choose balanced meals.",
        "Aspirin 81 mg",
        "Keep dressing clean and dry.",
        "Bring a medication list.",
    ):
        assert value in english
        assert value in telugu
    assert "In 2 weeks" in english
    assert "in 2 weeks" in telugu
    assert "Continue the medicines you were already taking as before." in english
    assert "ఇప్పటికే వాడుతున్న మందులను మునుపటిలాగే కొనసాగించండి." in telugu
    assert check_faithfulness(plan, english, source).status == "VERIFIED"
    assert (
        check_faithfulness(plan, telugu, source, check_text_fields=False).status == "VERIFIED"
    )


def test_telugu_medicine_line_has_no_doubled_punctuation():
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Acute pain.",
                "source_quote": "Acute pain.",
            },
            "medications": [
                {
                    "name": "Paracetamol",
                    "dose": "500 mg",
                    "frequency": "every 8 hours",
                    "duration_text": "3 days",
                    "source_quote": "- Paracetamol 500 mg by mouth every 8 hours for 3 days.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={
            "source_text": (
                "Acute pain. - Paracetamol 500 mg by mouth every 8 hours for 3 days."
            )
        },
    )
    translations = {
        "medication_frequency:0": TranslationResult(
            "ప్రతి 8 గంటలకు ఒకసారి వేసుకోండి.",
            False,
            False,
        ),
        "medication_duration:0": TranslationResult("3 రోజులు", False, False),
    }
    rendered = render_telugu(plan, translations)
    assert "., " not in rendered
    assert ", 3 రోజులు" in rendered

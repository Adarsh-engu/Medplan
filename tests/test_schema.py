import pytest
from pydantic import ValidationError

from medplain.schema import CarePlan


def valid_plan() -> dict[str, object]:
    return {
        "diagnosis_summary": {
            "text": "Type 2 diabetes mellitus.",
            "source_quote": "Type 2 diabetes mellitus.",
        },
        "medications": [
            {
                "name": "metformin",
                "dose": "500 mg",
                "frequency": "twice daily",
                "with_food": True,
                "source_quote": "metformin 500 mg twice daily with food",
            }
        ],
        "warnings": [],
        "follow_ups": [],
        "lifestyle_advice": [
            {
                "text": "Choose balanced meals.",
                "source_quote": "Choose balanced meals",
            }
        ],
    }


def test_accepts_quotes_found_in_source_text() -> None:
    source_text = (
        "Type 2 diabetes mellitus. Take metformin 500 mg twice daily with food. "
        "Choose balanced meals."
    )

    plan = CarePlan.model_validate(valid_plan(), context={"source_text": source_text})

    assert plan.medications[0].with_food is True
    assert plan.lifestyle_advice[0].text == "Choose balanced meals."


def test_rejects_quote_not_found_verbatim_in_source_text() -> None:
    with pytest.raises(ValidationError, match="verbatim substring"):
        CarePlan.model_validate(
            valid_plan(),
            context={"source_text": "Type 2 diabetes mellitus. Take metformin with meals."},
        )


def test_requires_source_text_context() -> None:
    with pytest.raises(ValidationError, match="source_text"):
        CarePlan.model_validate(valid_plan())


def test_rejects_empty_source_quote() -> None:
    plan = valid_plan()
    plan["diagnosis_summary"]["source_quote"] = ""

    with pytest.raises(ValidationError):
        CarePlan.model_validate(plan, context={"source_text": "Type 2 diabetes mellitus."})


def test_rejects_empty_text_fields() -> None:
    plan = valid_plan()
    plan["diagnosis_summary"]["text"] = ""

    with pytest.raises(ValidationError, match="at least 1 character"):
        CarePlan.model_validate(plan, context={"source_text": "Type 2 diabetes mellitus."})


def test_rejects_source_quote_longer_than_300_characters() -> None:
    plan = valid_plan()
    long_quote = "x" * 301
    plan["diagnosis_summary"]["source_quote"] = long_quote

    with pytest.raises(ValidationError, match="at most 300 characters"):
        CarePlan.model_validate(plan, context={"source_text": long_quote})


def test_strips_leading_list_markers_from_plan_values_but_preserves_quotes() -> None:
    source_text = (
        "- Type 2 diabetes.\n"
        "- Metformin 500 mg twice daily with food.\n"
        "- Call the clinic if dizzy.\n"
        "- Review in 2 weeks; bring glucose log.\n"
        "- Walk daily.\n"
        "- Avoid heavy lifting.\n"
        "- Stable.\n"
        "- Low-salt diet.\n"
        "- Stop Aspirin 81 mg.\n"
        "- Keep dressing dry.\n"
        "- Bring a medication list.\n"
    )
    plan_data = valid_plan()
    plan_data["diagnosis_summary"]["text"] = "- Type 2 diabetes."
    plan_data["diagnosis_summary"]["source_quote"] = "- Type 2 diabetes."
    plan_data["medications"][0].update(
        {"name": "* Metformin", "dose": "- 500 mg", "frequency": "* twice daily"}
    )
    plan_data["medications"][0]["source_quote"] = (
        "- Metformin 500 mg twice daily with food."
    )
    plan_data["warnings"] = [
        {
            "text": "- Call the clinic if dizzy.",
            "source_quote": "- Call the clinic if dizzy.",
        }
    ]
    plan_data["follow_ups"] = [
        {
            "instruction": "* Review in 2 weeks",
            "when": "in 2 weeks",
            "bring": ["- glucose log"],
            "source_quote": "- Review in 2 weeks; bring glucose log.",
        }
    ]
    plan_data["lifestyle_advice"] = [
        {"text": "- Walk daily.", "source_quote": "- Walk daily."}
    ]
    plan_data["instructions"] = [
        {"text": "* Avoid heavy lifting.", "source_quote": "- Avoid heavy lifting."}
    ]
    plan_data["condition_on_discharge"] = [
        {"text": "- Stable.", "source_quote": "- Stable."}
    ]
    plan_data["diet"] = [
        {"text": "* Low-salt diet.", "source_quote": "- Low-salt diet."}
    ]
    plan_data["stop_medicines"] = [
        {"text": "- Aspirin 81 mg", "source_quote": "- Stop Aspirin 81 mg."}
    ]
    plan_data["wound_care"] = [
        {"text": "* Keep dressing dry.", "source_quote": "- Keep dressing dry."}
    ]
    plan_data["other_advice"] = [
        {"text": "- Bring a medication list.", "source_quote": "- Bring a medication list."}
    ]

    plan = CarePlan.model_validate(plan_data, context={"source_text": source_text})

    assert plan.diagnosis_summary.text == "Type 2 diabetes."
    assert plan.medications[0].name == "Metformin"
    assert plan.medications[0].dose == "500 mg"
    assert plan.medications[0].frequency == "twice daily"
    assert plan.warnings[0].text == "Call the clinic if dizzy."
    assert plan.follow_ups[0].instruction == "Review in 2 weeks"
    assert plan.follow_ups[0].bring == ["glucose log"]
    assert plan.lifestyle_advice[0].text == "Walk daily."
    assert plan.instructions[0].text == "Avoid heavy lifting."
    assert plan.condition_on_discharge[0].text == "Stable."
    assert plan.diet[0].text == "Low-salt diet."
    assert plan.stop_medicines[0].text == "Aspirin 81 mg"
    assert plan.wound_care[0].text == "Keep dressing dry."
    assert plan.other_advice[0].text == "Bring a medication list."
    assert plan.warnings[0].source_quote == "- Call the clinic if dizzy."

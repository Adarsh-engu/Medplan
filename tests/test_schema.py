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

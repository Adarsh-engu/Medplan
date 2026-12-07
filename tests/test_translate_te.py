from types import SimpleNamespace
from unittest.mock import MagicMock

from medplain.planner import number_segments
from medplain.translate_te import (
    TranslationResult,
    _translation_failures,
    translate_plan_items,
    translate_text,
)


def mock_client(*outputs: str) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=output))])
        for output in outputs
    ]
    return client


def test_valid_telugu_translation_passes_guards() -> None:
    source = "Call your clinician in 2 weeks."
    translated = "2 వారాల్లో వైద్యుడిని సంప్రదించండి."
    client = mock_client(translated)

    result = translate_text(source, client=client)

    assert result == TranslationResult(translated, True, True)
    assert client.chat.completions.create.call_count == 1
    assert client.chat.completions.create.call_args.kwargs["temperature"] == 0


def test_telugu_number_word_satisfies_digit_guard() -> None:
    source = "See your clinician in 2 weeks."
    translated = "రెండు వారాల్లో వైద్యుడిని కలవండి."
    client = mock_client(translated)

    result = translate_text(source, client=client)

    assert result == TranslationResult(translated, True, True)
    assert client.chat.completions.create.call_count == 1


def test_translation_missing_number_retries_with_named_failure() -> None:
    source = "Take 500 mg twice daily."
    first = "రోజుకు Take mg twice daily తీసుకోండి."
    corrected = "500 mg Take twice daily తీసుకోండి."
    client = mock_client(first, corrected)

    result = translate_text(source, client=client)

    assert result.machine_translated
    assert result.text == corrected
    assert client.chat.completions.create.call_count == 2
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "missing source digits: 500" in retry_prompt


def test_translation_missing_drug_name_retries() -> None:
    source = "Take Metformin 500 mg twice daily."
    first = "500 mg రోజుకు రెండు సార్లు తీసుకోండి."
    corrected = "Metformin 500 mg రోజుకు రెండు సార్లు తీసుకోండి."
    client = mock_client(first, corrected)

    result = translate_text(source, keep_words={"Metformin"}, client=client)

    assert result.machine_translated
    assert result.text == corrected
    assert client.chat.completions.create.call_count == 2
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "missing source Latin words: Metformin" in retry_prompt


def test_two_failed_translations_fall_back_to_english(capsys) -> None:
    source = "Seek urgent care in 2 hours."
    client = mock_client("తక్షణ సహాయం తీసుకోండి.", "వెంటనే సహాయం పొందండి.")

    result = translate_text(source, client=client)

    assert result.text == source
    assert not result.machine_translated
    assert result.needs_translation_review
    assert client.chat.completions.create.call_count == 2
    stderr = capsys.readouterr().err
    assert "missing source digits: 2" in stderr
    assert "Last model output: వెంటనే సహాయం పొందండి." in stderr


def test_output_without_telugu_is_rejected_and_retried() -> None:
    source = "Stop taking dose 5 mg."
    client = mock_client(
        "Stop taking dose 5 mg.",
        "Stop taking dose 5 mg. వెంటనే ఆపండి.",
    )

    result = translate_text(source, client=client)

    assert result.machine_translated
    assert client.chat.completions.create.call_count == 2
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "output contains no Telugu characters" in retry_prompt


def test_translation_does_not_require_non_drug_latin_words() -> None:
    assert _translation_failures(
        "Call your clinician in 2 weeks.",
        "2 వారాల్లో వైద్యుడిని సంప్రదించండి.",
    ) == []


def test_plan_items_are_sent_in_separate_calls() -> None:
    from medplain.schema import CarePlan

    summary = (
        "Type 2 diabetes. Metformin 500 mg twice daily with food. "
        "Call your clinician in 2 weeks. See your clinician in 2 weeks. "
        "Walk daily."
    )
    segments = number_segments(summary)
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
                    "with_food": True,
                    "source_quote": "Metformin 500 mg twice daily with food.",
                }
            ],
            "warnings": [
                {"text": "Call your clinician.", "source_quote": "Call your clinician in 2 weeks."}
            ],
            "follow_ups": [
                {
                    "instruction": "See your clinician.",
                    "when": "in 2 weeks",
                    "source_quote": "See your clinician in 2 weeks.",
                }
            ],
            "lifestyle_advice": [
                {"text": "Walk daily.", "source_quote": "Walk daily."}
            ],
        },
        context={"source_text": summary},
    )
    assert segments
    client = MagicMock()

    def translate_one(**kwargs: object) -> SimpleNamespace:
        user_content = kwargs["messages"][1]["content"]  # type: ignore[index]
        source_text = str(user_content).split("Translate this single care-plan item:\n", 1)[1]
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=f"తెలుగు {source_text}"))
            ]
        )

    client.chat.completions.create.side_effect = translate_one

    translated = translate_plan_items(plan, client=client)

    assert client.chat.completions.create.call_count == 4
    assert set(translated) == {
        "diagnosis_summary",
        "warning:0",
        "follow_up:0",
        "lifestyle_advice:0",
    }

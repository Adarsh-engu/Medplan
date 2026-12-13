import re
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

    assert result == TranslationResult(translated, True, False)
    assert client.chat.completions.create.call_count == 1
    assert client.chat.completions.create.call_args.kwargs["temperature"] == 0


def test_telugu_number_word_satisfies_digit_guard() -> None:
    source = "See your clinician in 2 weeks."
    translated = "రెండు వారాల్లో వైద్యుడిని కలవండి."
    client = mock_client(translated)

    result = translate_text(source, client=client)

    assert result == TranslationResult(translated, True, False)
    assert client.chat.completions.create.call_count == 1


def test_translation_missing_number_retries_with_named_failure() -> None:
    source = "Take 500 mg twice daily."
    first = "రోజుకు Take ⟦KEEP_A⟧ twice daily తీసుకోండి."
    corrected = "500 ⟦KEEP_A⟧ రోజుకు రెండు సార్లు తీసుకోండి."
    client = mock_client(first, corrected)

    result = translate_text(source, client=client)

    assert result.machine_translated
    assert result.text == "500 mg రోజుకు రెండు సార్లు తీసుకోండి."
    assert client.chat.completions.create.call_count == 2
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1][
        "content"
    ]
    assert "missing source digits: 500" in retry_prompt


def test_translation_missing_drug_name_retries() -> None:
    source = "Take Metformin 500 mg twice daily."
    first = "500 ⟦KEEP_B⟧ రోజుకు రెండు సార్లు తీసుకోండి."
    corrected = "⟦KEEP_A⟧ 500 ⟦KEEP_B⟧ రోజుకు రెండు సార్లు తీసుకోండి."
    client = mock_client(first, corrected)

    result = translate_text(source, keep_words={"Metformin"}, client=client)

    assert result.machine_translated
    assert result.text == "Metformin 500 mg రోజుకు రెండు సార్లు తీసుకోండి."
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
        "Stop taking dose 5 ⟦KEEP_A⟧.",
        "5 ⟦KEEP_A⟧ వెంటనే ఆపండి.",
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


def test_facility_code_and_protected_medication_terms_do_not_trigger_guard() -> None:
    assert _translation_failures(
        "Take Lasix 80 mg daily.",
        "రోజూ ABCD Lasix 80 mg తీసుకోండి.",
        {"Lasix"},
    ) == []


def test_common_english_words_still_trigger_translation_guard() -> None:
    failures = _translation_failures(
        "Take this medicine twice a day.",
        "ఈ మందు take twice a day.",
    )

    assert failures
    assert "take" in failures[0]
    assert "twice" in failures[0]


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
        user_content = str(kwargs["messages"][1]["content"])  # type: ignore[index]
        source_text = user_content.split(
            "Translate this single care-plan item:\n",
            1,
        )[1].split("\n\nThe previous output failed", 1)[0]
        protected = re.findall(r"⟦KEEP_[A-Z]+⟧", source_text)
        digits = re.findall(r"\d+", source_text)
        translated_text = "తెలుగు " + " ".join([*digits, *protected])
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=translated_text))
            ]
        )

    client.chat.completions.create.side_effect = translate_one

    translated = translate_plan_items(plan, client=client)

    assert client.chat.completions.create.call_count == 4
    assert set(translated) == {
        "diagnosis_summary",
        "medication_frequency:0",
        "medication_food:0",
        "warning:0",
        "follow_up:0",
        "lifestyle_advice:0",
    }


def test_protected_drug_dose_unit_and_doctor_name_are_masked_and_restored() -> None:
    from medplain.render_telugu import render_telugu
    from medplain.schema import CarePlan

    summary = (
        "Type 2 diabetes. Lasix 80 mg every morning. "
        "See Dr. Y about Lasix 80 mg in 2 weeks."
    )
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
            "follow_ups": [
                {
                    "instruction": "See Dr. Y about Lasix 80 mg in 2 weeks.",
                    "when": "in 2 weeks",
                    "source_quote": "See Dr. Y about Lasix 80 mg in 2 weeks.",
                }
            ],
            "lifestyle_advice": [],
        },
        context={"source_text": summary},
    )
    prompts: list[str] = []
    client = MagicMock()

    def translate_one(**kwargs: object) -> SimpleNamespace:
        prompt = str(kwargs["messages"][1]["content"])  # type: ignore[index]
        item = prompt.split("Translate this single care-plan item:\n", 1)[1]
        prompts.append(item)
        protected = re.findall(r"⟦KEEP_[A-Z]+⟧", item)
        if "Type 2 diabetes" in item:
            output = "రకం 2 మధుమేహం."
        elif "every morning" in item:
            output = "ప్రతి ఉదయం"
        else:
            output = f"రెండు వారాల్లో {' '.join(protected)} గురించి చెప్పండి."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=output))]
        )

    client.chat.completions.create.side_effect = translate_one

    translations = translate_plan_items(plan, client=client)
    telugu = render_telugu(plan, translations)
    follow_up_prompt = prompts[-1]

    assert client.chat.completions.create.call_count == 3
    assert "Lasix" not in follow_up_prompt
    assert "80 mg" not in follow_up_prompt
    assert "Dr. Y" not in follow_up_prompt
    assert "Lasix" in telugu
    assert "80 mg" in telugu
    assert "Dr. Y" in telugu
    assert "⟦KEEP_" not in telugu


def test_unlisted_medication_phrases_and_all_plan_sections_are_translated() -> None:
    from medplain.render_telugu import render_telugu
    from medplain.schema import CarePlan

    summary = (
        "Hypertension. Lasix 80 mg subcu every four to six hours as needed "
        "without food for one week. Seek urgent care. Take a short walk. "
        "See Dr. Y in 2 weeks. Diet: low sugar. Condition: stable."
    )
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Hypertension.",
                "source_quote": "Hypertension.",
            },
            "medications": [
                {
                    "name": "Lasix",
                    "dose": "80 mg",
                    "frequency": "every four to six hours as needed",
                    "duration_text": "one week",
                    "route": "subcu",
                    "with_food": False,
                    "source_quote": (
                        "Lasix 80 mg subcu every four to six hours as needed "
                        "without food for one week."
                    ),
                }
            ],
            "warnings": [
                {"text": "Seek urgent care.", "source_quote": "Seek urgent care."}
            ],
            "follow_ups": [
                {
                    "instruction": "See Dr. Y in 2 weeks.",
                    "when": "in 2 weeks",
                    "source_quote": "See Dr. Y in 2 weeks.",
                }
            ],
            "lifestyle_advice": [
                {"text": "Take a short walk.", "source_quote": "Take a short walk."}
            ],
            "instructions": [
                {"text": "Take a short walk.", "source_quote": "Take a short walk."}
            ],
            "diet": [{"text": "low sugar.", "source_quote": "Diet: low sugar."}],
            "condition_on_discharge": [
                {"text": "stable.", "source_quote": "Condition: stable."}
            ],
        },
        context={"source_text": summary},
    )
    client = MagicMock()
    prompts: list[str] = []

    def translate_one(**kwargs: object) -> SimpleNamespace:
        user_content = str(kwargs["messages"][1]["content"])  # type: ignore[index]
        item = user_content.split("Translate this single care-plan item:\n", 1)[1]
        prompts.append(item)
        protected = re.findall(r"⟦KEEP_[A-Z]+⟧", item)
        digits = re.findall(r"\d+", item)
        output = "తెలుగు " + " ".join([*digits, *protected])
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=output))]
        )

    client.chat.completions.create.side_effect = translate_one

    translations = translate_plan_items(plan, client=client)
    telugu = render_telugu(plan, translations)
    prompted_items = "\n".join(prompts)

    assert client.chat.completions.create.call_count == 11
    for phrase in (
        "every four to six hours as needed",
        "subcu",
        "without food",
        "one week",
        "Seek urgent care.",
        "Take a short walk.",
        "See \u27e6KEEP_A\u27e7 in 2 weeks.",
        "Diet: low sugar.",
        "Condition: stable.",
    ):
        assert phrase in prompted_items
    assert "needs_review" not in telugu
    assert "needs_translation_review" not in telugu

import json
import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import medplain.translate_te as translation_module
from medplain.planner import number_segments
from medplain.translate_te import (
    TranslationResult,
    _translation_failures,
    translate_plan_items,
    translate_text,
)


@pytest.fixture(autouse=True)
def isolated_translation_cache(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        translation_module,
        "TRANSLATION_CACHE_DIR",
        tmp_path / "translation-cache",
    )


def mock_client(*outputs: str) -> MagicMock:
    client = MagicMock()
    client.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=output))])
        for output in outputs
    ]
    return client


def test_translation_prompts_preserve_source_digits_and_dates() -> None:
    for prompt in (
        translation_module.SYSTEM_PROMPT,
        translation_module._BATCH_SYSTEM_PROMPT,
    ):
        assert "date from the source unchanged" in prompt
        assert "Arabic digits (0-9)" in prompt
        assert "never spell them out in Telugu" in prompt
        assert "omit them" in prompt


def test_valid_telugu_translation_passes_guards() -> None:
    source = "Call your clinician in 2 weeks."
    translated = "2 వారాల్లో వైద్యుడిని సంప్రదించండి."
    client = mock_client(translated)

    result = translate_text(source, client=client)

    assert result == TranslationResult(translated, True, False)
    assert client.chat.completions.create.call_count == 1
    assert client.chat.completions.create.call_args.kwargs["temperature"] == 0
    assert client.chat.completions.create.call_args.kwargs["model_role"] == "translation"
    assert client.chat.completions.create.call_args.kwargs["timeout"].read == 25


def test_date_only_phrase_is_returned_unchanged_without_a_model_call() -> None:
    source = "05/06/2026"
    client = mock_client()

    result = translate_text(source, client=client)

    assert result == TranslationResult(source, False, False)
    client.chat.completions.create.assert_not_called()


def test_dose_only_phrase_is_returned_unchanged_without_a_model_call() -> None:
    source = "500 mg"
    client = mock_client()

    result = translate_text(source, client=client)

    assert result == TranslationResult(source, False, False)
    client.chat.completions.create.assert_not_called()


def test_date_only_phrase_is_not_marked_for_translation_review() -> None:
    source = "2026-07-07"

    result = translate_text(source, client=mock_client())

    assert result.text == source
    assert not result.machine_translated
    assert not result.needs_translation_review


def test_batch_skips_date_only_and_dose_only_strings() -> None:
    from medplain.schema import CarePlan

    source = "2026-07-07\n500 mg"
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "2026-07-07",
                "source_quote": "2026-07-07",
            },
            "medications": [],
            "warnings": [{"text": "500 mg", "source_quote": "500 mg"}],
            "follow_ups": [
                {
                    "instruction": "2026-07-07",
                    "when": "2026-07-07",
                    "source_quote": "2026-07-07",
                }
            ],
            "lifestyle_advice": [],
        },
        context={"source_text": source},
    )
    client = mock_client()

    translated = translate_plan_items(plan, client=client)

    assert translated.model_calls == 0
    client.chat.completions.create.assert_not_called()
    assert translated["diagnosis_summary"] == TranslationResult("2026-07-07", False, False)
    assert translated["warning:0"] == TranslationResult("500 mg", False, False)
    assert translated["follow_up:0"] == TranslationResult("2026-07-07", False, False)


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
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1]["content"]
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
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1]["content"]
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
    retry_prompt = client.chat.completions.create.call_args_list[1].kwargs["messages"][1]["content"]
    assert "output contains no Telugu characters" in retry_prompt


def test_prose_without_telugu_still_fails_translation_guard(capsys) -> None:
    source = "Please contact the clinic."
    client = mock_client(source, source)

    result = translate_text(source, client=client)

    assert result.text == source
    assert not result.machine_translated
    assert result.needs_translation_review
    assert "output contains no Telugu characters" in (result.review_reason or "")


def test_translation_does_not_require_non_drug_latin_words() -> None:
    assert (
        _translation_failures(
            "Call your clinician in 2 weeks.",
            "2 వారాల్లో వైద్యుడిని సంప్రదించండి.",
        )
        == []
    )


def test_facility_code_and_protected_medication_terms_do_not_trigger_guard() -> None:
    assert (
        _translation_failures(
            "Take Lasix 80 mg daily.",
            "రోజూ ABCD Lasix 80 mg తీసుకోండి.",
            {"Lasix"},
        )
        == []
    )


def test_common_english_words_still_trigger_translation_guard() -> None:
    failures = _translation_failures(
        "Take this medicine twice a day.",
        "ఈ మందు take twice a day.",
    )

    assert failures
    assert "take" in failures[0]
    assert "twice" in failures[0]


def test_plan_items_are_sent_as_one_ordered_batch() -> None:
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
            "lifestyle_advice": [{"text": "Walk daily.", "source_quote": "Walk daily."}],
        },
        context={"source_text": summary},
    )
    assert segments
    inputs = ["రకం 2", "జాగ్రత్త 2", "తదుపరి 2", "నడక"]
    client = mock_client(json.dumps(inputs, ensure_ascii=False))

    translated = translate_plan_items(plan, client=client)

    assert client.chat.completions.create.call_count == 1
    assert translated.model_calls == 1
    assert set(translated) == {
        "diagnosis_summary",
        "medication_frequency:0",
        "medication_food:0",
        "warning:0",
        "follow_up:0",
        "lifestyle_advice:0",
    }
    batch_request = client.chat.completions.create.call_args.kwargs
    assert batch_request["model_role"] == "translation"
    assert batch_request["timeout"].read == 25
    request_items = json.loads(batch_request["messages"][1]["content"].split("\n", 1)[1])
    assert len(request_items) == 4
    assert translated["diagnosis_summary"].text == "రకం 2"
    assert translated["warning:0"].text == "జాగ్రత్త 2"
    assert translated["follow_up:0"].text == "తదుపరి 2"
    assert translated["lifestyle_advice:0"].text == "నడక"


def test_prompt_requests_direct_spoken_telugu_and_render_avoids_formal_terms() -> None:
    from medplain.render_telugu import render_telugu
    from medplain.schema import CarePlan

    summary = "Stable condition. Metformin 500 mg twice daily."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Stable condition.",
                "source_quote": "Stable condition.",
            },
            "medications": [
                {
                    "name": "Metformin",
                    "dose": "500 mg",
                    "frequency": "twice daily",
                    "source_quote": "Metformin 500 mg twice daily.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": summary},
    )
    client = mock_client(
        json.dumps(
            ["మీ ఆరోగ్యం బాగుంది.", "రోజుకు రెండు సార్లు సేవించండి."],
            ensure_ascii=False,
        ),
        "రోజుకు రెండు సార్లు సేవించండి.",
        "రోజుకు రెండు సార్లు",
    )

    translations = translate_plan_items(plan, client=client)
    rendered = render_telugu(plan, translations)
    system_prompt = client.chat.completions.create.call_args_list[0].kwargs["messages"][0][
        "content"
    ]

    assert "మీరు" in system_prompt
    assert "రోగి" in system_prompt
    assert "మందు" in system_prompt
    assert "ఔషధం" in system_prompt
    assert "తినండి" in system_prompt
    assert "సేవించండి" in system_prompt
    medicine_line = next(line for line in rendered.splitlines() if "Metformin" in line)
    assert not medicine_line.removeprefix("- ").startswith("రోగి")
    assert "Metformin 500 mg" in medicine_line
    assert "ఔషధం" not in rendered
    assert "సేవించండి" not in rendered
    assert client.chat.completions.create.call_count == 3


def test_wrong_length_batch_falls_back_to_per_string_calls() -> None:
    from medplain.schema import CarePlan

    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Stable condition.",
                "source_quote": "Stable condition.",
            },
            "medications": [],
            "warnings": [{"text": "Patient is stable.", "source_quote": "Patient is stable."}],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": "Stable condition. Patient is stable."},
    )
    client = mock_client("[]", "తెలుగు", "తెలుగు")

    translated = translate_plan_items(plan, client=client)

    assert client.chat.completions.create.call_count == 3
    assert translated.model_calls == 3
    assert translated["diagnosis_summary"].text == "తెలుగు"
    assert translated["warning:0"].text == "తెలుగు"


def test_second_run_uses_disk_cache_without_translation_calls() -> None:
    from medplain.schema import CarePlan

    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Stable condition.",
                "source_quote": "Stable condition.",
            },
            "medications": [],
            "warnings": [{"text": "Patient is stable.", "source_quote": "Patient is stable."}],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": "Stable condition. Patient is stable."},
    )
    batch_client = mock_client(json.dumps(["స్థిరంగా ఉంది.", "మీరు స్థిరంగా ఉన్నారు."], ensure_ascii=False))

    first_run = translate_plan_items(plan, client=batch_client)
    second_client = MagicMock()
    second_run = translate_plan_items(plan, client=second_client)

    assert batch_client.chat.completions.create.call_count == 1
    assert first_run.model_calls == 1
    assert first_run.cache_hits == 0
    assert second_client.chat.completions.create.call_count == 0
    assert second_run.model_calls == 0
    assert second_run.cache_hits == 2
    assert second_run == first_run


def test_reference_purpose_is_translated_and_rendered_in_telugu() -> None:
    from medplain.render_telugu import render_telugu
    from medplain.schema import CarePlan

    summary = "Type 2 diabetes. Metformin 500 mg twice daily with food."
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
                    "plain_language_purpose": "helps control blood sugar",
                    "source_quote": "Metformin 500 mg twice daily with food.",
                }
            ],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
        },
        context={"source_text": summary},
    )
    client = MagicMock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        ["రకం 2 మధుమేహం.", "రక్తంలో చక్కెరను నియంత్రిస్తుంది"],
                        ensure_ascii=False,
                    )
                )
            )
        ]
    )

    translations = translate_plan_items(plan, client=client)
    rendered = render_telugu(plan, translations)

    assert translations.model_calls == 1
    assert translations["medication_purpose:0"].text == "రక్తంలో చక్కెరను నియంత్రిస్తుంది"
    assert "(రక్తంలో చక్కెరను నియంత్రిస్తుంది)" in rendered


def test_protected_drug_dose_unit_and_doctor_name_are_masked_and_restored() -> None:
    from medplain.render_telugu import render_telugu
    from medplain.schema import CarePlan

    summary = "Type 2 diabetes. Lasix 80 mg every morning. See Dr. Y about Lasix 80 mg in 2 weeks."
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

    def translate_batch(**kwargs: object) -> SimpleNamespace:
        prompt = str(kwargs["messages"][1]["content"])  # type: ignore[index]
        items = json.loads(prompt.split("\n", 1)[1])
        prompts.extend(items)
        outputs = []
        for item in items:
            protected = re.findall(r"⟦KEEP_[A-Z]+⟧", item)
            digits = re.findall(r"\d+", item)
            if "Type 2 diabetes" in item:
                outputs.append("రకం 2 మధుమేహం.")
            else:
                outputs.append("రెండు " + " ".join([*digits, *protected]))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(outputs)))]
        )

    client.chat.completions.create.side_effect = translate_batch

    translations = translate_plan_items(plan, client=client)
    telugu = render_telugu(plan, translations)
    follow_up_prompt = next(prompt for prompt in prompts if "in 2 weeks" in prompt)

    assert client.chat.completions.create.call_count == 1
    assert "Lasix" not in follow_up_prompt
    assert "80 mg" not in follow_up_prompt
    assert "Dr. Y" not in follow_up_prompt
    assert "Lasix" in telugu
    assert "80 mg" in telugu
    assert "Dr. Y" in telugu
    assert "⟦KEEP_" not in telugu


def test_stopped_medicine_translation_preserves_name_dose_and_reason() -> None:
    from medplain.render_telugu import render_telugu
    from medplain.schema import CarePlan

    source = "Hypertension.\nPLEASE STOP:\n- Tab. Aspirin 81 mg - due to bleeding."
    plan = CarePlan.model_validate(
        {
            "diagnosis_summary": {
                "text": "Hypertension.",
                "source_quote": "Hypertension.",
            },
            "medications": [],
            "warnings": [],
            "follow_ups": [],
            "lifestyle_advice": [],
            "stop_medicines": [
                {
                    "text": "Aspirin 81 mg",
                    "source_quote": "- Tab. Aspirin 81 mg - due to bleeding.",
                }
            ],
        },
        context={"source_text": source},
    )
    prompts: list[str] = []
    client = MagicMock()

    def translate_batch(**kwargs: object) -> SimpleNamespace:
        items = json.loads(str(kwargs["messages"][1]["content"]).split("\n", 1)[1])  # type: ignore[index]
        prompts.extend(items)
        outputs = []
        for item in items:
            if "Hypertension" in item:
                outputs.append("అధిక రక్తపోటు.")
            else:
                token = re.search(r"⟦KEEP_[A-Z]+⟧", item)
                assert token is not None
                outputs.append(f"{token.group(0)} రక్తస్రావం కారణంగా ఆపండి.")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(outputs)))]
        )

    client.chat.completions.create.side_effect = translate_batch
    translations = translate_plan_items(plan, client=client)
    rendered = render_telugu(plan, translations)
    stop_prompt = next(prompt for prompt in prompts if "bleeding" in prompt)

    assert "Aspirin" not in stop_prompt
    assert "81 mg" not in stop_prompt
    assert "due to bleeding" in stop_prompt
    assert "ఆపాల్సిన మందులు" in rendered
    assert "Aspirin 81 mg" in rendered
    assert "రక్తస్రావం కారణంగా" in rendered


def test_translation_retries_when_it_introduces_a_second_medicine_dose() -> None:
    from medplain.translate_te import translate_text

    client = MagicMock()
    client.chat.completions.create.side_effect = [
        SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content="⟦KEEP_A⟧ 2.5 mg కాదు, ⟦KEEP_B⟧."))
            ]
        ),
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="⟦KEEP_A⟧ ⟦KEEP_B⟧ తీసుకోండి."))]
        ),
    ]

    result = translate_text(
        "Spironolactone 25 mg daily.",
        protected_terms={"Spironolactone", "25 mg"},
        client=client,
    )

    assert result.machine_translated
    assert not result.needs_translation_review
    assert "2.5 mg" not in result.text
    assert "Spironolactone 25 mg" in result.text
    assert client.chat.completions.create.call_count == 2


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
            "warnings": [{"text": "Seek urgent care.", "source_quote": "Seek urgent care."}],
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
            "instructions": [{"text": "Take a short walk.", "source_quote": "Take a short walk."}],
            "diet": [{"text": "low sugar.", "source_quote": "Diet: low sugar."}],
            "condition_on_discharge": [{"text": "stable.", "source_quote": "Condition: stable."}],
        },
        context={"source_text": summary},
    )
    client = MagicMock()
    prompts: list[str] = []

    def translate_batch(**kwargs: object) -> SimpleNamespace:
        user_content = str(kwargs["messages"][1]["content"])  # type: ignore[index]
        items = json.loads(user_content.split("\n", 1)[1])
        prompts.extend(items)
        outputs = []
        for item in items:
            protected = re.findall(r"⟦KEEP_[A-Z]+⟧", item)
            digits = re.findall(r"\d+", item)
            outputs.append("తెలుగు " + " ".join([*digits, *protected]))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(outputs)))]
        )

    client.chat.completions.create.side_effect = translate_batch

    translations = translate_plan_items(plan, client=client)
    telugu = render_telugu(plan, translations)
    prompted_items = "\n".join(prompts)

    assert client.chat.completions.create.call_count == 1
    assert translations.model_calls == 1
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

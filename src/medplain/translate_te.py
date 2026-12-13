"""Guarded, per-item Telugu translation using an OpenAI-compatible LLM."""

import os
import re
import sys
from collections import Counter
from dataclasses import dataclass

from openai import OpenAI

from medplain.schema import CarePlan

SYSTEM_PROMPT = """Translate this one care-plan item into simple everyday spoken Telugu
(వ్యవహారిక భాష) for a patient's family. Use short sentences and no literary Telugu.
Keep every medicine name, number, dose, unit, and date EXACTLY as written, using the same digits
and English letters. Do not add, remove, or soften anything. If a warning says to seek urgent
care, say it just as strongly. Output only the Telugu text.
"""

_DIGITS = re.compile(r"\d+")
_LATIN_WORDS = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
_TELUGU_CHARACTERS = re.compile(r"[\u0c00-\u0c7f]")
_TELUGU_NUMBER_WORDS = {
    "ఒకటి": 1,
    "రెండు": 2,
    "మూడు": 3,
    "నాలుగు": 4,
    "ఐదు": 5,
    "ఆరు": 6,
    "ఏడు": 7,
    "ఎనిమిది": 8,
    "తొమ్మిది": 9,
    "పది": 10,
    "పదకొండు": 11,
    "పన్నెండు": 12,
}


@dataclass(frozen=True)
class TranslationResult:
    """Translation text and review state for one source item."""

    text: str
    machine_translated: bool
    needs_translation_review: bool


def translation_key(item_type: str, index: int | None = None) -> str:
    """Build a stable key for one free-text plan item."""
    if item_type == "diagnosis_summary":
        return item_type
    if index is None:
        raise ValueError("an index is required for repeated plan items")
    return f"{item_type}:{index}"


def _translation_failures(
    source_text: str,
    translated_text: str,
    keep_words: set[str] | frozenset[str] = frozenset(),
) -> list[str]:
    failures: list[str] = []
    if not translated_text.strip():
        failures.append("translation is empty")
    if not _TELUGU_CHARACTERS.search(translated_text):
        failures.append("output contains no Telugu characters")

    source_digits = Counter(_DIGITS.findall(source_text))
    translated_digits = Counter(_DIGITS.findall(translated_text))
    remaining_digits = source_digits - translated_digits
    telugu_number_counts = Counter(
        _TELUGU_NUMBER_WORDS[word]
        for word in re.findall(r"[\u0c00-\u0c7f]+", translated_text)
        if word in _TELUGU_NUMBER_WORDS
    )
    missing_digits: list[str] = []
    for digit in list(remaining_digits.elements()):
        try:
            number = int(digit)
        except ValueError:
            number = -1
        if number in _TELUGU_NUMBER_WORDS.values() and telugu_number_counts[number]:
            telugu_number_counts[number] -= 1
        else:
            missing_digits.append(digit)
    if missing_digits:
        failures.append(f"missing source digits: {', '.join(missing_digits)}")

    retained_words = {
        word.casefold()
        for word in _LATIN_WORDS.findall(source_text)
        if (
            (any(character.isdigit() for character in word) and not word.isdigit())
            or word.casefold() in keep_words
        )
    }
    source_words = Counter(
        word
        for word in _LATIN_WORDS.findall(source_text)
        if word.casefold() in retained_words
    )
    translated_words = Counter(_LATIN_WORDS.findall(translated_text))
    missing_words = list((source_words - translated_words).elements())
    if missing_words:
        failures.append(f"missing source Latin words: {', '.join(missing_words)}")
    return failures


def translate_text(
    source_text: str,
    *,
    keep_words: set[str] | frozenset[str] | None = None,
    client: OpenAI | None = None,
) -> TranslationResult:
    """Translate a single source sentence, retrying once if a guard check fails."""
    if client is None:
        client = OpenAI(
            base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"),
            api_key=os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "ollama",
        )

    model = os.getenv("LLM_TRANSLATE_MODEL") or os.getenv("LLM_MODEL", "llama3.1:8b")
    user_prompt = f"Translate this single care-plan item:\n{source_text}"

    last_failures: list[str] = []
    content = ""
    for attempt in range(2):
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
        content = response.choices[0].message.content or ""
        normalized_keep_words = {
            word.casefold()
            for keep_word in (keep_words or set())
            for word in _LATIN_WORDS.findall(keep_word)
        }
        failures = _translation_failures(source_text, content, normalized_keep_words)
        if not failures:
            return TranslationResult(content.strip(), True, True)
        last_failures = failures
        if attempt == 0:
            user_prompt += (
                "\n\nThe previous output failed these checks: "
                f"{'; '.join(failures)}. Correct those exact problems and output only "
                "the Telugu text."
            )

    print(
        "Telugu translation guard failed after retry: " + "; ".join(last_failures),
        file=sys.stderr,
    )
    print(f"Last model output: {content}", file=sys.stderr)
    return TranslationResult(source_text, False, True)


def translate_plan_items(
    plan: CarePlan,
    *,
    keep_words: set[str] | frozenset[str] | None = None,
    client: OpenAI | None = None,
) -> dict[str, TranslationResult]:
    """Translate each free-text plan item in its own LLM call."""
    drug_names = {
        word.casefold()
        for medication in plan.medications
        for word in _LATIN_WORDS.findall(medication.name)
    }
    normalized_keep_words = drug_names | {
        word.casefold()
        for keep_word in (keep_words or set())
        for word in _LATIN_WORDS.findall(keep_word)
    }
    translated: dict[str, TranslationResult] = {
        translation_key("diagnosis_summary"): translate_text(
            plan.diagnosis_summary.text,
            keep_words=normalized_keep_words,
            client=client,
        )
    }

    patient_warnings = [warning for warning in plan.warnings if not warning.diagnostic]
    for index, warning in enumerate(patient_warnings):
        translated[translation_key("warning", index)] = translate_text(
            warning.source_quote,
            keep_words=normalized_keep_words,
            client=client,
        )
    for index, follow_up in enumerate(plan.follow_ups):
        translated[translation_key("follow_up", index)] = translate_text(
            follow_up.source_quote,
            keep_words=normalized_keep_words,
            client=client,
        )
    for index, instruction in enumerate(plan.instructions):
        translated[translation_key("instruction", index)] = translate_text(
            instruction.source_quote,
            keep_words=normalized_keep_words,
            client=client,
        )
    for index, advice in enumerate(plan.lifestyle_advice):
        translated[translation_key("lifestyle_advice", index)] = translate_text(
            advice.source_quote,
            keep_words=normalized_keep_words,
            client=client,
        )
    for index, diet in enumerate(plan.diet):
        translated[translation_key("diet", index)] = translate_text(
            diet.source_quote,
            keep_words=normalized_keep_words,
            client=client,
        )
    for index, condition in enumerate(plan.condition_on_discharge):
        translated[translation_key("condition_on_discharge", index)] = translate_text(
            condition.source_quote,
            keep_words=normalized_keep_words,
            client=client,
        )
    return translated

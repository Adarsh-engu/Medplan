"""Guarded, per-item Telugu translation using an OpenAI-compatible LLM."""

import os
import re
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from openai import OpenAI

from medplain.schema import CarePlan
from medplain.telugu_terms import food_phrase, lookup_telugu_phrase

SYSTEM_PROMPT = """Translate this one care-plan item into simple everyday spoken Telugu
(వ్యవహారిక భాష) for a patient's family. Use short sentences and no literary Telugu.
Text between protected-token brackets must be copied exactly; translate all other English words.
Keep every number, medicine name, dose, unit, and doctor name exactly as written. Do not add,
remove, or soften anything. If a warning says to seek urgent care, say it just as strongly.
Output only Telugu text and protected tokens.
"""

_DIGITS = re.compile(r"\d+")
_LATIN_WORDS = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
_UNTRANSLATED_ENGLISH_TERMS = (
    "three times",
    "times a day",
    "as needed",
    "the",
    "and",
    "with",
    "take",
    "daily",
    "your",
    "for",
    "from",
    "after",
    "before",
    "twice",
    "until",
    "then",
    "this",
    "that",
)
_UNTRANSLATED_ENGLISH = re.compile(
    r"(?<![A-Za-z])(?:"
    + "|".join(
        re.escape(term).replace(r"\ ", r"\s+")
        for term in sorted(_UNTRANSLATED_ENGLISH_TERMS, key=len, reverse=True)
    )
    + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_TELUGU_CHARACTERS = re.compile(r"[\u0c00-\u0c7f]")
_PROTECTED_UNITS = re.compile(
    r"\b(?:mcg|mg|kg|g|ml|l|iu|units?|mmhg|meq|mmol|bpm|cm)\b",
    re.IGNORECASE,
)
_DOCTOR_NAME = re.compile(r"\bDr\.?\s+[A-Z][A-Za-z'-]*", re.IGNORECASE)
_DATE = re.compile(r"\b\d{1,4}(?:[/-]\d{1,2}){1,2}\b")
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
    review_reason: str | None = None


def translation_key(item_type: str, index: int | None = None) -> str:
    """Build a stable key for one free-text plan item."""
    if item_type == "diagnosis_summary":
        return item_type
    if index is None:
        raise ValueError("an index is required for repeated plan items")
    return f"{item_type}:{index}"


def translation_review_reasons(
    translations: Mapping[str, TranslationResult] | None,
) -> tuple[str, ...]:
    """Return a short explanation for each item that needs translation review."""
    if translations is None:
        return ()
    return tuple(
        f"{key}: {result.review_reason or 'translation needs review'}"
        for key, result in translations.items()
        if result.needs_translation_review
    )


def _translation_failures(
    source_text: str,
    translated_text: str,
    keep_words: set[str] | frozenset[str] = frozenset(),
) -> list[str]:
    failures: list[str] = []
    normalized_keep_words = {word.casefold() for word in keep_words}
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
            or             word.casefold() in normalized_keep_words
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
    untranslated_terms = []
    for match in _UNTRANSLATED_ENGLISH.finditer(translated_text):
        words = _LATIN_WORDS.findall(match.group(0))
        if any(len(word) >= 2 and word.isupper() for word in words):
            continue
        if all(word.casefold() in normalized_keep_words for word in words):
            continue
        untranslated_terms.append(match.group(0))
    if untranslated_terms:
        failures.append(
            "untranslated English words: "
            + ", ".join(dict.fromkeys(untranslated_terms))
        )
    return failures


def _letter_label(index: int) -> str:
    label = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        label = chr(ord("A") + remainder) + label
    return label


def _mask_protected_terms(
    source_text: str,
    protected_terms: set[str] | frozenset[str],
) -> tuple[str, dict[str, str]]:
    terms = {term for term in protected_terms if term.strip()}
    terms.update(match.group(0) for match in _PROTECTED_UNITS.finditer(source_text))
    terms.update(match.group(0) for match in _DOCTOR_NAME.finditer(source_text))
    terms.update(match.group(0) for match in _DATE.finditer(source_text))
    if not terms:
        return source_text, {}

    alternatives = "|".join(
        re.escape(term) for term in sorted(terms, key=len, reverse=True)
    )
    pattern = re.compile(
        rf"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    replacements: dict[str, str] = {}

    def replace(match: re.Match[str]) -> str:
        token = f"⟦KEEP_{_letter_label(len(replacements) + 1)}⟧"
        replacements[token] = match.group(0)
        return token

    return pattern.sub(replace, source_text), replacements


def _restore_protected_terms(
    text: str,
    replacements: dict[str, str],
) -> tuple[str, list[str]]:
    failures: list[str] = []
    for token, original in replacements.items():
        count = text.count(token)
        if count != 1:
            failures.append(f"protected token missing or repeated: {token}")
        text = text.replace(token, original)
    return text, failures


def _protected_word_set(terms: set[str] | frozenset[str]) -> set[str]:
    return {
        word.casefold()
        for term in terms
        for word in _LATIN_WORDS.findall(term)
    }


def _glossary_result(phrase: str) -> TranslationResult | None:
    translated = lookup_telugu_phrase(phrase)
    if translated is None:
        return None
    return TranslationResult(translated, False, False)


def translate_text(
    source_text: str,
    *,
    keep_words: set[str] | frozenset[str] | None = None,
    protected_terms: set[str] | frozenset[str] | None = None,
    client: OpenAI | None = None,
) -> TranslationResult:
    """Translate a single source sentence, retrying once if a guard check fails."""
    if client is None:
        client = OpenAI(
            base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"),
            api_key=os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "ollama",
        )

    model = os.getenv("LLM_TRANSLATE_MODEL") or os.getenv("LLM_MODEL", "llama3.1:8b")
    all_protected_terms = set(protected_terms or set())
    all_protected_terms.update(keep_words or set())
    masked_source, replacements = _mask_protected_terms(
        source_text,
        all_protected_terms,
    )
    guard_keep_words = _protected_word_set(all_protected_terms)
    guard_keep_words.update(_protected_word_set(set(replacements.values())))
    user_prompt = f"Translate this single care-plan item:\n{masked_source}"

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
        restored_content, token_failures = _restore_protected_terms(content, replacements)
        failures = token_failures + _translation_failures(
            source_text,
            restored_content,
            guard_keep_words,
        )
        if not failures:
            return TranslationResult(restored_content.strip(), True, False)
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
    restored_content, _ = _restore_protected_terms(content, replacements)
    print(f"Last model output: {restored_content}", file=sys.stderr)
    return TranslationResult(
        source_text,
        False,
        True,
        review_reason="; ".join(last_failures),
    )


def translate_plan_items(
    plan: CarePlan,
    *,
    keep_words: set[str] | frozenset[str] | None = None,
    client: OpenAI | None = None,
) -> dict[str, TranslationResult]:
    """Translate each free-text plan item in its own LLM call."""
    protected_terms = {
        term
        for term in [
            *(medication.name for medication in plan.medications),
            *(medication.dose for medication in plan.medications),
            *(keep_words or set()),
        ]
        if term
    }

    def translate_item(item_type: str, phrase: str, index: int | None = None) -> None:
        key = translation_key(item_type, index)
        translated[key] = translate_text(
            phrase,
            keep_words=protected_terms,
            protected_terms=protected_terms,
            client=client,
        )

    def translate_component(item_type: str, phrase: str, index: int) -> None:
        key = translation_key(item_type, index)
        glossary = _glossary_result(phrase)
        translated[key] = (
            glossary
            if glossary is not None
            else translate_text(
                phrase,
                keep_words=protected_terms,
                protected_terms=protected_terms,
                client=client,
            )
        )

    translated: dict[str, TranslationResult] = {}
    translate_item("diagnosis_summary", plan.diagnosis_summary.text)

    for index, medication in enumerate(plan.medications):
        if medication.frequency:
            translate_component(
                "medication_frequency",
                medication.frequency,
                index,
            )
        if medication.route:
            translate_component(
                "medication_route",
                medication.route,
                index,
            )
        if medication.with_food is not None:
            phrase = food_phrase(medication.source_quote)
            if phrase is None:
                translated[translation_key("medication_food", index)] = TranslationResult(
                    "",
                    False,
                    True,
                    review_reason="Food instruction has no source phrase.",
                )
            else:
                translate_component("medication_food", phrase, index)
        duration_phrase = medication.duration_text or (
            f"for {medication.duration_days} days"
            if medication.duration_days is not None
            else None
        )
        if duration_phrase is not None:
            translate_component("medication_duration", duration_phrase, index)

    patient_warnings = [warning for warning in plan.warnings if not warning.diagnostic]
    for index, warning in enumerate(patient_warnings):
        translate_item("warning", warning.source_quote, index)
    for index, follow_up in enumerate(plan.follow_ups):
        translate_item("follow_up", follow_up.source_quote, index)
        normalized_when = " ".join((follow_up.when or "").casefold().split())
        normalized_quote = " ".join(follow_up.source_quote.casefold().split())
        if follow_up.when and normalized_when not in normalized_quote:
            translate_component("follow_up_when", follow_up.when, index)
    for index, instruction in enumerate(plan.instructions):
        translate_item("instruction", instruction.source_quote, index)
    for index, advice in enumerate(plan.lifestyle_advice):
        translate_item("lifestyle_advice", advice.source_quote, index)
    for index, diet in enumerate(plan.diet):
        translate_item("diet", diet.source_quote, index)
    for index, condition in enumerate(plan.condition_on_discharge):
        translate_item("condition_on_discharge", condition.source_quote, index)
    return translated

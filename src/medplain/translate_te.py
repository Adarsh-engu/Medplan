"""Guarded, batched and cached Telugu translation using an OpenAI-compatible LLM."""

import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from openai import OpenAI

from medplain.model import _TRANSLATION_TIMEOUT, CompletionRouter, create_model_client
from medplain.paths import code_root
from medplain.schema import CarePlan
from medplain.telugu_terms import food_phrase, lookup_telugu_phrase

SYSTEM_PROMPT = """Translate this care-plan item into simple everyday spoken Telugu
(వ్యవహారిక భాష) for a patient's family. Address the patient directly as మీరు; never
refer to the patient in the third person as రోగి. Use short spoken sentences, one
instruction per sentence. Prefer everyday words: మందు, తినండి, చూపించండి. Do not use
ఔషధం, సేవించండి, సమర్పించండి, Sanskritised or legal Telugu. Vary the natural closing
verb across medication instructions instead of ending every line the same way.
Text between protected-token brackets must be copied exactly; translate all other English words.
Write natural clinical Telugu of the kind a clinician uses when explaining care to a
patient on a written handout. Say what a Telugu-speaking patient would naturally say about
their own body and their own care; do not render the English word for word, and do not
carry English sentence structure or idiom into the Telugu.
Copy every numeral, dose, unit, and date from the source unchanged into the Telugu output.
Keep all digits exactly as Arabic digits (0-9): never spell them out in Telugu, convert them
to words, omit them, or change their formatting. Keep every medicine name and doctor name
exactly as written. Do not add, remove, or soften anything. If a warning says to seek urgent
care, say it just as strongly.
Spell every Telugu word correctly and in full. Use standard Telugu orthography and check
each word letter by letter before you answer; a word with a missing, extra or swapped
letter is a wrong answer. Never write an English unit of time inside a Telugu
sentence. A duration must read like "3 రోజులు", never "3 days": the number stays a
Western digit and the unit is the Telugu word for it. The same holds for weeks and hours.
Never leave a stray or doubled punctuation mark where two translated parts meet.
For comfort or tolerance advice, use the ordinary Telugu a patient would say, such as
"మీకు వీలైనంత వరకు" for "as much as you can", instead of a literal English clause.
Output only Telugu text and protected tokens.
"""
_BATCH_SYSTEM_PROMPT = """Translate each item into simple everyday spoken Telugu (వ్యవహారిక భాష)
for a patient's family. Address the patient directly as మీరు; never refer to the patient in the
third person as రోగి. Use short spoken sentences, one instruction per sentence. Prefer everyday
words: మందు, తినండి, చూపించండి. Do not use ఔషధం, సేవించండి, సమర్పించండి, Sanskritised or legal
Telugu. Vary the natural closing verb across medication instructions instead of ending every line
the same way. Copy every numeral, dose, unit, and date from the source unchanged into the Telugu
output.
Keep all digits exactly as Arabic digits (0-9): never spell them out in Telugu, convert them
to words, omit them, or change their formatting. Keep every medicine name and doctor name
exactly as written.
Text between protected-token brackets must be copied exactly; translate all other English words.
Write natural clinical Telugu of the kind a clinician uses when explaining care to a
patient on a written handout. Say what a Telugu-speaking patient would naturally say about
their own body and their own care; do not render the English word for word, and do not
carry English sentence structure or idiom into the Telugu.
Do not add, remove, or soften anything. If a warning says to seek urgent care, say it just as
strongly.
Spell every Telugu word correctly and in full. Use standard Telugu orthography and check
each word letter by letter before you answer; a word with a missing, extra or swapped
letter is a wrong answer. Never write an English unit of time inside a Telugu
sentence. A duration must read like "3 రోజులు", never "3 days": the number stays a
Western digit and the unit is the Telugu word for it. The same holds for weeks and hours.
Never leave a stray or doubled punctuation mark where two translated parts meet.
For comfort or tolerance advice, use the ordinary Telugu a patient would say, such as
"మీకు వీలైనంత వరకు" for "as much as you can", instead of a literal English clause.
Return only a JSON array of translated strings, with exactly the same length and order
as the input. No markdown or explanation.
"""

TRANSLATION_CACHE_DIR = code_root() / ".cache" / "translate"

TRANSLATION_LANGUAGE = "te"
_TRANSLATION_PROMPT_VERSION = "spoken-direct-v7"
_BATCH_PROMPT = "Translate each JSON array item in order:\n"

_DIGITS = re.compile(r"\d+")
_DOSE_MENTION = re.compile(
    r"(?<![A-Za-z0-9])(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>mcg|μg|mg|kg|g|ml|iu|units?|puffs?|drops?)\b",
    re.IGNORECASE,
)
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
_FORMAL_TELUGU_TERMS = ("ఔషధం", "సేవించండి", "సమర్పించండి", "రోగి")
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
_PROTECTED_TOKEN = re.compile(r"⟦KEEP_[A-Z]+⟧")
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


class TranslationResults(dict[str, TranslationResult]):
    """Translation mapping annotated with this summary's model/cache counts."""

    def __init__(self) -> None:
        super().__init__()
        self.model_calls = 0
        self.cache_hits = 0
@dataclass(frozen=True)
class _TranslationJob:
    key: str
    phrase: str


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
    if _needs_translation(source_text, keep_words) and not _TELUGU_CHARACTERS.search(
        translated_text
    ):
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

    source_doses = {
        (
            match.group("number").replace(",", "").casefold(),
            match.group("unit").casefold(),
        )
        for match in _DOSE_MENTION.finditer(source_text)
    }
    introduced_doses = [
        match.group(0)
        for match in _DOSE_MENTION.finditer(translated_text)
        if (
            match.group("number").replace(",", "").casefold(),
            match.group("unit").casefold(),
        )
        not in source_doses
    ]
    if introduced_doses:
        failures.append(f"introduced dose(s) not present in source: {', '.join(introduced_doses)}")

    retained_words = {
        word.casefold()
        for word in _LATIN_WORDS.findall(source_text)
        if (
            (any(character.isdigit() for character in word) and not word.isdigit())
            or word.casefold() in normalized_keep_words
        )
    }
    source_words = Counter(
        word for word in _LATIN_WORDS.findall(source_text) if word.casefold() in retained_words
    )
    translated_words = Counter(_LATIN_WORDS.findall(translated_text))
    missing_words = list((source_words - translated_words).elements())
    if missing_words:
        failures.append(f"missing source Latin words: {', '.join(missing_words)}")
    formal_terms = [term for term in _FORMAL_TELUGU_TERMS if term in translated_text]
    if formal_terms:
        failures.append("formal or third-person Telugu: " + ", ".join(formal_terms))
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
            "untranslated English words: " + ", ".join(dict.fromkeys(untranslated_terms))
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

    alternatives = "|".join(re.escape(term) for term in sorted(terms, key=len, reverse=True))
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


def _needs_translation(
    source_text: str,
    protected_terms: set[str] | frozenset[str] = frozenset(),
) -> bool:
    """Return whether any source prose remains after removing protected and numeric text.

    A duration like "3 days" is prose: the unit still has to be written in Telugu,
    so it is sent to the model like any other phrase instead of being passed through.
    """
    masked_source, _ = _mask_protected_terms(source_text, protected_terms)
    remaining = _PROTECTED_TOKEN.sub(" ", masked_source)
    remaining = re.sub(r"[\d\W_]+", " ", remaining)
    return re.search(r"[A-Za-z]", remaining) is not None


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
    return {word.casefold() for term in terms for word in _LATIN_WORDS.findall(term)}


def _cache_path(source_text: str, language_code: str = TRANSLATION_LANGUAGE) -> Path:
    digest = hashlib.sha256(
        f"{language_code}\0{_TRANSLATION_PROMPT_VERSION}\0{source_text}".encode("utf-8")
    ).hexdigest()
    return TRANSLATION_CACHE_DIR / f"{digest}.json"


def _read_cached_translation(source_text: str) -> TranslationResult | None:
    path = _cache_path(source_text)
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        return None

    if not isinstance(cached, dict):
        return None
    text = cached.get("text")
    machine_translated = cached.get("machine_translated")
    if not isinstance(text, str) or not isinstance(machine_translated, bool):
        return None
    return TranslationResult(text, machine_translated, False)


def _write_cached_translation(source_text: str, result: TranslationResult) -> None:
    path = _cache_path(source_text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "text": result.text,
                "machine_translated": result.machine_translated,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _translation_request_options(
    client: OpenAI | CompletionRouter,
) -> dict[str, object]:
    options: dict[str, object] = {"timeout": _TRANSLATION_TIMEOUT}
    if isinstance(client, OpenAI):
        options["model"] = os.getenv("LLM_TRANSLATE_MODEL") or os.getenv(
            "LLM_MODEL",
            "llama3.1:8b",
        )
    else:
        options["model_role"] = "translation"
    return options


def _translate_one(
    source_text: str,
    *,
    keep_words: set[str] | frozenset[str],
    client: OpenAI | CompletionRouter,
    on_model_call: Callable[[], None] | None = None,
) -> TranslationResult:
    all_protected_terms = set(keep_words)
    masked_source, replacements = _mask_protected_terms(
        source_text,
        all_protected_terms,
    )
    guard_keep_words = _protected_word_set(all_protected_terms)
    guard_keep_words.update(_protected_word_set(set(replacements.values())))
    failures: list[str] = []
    restored_content = ""
    for attempt in range(2):
        if on_model_call is not None:
            on_model_call()
        response = client.chat.completions.create(
            **_translation_request_options(client),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Translate this single care-plan item:\n{masked_source}"
                    + (
                        "\n\nThe previous output failed these checks: "
                        f"{'; '.join(failures)}. Correct those exact problems and output only "
                        "the Telugu text."
                        if failures
                        else ""
                    ),
                },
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

    print(
        "Telugu translation guard failed after retry: " + "; ".join(failures),
        file=sys.stderr,
    )
    print(f"Last model output: {restored_content}", file=sys.stderr)
    return TranslationResult(
        source_text,
        False,
        True,
        review_reason="; ".join(failures),
    )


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
    client: OpenAI | CompletionRouter | None = None,
    on_model_call: Callable[[], None] | None = None,
) -> TranslationResult:
    """Translate a single source sentence, retrying once if a guard check fails."""
    all_protected_terms = set(protected_terms or set())
    all_protected_terms.update(keep_words or set())
    if not _needs_translation(source_text, all_protected_terms):
        return TranslationResult(source_text, False, False)
    if client is None:
        client = create_model_client()
    return _translate_one(
        source_text,
        keep_words=all_protected_terms,
        client=client,
        on_model_call=on_model_call,
    )


def translate_plan_items(
    plan: CarePlan,
    *,
    keep_words: set[str] | frozenset[str] | None = None,
    client: OpenAI | CompletionRouter | None = None,
) -> TranslationResults:
    """Translate all uncached plan items in one batch, with guarded fallbacks."""
    if client is None:
        client = create_model_client()
    protected_terms = {
        term
        for term in [
            *(medication.name for medication in plan.medications),
            *(medication.dose for medication in plan.medications),
            *(item.text for item in plan.stop_medicines),
            *(keep_words or set()),
        ]
        if term
    }
    translated = TranslationResults()
    jobs: list[_TranslationJob] = []

    def translate_item(item_type: str, phrase: str, index: int | None = None) -> None:
        jobs.append(_TranslationJob(translation_key(item_type, index), phrase))

    def translate_component(item_type: str, phrase: str, index: int) -> None:
        glossary = _glossary_result(phrase)
        key = translation_key(item_type, index)
        if glossary is not None:
            translated[key] = glossary
        else:
            jobs.append(_TranslationJob(key, phrase))

    translate_item("diagnosis_summary", plan.diagnosis_summary.text)

    for index, medication in enumerate(plan.medications):
        if medication.plain_language_purpose:
            translate_item(
                "medication_purpose",
                medication.plain_language_purpose,
                index,
            )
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
            f"for {medication.duration_days} days" if medication.duration_days is not None else None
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
    for index, item in enumerate(plan.wound_care):
        translate_item("wound_care", item.source_quote, index)
    for index, advice in enumerate(plan.lifestyle_advice):
        translate_item("lifestyle_advice", advice.source_quote, index)
    for index, diet in enumerate(plan.diet):
        translate_item("diet", diet.source_quote, index)
    for index, condition in enumerate(plan.condition_on_discharge):
        translate_item("condition_on_discharge", condition.source_quote, index)
    for index, stopped_medicine in enumerate(plan.stop_medicines):
        translate_item("stop_medicine", stopped_medicine.source_quote, index)
    for index, allergy in enumerate(plan.allergies):
        translate_item("allergy", allergy.source_quote, index)
    for index, restriction in enumerate(plan.restrictions):
        translate_item("restriction", restriction.source_quote, index)

    jobs_by_source: dict[str, list[_TranslationJob]] = {}
    for job in jobs:
        jobs_by_source.setdefault(job.phrase, []).append(job)

    pending_sources: list[str] = []
    for phrase, source_jobs in jobs_by_source.items():
        if not _needs_translation(phrase, protected_terms):
            result = TranslationResult(phrase, False, False)
            for job in source_jobs:
                translated[job.key] = result
            continue
        cached = _read_cached_translation(phrase)
        if cached is None:
            pending_sources.append(phrase)
            continue
        translated.cache_hits += 1
        for job in source_jobs:
            translated[job.key] = cached

    def record_model_call() -> None:
        translated.model_calls += 1

    def cache_and_assign(phrase: str, result: TranslationResult) -> None:
        if not result.needs_translation_review:
            _write_cached_translation(phrase, result)
        for job in jobs_by_source[phrase]:
            translated[job.key] = result

    if pending_sources:
        masked_sources = [
            _mask_protected_terms(phrase, protected_terms) for phrase in pending_sources
        ]
        record_model_call()
        response = client.chat.completions.create(
            **_translation_request_options(client),
            messages=[
                {"role": "system", "content": _BATCH_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": _BATCH_PROMPT
                    + json.dumps(
                        [masked for masked, _ in masked_sources],
                        ensure_ascii=False,
                    ),
                },
            ],
            temperature=0,
        )
        content = response.choices[0].message.content or ""
        try:
            batch_outputs = json.loads(content) if isinstance(content, str) else None
        except (json.JSONDecodeError, TypeError):
            batch_outputs = None
        if (
            not isinstance(batch_outputs, list)
            or len(batch_outputs) != len(pending_sources)
            or any(not isinstance(output, str) for output in batch_outputs)
        ):
            batch_outputs = None

        if batch_outputs is None:
            for phrase in pending_sources:
                result = translate_text(
                    phrase,
                    keep_words=protected_terms,
                    protected_terms=protected_terms,
                    client=client,
                    on_model_call=record_model_call,
                )
                cache_and_assign(phrase, result)
        else:
            for phrase, output, (_, replacements) in zip(
                pending_sources,
                batch_outputs,
                masked_sources,
                strict=True,
            ):
                restored, token_failures = _restore_protected_terms(output, replacements)
                guard_keep_words = _protected_word_set(protected_terms)
                guard_keep_words.update(_protected_word_set(set(replacements.values())))
                failures = token_failures + _translation_failures(
                    phrase,
                    restored,
                    guard_keep_words,
                )
                result = (
                    TranslationResult(restored.strip(), True, False)
                    if not failures
                    else translate_text(
                        phrase,
                        keep_words=protected_terms,
                        protected_terms=protected_terms,
                        client=client,
                        on_model_call=record_model_call,
                    )
                )
                cache_and_assign(phrase, result)
    return translated

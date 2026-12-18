"""Transparent linguistic readability assessment for patient-facing English and Telugu plans.

Note: These metrics assess linguistic readability only (sentence length, word complexity,
abbreviations, and untranslated text). They do NOT measure medical accuracy or safety.
"""

from __future__ import annotations

import re
from typing import Any

_EN_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*|\d+(?:\.\d+)?")
_VOWEL_GROUP = re.compile(r"[aeiouy]+", re.IGNORECASE)
_ANY_WORD = re.compile(r"[\u0c00-\u0c7fA-Za-z0-9]+(?:['’\-/][\u0c00-\u0c7fA-Za-z0-9]+)*")
_TELUGU_WORD = re.compile(r"[\u0c00-\u0c7f]+")
_TELUGU_AKSHARA = re.compile(
    r"(?:[\u0C05-\u0C14]|[\u0C15-\u0C39](?:\u0C4D[\u0C15-\u0C39])*)"
    r"[\u0C3E-\u0C4C\u0C01-\u0C03\u0C55\u0C56\u0C62\u0C63]?"
)
_CLINICAL_ABBREVIATIONS = re.compile(
    r"\b(?:OD|BD|BID|TDS|TID|QID|HS|PRN|SOS|PO|IV|IM|SC|NPO|NBM|STAT|q\d+h)\b"
)
_EN_JARGON_TERMS = {
    "ambulation",
    "analgesia",
    "analgesic",
    "anticoagulant",
    "appendectomy",
    "comorbidity",
    "dyspnea",
    "hyperglycemia",
    "hypertension",
    "hypoglycemia",
    "hypothyroidism",
    "laparoscopic",
    "postoperative",
    "prophylaxis",
    "subcutaneous",
}
_TE_FORMAL_TERMS = {
    "ఔషధం": "మందు",
    "సేవించండి": "తీసుకోండి",
    "సమర్పించండి": "చూపించండి",
    "రోగి": "మీరు",
    "చికిత్సాలయం": "ఆసుపత్రి",
}
_TE_UNTRANSLATED_CUES = re.compile(
    r"\b(?:twice daily|once daily|three times|as needed|with food|without food|"
    r"take|avoid|continue|stop taking|follow[\s-]*up|seek urgent|call your doctor|"
    r"chest pain|breathing difficulty|morning|afternoon|night|empty stomach)\b",
    re.IGNORECASE,
)

READABILITY_DISCLAIMER = (
    "Measures linguistic readability only — not medical accuracy, completeness, or clinical safety."
)


def _syllable_count(word: str) -> int:
    normalized = re.sub(r"[^a-z]", "", word.casefold())
    if not normalized:
        return 0
    count = len(_VOWEL_GROUP.findall(normalized))
    if normalized.endswith("e") and not normalized.endswith(("le", "ye")) and count > 1:
        count -= 1
    if normalized.endswith("le") and len(normalized) > 2 and normalized[-3] not in "aeiouy":
        count += 1
    return max(1, count)


def _flesch_kincaid_grade(text: str) -> float:
    words = [word for word in _EN_WORD.findall(text) if any(char.isalpha() for char in word)]
    if not words:
        return 0.0
    sentence_count = max(1, len(re.findall(r"[.!?]+", text)))
    syllables = sum(_syllable_count(word) for word in words)
    grade = 0.39 * len(words) / sentence_count + 11.8 * syllables / len(words) - 15.59
    return round(grade, 2)


def _split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for raw_line in text.splitlines():
        cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", raw_line).strip()
        if not cleaned:
            continue
        for part in re.split(r"(?<=[.!?।॥])\s+", cleaned):
            item = part.strip()
            if item:
                sentences.append(item)
    return sentences


def assess_english_readability(text: str) -> dict[str, Any]:
    """Compute transparent Flesch-Kincaid grade and English clarity flags."""
    sentences = _split_sentences(text)
    alpha_words = [word for word in _EN_WORD.findall(text) if any(ch.isalpha() for ch in word)]
    word_count = len(alpha_words)
    sentence_count = max(1, len(sentences))
    syllables = sum(_syllable_count(word) for word in alpha_words)
    grade = _flesch_kincaid_grade(text)

    flags: list[dict[str, str]] = []

    long_sentences = [
        sentence
        for sentence in sentences
        if len([w for w in _EN_WORD.findall(sentence) if any(c.isalpha() for c in w)]) > 20
    ]
    if long_sentences:
        preview = long_sentences[0][:90].rstrip() + ("…" if len(long_sentences[0]) > 90 else "")
        flags.append(
            {
                "category": "long_sentence",
                "message": f"{len(long_sentences)} long sentence(s) over 20 words",
                "detail": preview,
            }
        )

    abbreviations = list(dict.fromkeys(_CLINICAL_ABBREVIATIONS.findall(text)))
    if abbreviations:
        flags.append(
            {
                "category": "unclear_abbreviation",
                "message": "Clinical abbreviation(s) may be unclear to patients",
                "detail": ", ".join(abbreviations[:6]),
            }
        )

    jargon_found = list(
        dict.fromkeys(
            word
            for word in alpha_words
            if word.casefold() in _EN_JARGON_TERMS
            or (_syllable_count(word) >= 4 and len(word) >= 10)
        )
    )
    if jargon_found:
        flags.append(
            {
                "category": "complex_terminology",
                "message": "Multi-syllable or clinical term(s) may need plain explanation",
                "detail": ", ".join(jargon_found[:6]),
            }
        )

    if grade <= 6.0 and not flags:
        rating = "Easy to read"
    elif grade <= 8.5 and len(flags) <= 1:
        rating = "Moderate"
    else:
        rating = "Needs simplification"

    return {
        "language": "en",
        "language_label": "English",
        "method": "Flesch-Kincaid Grade Level + sentence/jargon checks",
        "formula": "0.39 × (words / sentences) + 11.8 × (syllables / words) − 15.59",
        "score_label": "FK Grade",
        "score": grade,
        "rating": rating,
        "stats": {
            "word_count": word_count,
            "sentence_count": len(sentences),
            "avg_words_per_sentence": round(word_count / sentence_count, 1) if word_count else 0.0,
            "avg_syllables_per_word": round(syllables / word_count, 2) if word_count else 0.0,
        },
        "flags": flags,
        "disclaimer": READABILITY_DISCLAIMER,
    }


def count_telugu_aksharas(word: str) -> int:
    """Count Telugu orthographic syllable units (aksharas), never English syllables."""
    return len(_TELUGU_AKSHARA.findall(word))


def assess_telugu_readability(text: str) -> dict[str, Any]:
    """Assess Telugu readability using Telugu akshara/sentence heuristics (never FK English)."""
    sentences = _split_sentences(text)
    all_words = _ANY_WORD.findall(text)
    telugu_tokens = _TELUGU_WORD.findall(text)

    if not telugu_tokens:
        return {
            "language": "te",
            "language_label": "Telugu (తెలుగు)",
            "method": "Telugu Akshara & Sentence Heuristic (not Flesch-Kincaid)",
            "formula": (
                "Average sentence length + aksharas per Telugu word + "
                "register/untranslated checks"
            ),
            "score_label": "Complexity index",
            "score": None,
            "rating": "No Telugu text",
            "stats": {
                "word_count": len(all_words),
                "telugu_word_count": 0,
                "sentence_count": len(sentences),
                "avg_words_per_sentence": 0.0,
                "avg_aksharas_per_word": 0.0,
            },
            "flags": [
                {
                    "category": "missing_telugu",
                    "message": "No Telugu script content detected",
                    "detail": "Run contains English/Latin characters only.",
                }
            ],
            "disclaimer": READABILITY_DISCLAIMER,
        }

    aksharas = sum(count_telugu_aksharas(token) for token in telugu_tokens)
    word_count = len(all_words)
    sentence_count = max(1, len(sentences))
    avg_sentence_words = word_count / sentence_count if word_count else 0.0
    avg_aksharas = aksharas / len(telugu_tokens)
    # Heuristic readability complexity index (~3–5 easy, 5–8 moderate, >8 dense).
    complexity_index = round(0.28 * avg_sentence_words + 0.85 * avg_aksharas, 2)

    flags: list[dict[str, str]] = []

    long_sentences = [
        sentence for sentence in sentences if len(_ANY_WORD.findall(sentence)) > 18
    ]
    if long_sentences:
        preview = long_sentences[0][:90].rstrip() + ("…" if len(long_sentences[0]) > 90 else "")
        flags.append(
            {
                "category": "long_sentence",
                "message": f"{len(long_sentences)} long Telugu instruction line(s) (>18 words)",
                "detail": preview,
            }
        )

    long_telugu_words = list(
        dict.fromkeys(token for token in telugu_tokens if count_telugu_aksharas(token) >= 7)
    )
    if long_telugu_words:
        flags.append(
            {
                "category": "complex_telugu_word",
                "message": "Long compound Telugu word(s) (>= 7 aksharas)",
                "detail": ", ".join(long_telugu_words[:6]),
            }
        )

    formal_found = [
        f"{formal} -> {simple}"
        for formal, simple in _TE_FORMAL_TERMS.items()
        if formal in text
    ]
    if formal_found:
        flags.append(
            {
                "category": "formal_register",
                "message": "Formal/Sanskritised Telugu terms; everyday spoken Telugu is preferred",
                "detail": ", ".join(formal_found[:5]),
            }
        )

    untranslated = list(dict.fromkeys(_TE_UNTRANSLATED_CUES.findall(text)))
    if untranslated:
        flags.append(
            {
                "category": "untranslated_english",
                "message": "Untranslated English instruction phrase(s) remain in Telugu output",
                "detail": ", ".join(untranslated[:6]),
            }
        )

    abbreviations = list(dict.fromkeys(_CLINICAL_ABBREVIATIONS.findall(text)))
    if abbreviations:
        flags.append(
            {
                "category": "unclear_abbreviation",
                "message": "Clinical abbreviation(s) may be unclear to patients",
                "detail": ", ".join(abbreviations[:6]),
            }
        )

    if any(
        flag["category"] in {"untranslated_english", "unclear_abbreviation"}
        for flag in flags
    ) or complexity_index > 8.0:
        rating = "Needs simplification"
    elif complexity_index <= 5.5 and not flags:
        rating = "Easy to read"
    else:
        rating = "Moderate"

    return {
        "language": "te",
        "language_label": "Telugu (తెలుగు)",
        "method": "Telugu Akshara & Sentence Heuristic (not Flesch-Kincaid)",
        "formula": "0.28 × (words / sentences) + 0.85 × (aksharas / Telugu words)",
        "score_label": "Clarity index",
        "score": complexity_index,
        "rating": rating,
        "stats": {
            "word_count": word_count,
            "telugu_word_count": len(telugu_tokens),
            "sentence_count": len(sentences),
            "avg_words_per_sentence": round(avg_sentence_words, 1),
            "avg_aksharas_per_word": round(avg_aksharas, 2),
        },
        "flags": flags,
        "disclaimer": READABILITY_DISCLAIMER,
    }

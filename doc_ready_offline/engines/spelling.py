"""General-purpose offline spelling and contextual word-choice checks.

This module is intentionally independent of document-format profiles and training
samples. It uses the bundled pyspellchecker English word frequency data plus a
small set of high-confidence, reusable contextual-confusion patterns.
"""
from __future__ import annotations

import re
from typing import Any

from spellchecker import SpellChecker


# Shared checker: loading a word here does not make a profile or sample a
# prerequisite for spelling detection. These are domain terms, identifiers,
# and common technology names that should not be treated as ordinary typos.
SPELL_CHECKER = SpellChecker()
SPELL_CHECKER.word_frequency.load_words(
    {
        "drdo", "hemrl", "docready", "specguard", "aerodynamics",
        "thermodynamics", "metrology", "spectroscopy", "electromagnetic",
        "calibration", "parameter", "parameters", "algorithm", "algorithms",
        "configuration", "configurations", "methodology", "characterization",
        "optimization", "normalization", "serialization", "deserialization",
        "pythonic", "numpy", "pandas", "fastapi", "pydantic", "sqlalchemy",
        "pytest", "javascript", "typescript", "pyspellchecker", "unicode",
        "protobuf", "matplotlib", "scipy", "scikit", "json", "yaml", "toml",
        "csv", "xlsx", "docx", "pdf", "api", "apis", "http", "https",
        "sqlite", "postgresql", "mysql", "uvicorn", "starlette",
    }
)

# Contextual confusions are intentionally conservative. A word can be valid
# in the dictionary and still be wrong in a particular construction.
_CONTEXT_RULES: tuple[tuple[re.Pattern[str], str, str, str], ...] = (
    (
        re.compile(r"\\byour(?=\\s+welcome\\b)", re.I),
        "you're", "High",
        "The conventional response is 'you're welcome' (you are welcome).",
    ),
    (
        re.compile(r"\\bits(?=\\s+(?:a|an)\\b)", re.I),
        "it's", "High",
        "Use 'it's' for 'it is' before an article in this construction.",
    ),
    (
        re.compile(r"\\bto(?=\\s+(?:many|much|few|little)\\b)", re.I),
        "too", "High",
        "Use 'too' to mean 'excessively' or 'more than desired'.",
    ),
    (
        re.compile(r"\\b((?:is|are|was|were|comes|came|obtained|derived|taken|collected|downloaded|extracted)\\s+)form(?=\\s+(?:the|a|an|this|that|these|those|our|their)\\b)", re.I),
        "{prefix}from", "Medium",
        "This sentence construction likely requires the preposition 'from', not the noun 'form'.",
    ),
    (
        re.compile(r"\\bpubic(?=\\s+(?:area|access|notice|domain|key|interface|information|website|facing)\\b)", re.I),
        "public", "High",
        "In this context, 'public' is likely intended; 'pubic' has a different meaning.",
    ),
    (
        re.compile(r"\\b(could|would|should)\\s+of\\b", re.I),
        "{modal} have", "High",
        "The standard construction is 'could/would/should have', not 'of'.",
    ),
)


def _preserve_case(source: str, replacement: str) -> str:
    if source.isupper():
        return replacement.upper()
    if source.istitle():
        return replacement.capitalize()
    return replacement


def check_spelling(text: str, checker: SpellChecker | None = None) -> list[dict[str, Any]]:
    """Return spelling and high-confidence contextual-word findings for text.

    Findings contain start/end offsets, original text, suggested replacement,
    confidence, and an explanation. No format profile or training corpus is
    read or required.
    """
    if not text:
        return []

    dictionary = checker or SPELL_CHECKER
    findings: list[dict[str, Any]] = []
    occupied: list[tuple[int, int]] = []

    def add(start: int, end: int, original: str, suggestion: str,
            confidence: str, reason: str) -> None:
        if any(start < used_end and end > used_start for used_start, used_end in occupied):
            return
        if original.casefold() == suggestion.casefold():
            return
        occupied.append((start, end))
        findings.append({
            "start": start,
            "end": end,
            "original": original,
            "suggestion": suggestion,
            "confidence": confidence,
            "reason": reason,
        })

    # First catch valid dictionary words used in recognisable wrong contexts.
    for pattern, replacement, confidence, reason in _CONTEXT_RULES:
        for match in pattern.finditer(text):
            original = match.group(0)
            if replacement == "{prefix}from":
                suggestion = match.group(1) + "from"
            elif replacement == "{modal} have":
                suggestion = match.group(1) + " have"
            else:
                suggestion = _preserve_case(original, replacement)
            add(match.start(), match.end(), original, suggestion, confidence, reason)

    # Then check every ordinary English token, regardless of whether it ever
    # appeared in a training/profile sample. Ignore acronyms and identifiers.
    token_pattern = re.compile(r"(?<![\w'-])[A-Za-z]{3,}(?:'[A-Za-z]+)?(?![\w'-])")
    for match in token_pattern.finditer(text):
        start, end = match.span()
        if any(start < used_end and end > used_start for used_start, used_end in occupied):
            continue

        word = match.group(0)
        if word.isupper():
            continue

        normalized = word.casefold()
        if dictionary.known([normalized]):
            continue

        candidate = dictionary.correction(normalized)
        if not candidate or candidate.casefold() == normalized:
            continue

        # Do not emit a suggestion unless the replacement is itself in the
        # dictionary. This avoids returning arbitrary generated strings.
        if not dictionary.known([candidate.casefold()]):
            continue

        suggestion = _preserve_case(word, candidate)
        add(start, end, word, suggestion, "Medium",
            f"Possible spelling error in an unrecognised English word. Suggested correction: '{suggestion}'. Verify technical names and proper nouns.")

    findings.sort(key=lambda item: (item["start"], item["end"]))
    return findings


"""General-purpose offline spelling and contextual word-choice checks.

Independent of document profiles and training samples.
Uses bundled pyspellchecker data and conservative contextual rules.
"""
from __future__ import annotations

import re
from typing import Any

from spellchecker import SpellChecker


# General English dictionary with reusable technical vocabulary.
SPELL_CHECKER = SpellChecker()

SPELL_CHECKER.word_frequency.load_words({
    # DRDO and project terminology
    "drdo", "hemrl", "docready", "specguard",
    "aerodynamics", "thermodynamics", "metrology",
    "spectroscopy", "electromagnetic", "calibration",
    "calibrated", "calibrating", "instrumentation",
    "measurement", "measurements", "measurable",
    "parameter", "parameters", "methodology",
    "characterization", "optimization", "normalization",
    "serialization", "deserialization", "specification",
    "specifications", "verification", "validation",
    "experimental", "experimentalist", "apparatus",
    "laboratory", "laboratories", "prototype",
    "prototypes", "subsystem", "subsystems",

    # Scientific and engineering vocabulary
    "spectrometer", "spectrometers", "thermocouple",
    "thermocouples", "accelerometer", "accelerometers",
    "oscilloscope", "oscilloscopes", "transducer",
    "transducers", "sensor", "sensors", "actuator",
    "actuators", "waveform", "waveforms", "frequency",
    "frequencies", "amplitude", "amplitudes",
    "wavelength", "wavelengths", "conductivity",
    "resistivity", "permittivity", "dielectric",
    "electrochemical", "electrothermal",
    "microcontroller", "microprocessor",
    "semiconductor", "semiconductors",
    "nanotechnology", "microelectronics",
    "tensile", "compressive", "elongation",
    "hardness", "ductility", "fatigue",
    "corrosion", "oxidation", "metallurgical",
    "dimensional", "tolerance", "tolerances",
    "uncertainty", "repeatability", "reproducibility",

    # Programming and technology
    "algorithm", "algorithms", "configuration",
    "configurations", "pythonic", "numpy", "pandas",
    "fastapi", "pydantic", "sqlalchemy", "pytest",
    "javascript", "typescript", "pyspellchecker",
    "unicode", "protobuf", "matplotlib", "scipy",
    "scikit", "json", "yaml", "toml", "csv", "xlsx",
    "docx", "pdf", "api", "apis", "http", "https",
    "sqlite", "postgresql", "mysql", "uvicorn",
    "starlette", "python", "database", "databases",
})


# Case-sensitive scientific units.
# These must not be converted into ordinary English suggestions.
TECHNICAL_UNITS = {
    "Pa", "kPa", "MPa", "GPa",
    "N", "kN", "MN",
    "Nm", "kNm",
    "J", "kJ", "MJ",
    "W", "mW", "kW", "MW",
    "V", "mV", "kV",
    "A", "mA", "kA",
    "Hz", "kHz", "MHz", "GHz",
    "m", "mm", "cm", "km",
    "mg", "g", "kg", "mg/L",
    "mL", "L", "mol", "mmol",
    "rpm", "dB", "dBm",
    "°C", "°F", "K",
    "Ohm", "ohm",
}


# Conservative contextual word-choice rules.
_CONTEXT_RULES: tuple[
    tuple[re.Pattern[str], str, str, str], ...
] = (
    (
        re.compile(r"\byour(?=\s+welcome\b)", re.I),
        "you're",
        "High",
        "The conventional response is 'you're welcome' (you are welcome).",
    ),
    (
        re.compile(r"\bits(?=\s+(?:a|an)\b)", re.I),
        "it's",
        "High",
        "Use 'it's' for 'it is' before an article in this construction.",
    ),
    (
        re.compile(r"\bto(?=\s+(?:many|much|few|little)\b)", re.I),
        "too",
        "High",
        "Use 'too' to mean excessively or more than desired.",
    ),
    (
        re.compile(
            r"\b((?:is|are|was|were|comes|came|obtained|derived|"
            r"taken|collected|downloaded|extracted)\s+)"
            r"form(?=\s+(?:the|a|an|this|that|these|those|our|their)\b)",
            re.I,
        ),
        "{prefix}from",
        "Medium",
        "This construction likely requires 'from', not 'form'.",
    ),
    (
        re.compile(
            r"\bpubic(?=\s+(?:area|access|notice|domain|key|"
            r"interface|information|website|facing)\b)",
            re.I,
        ),
        "public",
        "High",
        "In this context, 'public' is likely intended.",
    ),
    (
        re.compile(r"\b(could|would|should)\s+of\b", re.I),
        "{modal} have",
        "High",
        "The standard construction is 'could/would/should have'.",
    ),
)


def _preserve_case(source: str, replacement: str) -> str:
    if source.isupper():
        return replacement.upper()

    if source.istitle():
        return replacement.capitalize()

    return replacement


def check_spelling(
    text: str,
    checker: SpellChecker | None = None,
) -> list[dict[str, Any]]:
    """Return spelling and contextual-word findings.

    Findings contain:
    start, end, original, suggestion, confidence and reason.

    No document profile or training corpus is required.
    """

    if not text:
        return []

    dictionary = checker or SPELL_CHECKER

    findings: list[dict[str, Any]] = []
    occupied: list[tuple[int, int]] = []

    def add(
        start: int,
        end: int,
        original: str,
        suggestion: str,
        confidence: str,
        reason: str,
    ) -> None:

        if any(
            start < used_end and end > used_start
            for used_start, used_end in occupied
        ):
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

    # 1. Contextual word-choice checks.
    for pattern, replacement, confidence, reason in _CONTEXT_RULES:

        for match in pattern.finditer(text):

            original = match.group(0)

            if replacement == "{prefix}from":
                suggestion = match.group(1) + "from"

            elif replacement == "{modal} have":
                suggestion = match.group(1) + " have"

            else:
                suggestion = _preserve_case(
                    original,
                    replacement,
                )

            add(
                match.start(),
                match.end(),
                original,
                suggestion,
                confidence,
                reason,
            )

    # 2. General dictionary spelling detection.
    # Independent of profiles and training samples.
    token_pattern = re.compile(
        r"(?<![\w'-])[A-Za-z]{3,}(?:'[A-Za-z]+)?(?![\w'-])"
    )

    for match in token_pattern.finditer(text):

        start, end = match.span()

        # Avoid overlapping contextual findings.
        if any(
            start < used_end and end > used_start
            for used_start, used_end in occupied
        ):
            continue

        word = match.group(0)

        # Protect uppercase acronyms.
        if word.isupper():
            continue

        # Protect case-sensitive technical units.
        if word in TECHNICAL_UNITS:
            continue

        normalized = word.casefold()

        # Already recognised by dictionary.
        if dictionary.known([normalized]):
            continue

        candidate = dictionary.correction(normalized)

        if not candidate:
            continue

        if candidate.casefold() == normalized:
            continue

        # Replacement must itself be a valid dictionary word.
        if not dictionary.known([candidate.casefold()]):
            continue

        suggestion = _preserve_case(word, candidate)

        add(
            start,
            end,
            word,
            suggestion,
            "Medium",
            (
                "Possible spelling error in an unrecognised English word. "
                f"Suggested correction: '{suggestion}'. "
                "Verify technical names and proper nouns."
            ),
        )

    findings.sort(
        key=lambda item: (item["start"], item["end"])
    )

    return findings

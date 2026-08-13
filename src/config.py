"""
config.py
---------
Central configuration for the PII Redaction Tool.

All tuneable parameters live here. Nothing is hard-coded in pipeline modules.
Import ``Config`` anywhere to access settings; never import magic constants
directly from other modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import FrozenSet, Optional


@dataclass(frozen=True)
class Config:
    """
    Immutable runtime configuration.

    Parameters
    ----------
    faker_seed:
        Fixed RNG seed passed to Faker so replacements are fully reproducible
        across runs with the same seed.  Change to get different fake values.
    enable_ner:
        Toggle spaCy NER detection on/off (useful when spaCy model is not
        installed or for benchmarking regex-only performance).
    enable_regex:
        Toggle regex/rule-based detection on/off.
    enable_validation:
        When True, regex candidates are passed through validators (Luhn for
        credit cards, ipaddress for IPs, phonenumbers for phones) before being
        accepted.  Disabling increases recall but lowers precision.
    spacy_model:
        spaCy model name.  ``en_core_web_lg`` is preferred for better NER
        accuracy; fall back to ``en_core_web_sm`` if disk space is a concern.
    confidence_thresholds:
        Minimum confidence required per entity type before the entity is kept.
        Keys must be valid ``PIIType`` string values.
    supported_pii_types:
        The set of PII categories this run will detect.  Remove a type to skip
        it entirely (useful for targeted redaction).
    ner_pii_types:
        Subset of ``supported_pii_types`` that are sourced from NER rather than
        regex.
    output_dir:
        Default directory for redacted documents.
    log_level:
        Python logging level string (``"DEBUG"``, ``"INFO"``, ``"WARNING"``…).
    dry_run:
        When True the pipeline detects PII and prints a summary but does NOT
        write the redacted document.
    verbose:
        Print extra progress information to stdout.
    """

    faker_seed: int = 42
    enable_ner: bool = True
    enable_regex: bool = True
    enable_validation: bool = True
    spacy_model: str = "en_core_web_lg"

    # Minimum confidence to keep an entity (0.0–1.0)
    confidence_thresholds: dict = field(
        default_factory=lambda: {
            "EMAIL": 0.95,
            "PHONE": 0.80,
            "SSN": 0.90,
            "CREDIT_CARD": 0.90,
            "IP_ADDRESS": 0.95,
            "DOB": 0.75,
            "FULL_NAME": 0.70,
            "COMPANY": 0.65,
            "ADDRESS": 0.60,
            "PAN": 0.90,
            "AADHAAR": 0.90,
        }
    )

    supported_pii_types: FrozenSet[str] = field(
        default_factory=lambda: frozenset(
            {
                "EMAIL",
                "PHONE",
                "SSN",
                "CREDIT_CARD",
                "IP_ADDRESS",
                "DOB",
                "FULL_NAME",
                "COMPANY",
                "ADDRESS",
                "PAN",
                "AADHAAR",
            }
        )
    )

    # --- Image / OCR redaction (PII embedded in scanned images, e.g. ID cards) ---
    enable_ocr: bool = True
    tesseract_cmd: Optional[str] = None
    ocr_min_text_chars: int = 15  # below this, an image is treated as a logo/decoration
    ocr_languages: str = "eng"

    # How to redact an image found to contain PII.
    #
    # "blackout"  (default) — replace the whole image with a placeholder that
    #             names the document type. Guarantees nothing leaks.
    # "selective" — keep the document visible and cover only the detected
    #             PII regions. Best-effort and NOT leak-proof on
    #             photographed ID cards; see README "Image redaction modes".
    #             Requires human review of the output.
    image_redaction_mode: str = "blackout"

    # These types are detected via NER; regex handles the rest
    ner_pii_types: FrozenSet[str] = field(
        default_factory=lambda: frozenset({"FULL_NAME", "COMPANY", "ADDRESS"})
    )

    output_dir: Path = field(default_factory=lambda: Path("data/output"))
    log_level: str = "INFO"
    dry_run: bool = False
    verbose: bool = False

    # ------------------------------------------------------------------ #
    # Conflict-resolution priority (lower index = higher priority)         #
    # When two entities overlap the one whose source appears earlier wins. #
    # ------------------------------------------------------------------ #
    source_priority: tuple = field(
        default_factory=lambda: (
            "regex",      # Structured detectors are most precise
            "validator",  # Validated candidates (Luhn, phonenumbers, ipaddress)
            "ner",        # NER is useful but can be imprecise at span boundaries
        )
    )


# Singleton default configuration — modules import this directly.
DEFAULT_CONFIG = Config()

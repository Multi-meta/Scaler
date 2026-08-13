"""
regex_detector.py
-----------------
Rule-based PII detector for structured PII types.

Handles: EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, DOB.

Why regex for these types?
--------------------------
Structured PII types have well-defined syntactic patterns that regex
captures reliably.  Unlike names or organisations, an email address MUST
contain ``@`` and a TLD, a credit card MUST be 13–19 digits, etc.  This
makes regex highly precise for these categories.

Regex alone is NOT sufficient because:
* A 16-digit sequence could be an invoice number, not a credit card.
* A 10-digit sequence could be a ZIP+4 code, not a phone number.
* We therefore follow every regex match with a validator call (Luhn,
  phonenumbers, ipaddress) to prune false positives.

Architecture: one compiled pattern group per PII type
-----------------------------------------------------
Each PII type has its own ``_detect_*`` helper method.  This keeps patterns
isolated, testable individually, and easy to extend.

DOB special case
----------------
Date-of-Birth detection requires contextual clues (keywords like "DOB:",
"Date of Birth:", "born on", etc.) to avoid treating every date in the
document as a DOB.  The regex uses a look-behind or prefix capture.
"""

from __future__ import annotations

import re
from typing import List

from src.detector import BaseDetector
from src.models import PIIEntity, PIIType
from src.validators import (
    is_valid_email,
    is_valid_phone,
    is_valid_ssn,
    luhn_check,
    is_valid_ipv4,
    normalize_ssn,
    normalize_card,
    normalize_ip,
    normalize_phone,
    is_valid_pan,
    normalize_pan,
    is_valid_aadhaar,
    normalize_aadhaar,
)
from src.utils import get_logger

logger = get_logger(__name__)


# =========================================================================== #
# Pre-compiled patterns                                                         #
# =========================================================================== #

# --- Email ---
_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
    re.IGNORECASE,
)

# --- Phone ---
# Covers:
#   +1 555 123 4567   +919876543210   (555) 123-4567   555-123-4567
#   9876543210   +44 20 7946 0958
# We require at least 7 digits (local) to avoid false positives on short IDs.
_PHONE_RE = re.compile(
    r"""
    (?:
        \+\d{1,3}[\s\-.]?          # optional country code
    )?
    (?:
        \(\d{1,4}\)[\s\-.]?        # optional area code in parens
        | \d{1,4}[\s\-.]?          # or bare area code
    )?
    \d{3,5}[\s\-.]?\d{3,5}        # subscriber number (two groups)
    (?:[\s\-.]?\d{1,5})?           # optional extension
    """,
    re.VERBOSE,
)

# --- SSN ---
# Matches:  123-45-6789   123 45 6789   123456789
# We require the strict 3-2-4 format OR a context keyword near raw 9 digits.
_SSN_STRICT_RE = re.compile(
    r"\b(\d{3})[-\s](\d{2})[-\s](\d{4})\b"
)

# SSN contextual: keyword + optional separator + 9 digits
_SSN_CONTEXT_RE = re.compile(
    r"(?:SSN|social\s+security\s+(?:number|#|no\.?))[\s:\-#]*(\d{3}[\s\-]?\d{2}[\s\-]?\d{4})",
    re.IGNORECASE,
)

# --- Credit card ---
# 13–19 digit sequences with optional spaces or hyphens between groups of 4.
_CARD_RE = re.compile(
    r"\b(?:\d{4}[\s\-]?){3}\d{1,7}\b"
)

# --- PAN (Indian tax ID): 5 letters + 4 digits + 1 letter, e.g. NBWPS1951N ---
_PAN_CANDIDATE_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")

# --- Aadhaar (Indian national ID): 12 digits, conventionally grouped 4-4-4 ---
_AADHAAR_CANDIDATE_RE = re.compile(r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b")

# --- IPv4 ---
# Four octets separated by dots; each octet 0–255.
# The regex is intentionally liberal (allows 999.999.999.999); the
# ipaddress validator rejects those.
_IPV4_RE = re.compile(
    r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b"
)

# --- Date of Birth (context-gated) ---
# Only flag dates that are preceded by DOB-signal keywords.
# Formats: DD/MM/YYYY  MM-DD-YYYY  DD Mon YYYY  Month DD, YYYY
_DOB_KEYWORD_RE = re.compile(
    r"""
    (?:date\s+of\s+birth|dob|d\.o\.b\.?|born\s+on|birth\s+date)  # keyword
    \s*[:\-]?\s*                                                    # separator
    (                                                               # capture group
        \d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}                      # 12/05/1999
        | \d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|
                       May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|
                       Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)
          \s+\d{4}                                                  # 12 May 1999
        | (?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|
             May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|
             Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)
          \s+\d{1,2},?\s+\d{4}                                     # May 12, 1999
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)


# =========================================================================== #
# RegexDetector                                                                 #
# =========================================================================== #

class RegexDetector(BaseDetector):
    """
    Detect structured PII types using compiled regular expressions plus
    validation.

    Each PII type has its own ``_detect_*`` helper so patterns are isolated
    and individually testable.
    """

    _TYPES = frozenset(
        {"EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "DOB", "PAN", "AADHAAR"}
    )

    def __init__(self, enable_validation: bool = True) -> None:
        super().__init__(name="RegexDetector", pii_types=self._TYPES)
        self.enable_validation = enable_validation

    # ----------------------------------------------------------------------- #
    # Public interface                                                          #
    # ----------------------------------------------------------------------- #

    def detect(self, text: str) -> List[PIIEntity]:
        """Run all sub-detectors and return merged, non-overlapping entities."""
        entities: List[PIIEntity] = []
        entities.extend(self._detect_email(text))
        entities.extend(self._detect_pan(text))         # Distinctive format, detect early
        entities.extend(self._detect_aadhaar(text))      # 12-digit, before phone/CC compete
        entities.extend(self._detect_ssn(text))        # SSN before phone (9-digit)
        entities.extend(self._detect_credit_card(text))
        entities.extend(self._detect_ip(text))
        entities.extend(self._detect_dob(text))
        entities.extend(self._detect_phone(text))      # Phone last (widest pattern)
        return self._remove_internal_overlaps(entities)

    # ----------------------------------------------------------------------- #
    # Sub-detectors                                                             #
    # ----------------------------------------------------------------------- #

    def _detect_email(self, text: str) -> List[PIIEntity]:
        entities = []
        for m in _EMAIL_RE.finditer(text):
            candidate = m.group(0)
            if self.enable_validation and not is_valid_email(candidate):
                continue
            entity = PIIEntity(
                entity_type=PIIType.EMAIL,
                original_text=candidate,
                start=m.start(),
                end=m.end(),
                confidence=0.99,
                source="regex",
            )
            # Canonical form: lower-case
            object.__setattr__(entity, "normalized_value", candidate.lower().strip())
            entities.append(entity)
            logger.debug("Email candidate at [%d:%d].", m.start(), m.end())
        return entities

    def _detect_ssn(self, text: str) -> List[PIIEntity]:
        entities = []
        seen_spans: set[tuple[int, int]] = set()

        # 1. Context-gated pattern (higher confidence)
        for m in _SSN_CONTEXT_RE.finditer(text):
            raw = m.group(1)
            if self.enable_validation and not is_valid_ssn(raw):
                continue
            span = (m.start(1), m.end(1))
            seen_spans.add(span)
            entity = PIIEntity(
                entity_type=PIIType.SSN,
                original_text=raw,
                start=span[0],
                end=span[1],
                confidence=0.98,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalize_ssn(raw))
            entities.append(entity)

        # 2. Strict format (DDD-DD-DDDD) even without keyword
        for m in _SSN_STRICT_RE.finditer(text):
            span = (m.start(), m.end())
            if span in seen_spans:
                continue
            raw = m.group(0)
            if self.enable_validation and not is_valid_ssn(raw):
                continue
            entity = PIIEntity(
                entity_type=PIIType.SSN,
                original_text=raw,
                start=span[0],
                end=span[1],
                confidence=0.90,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalize_ssn(raw))
            entities.append(entity)

        return entities

    def _detect_pan(self, text: str) -> List[PIIEntity]:
        """Detect Indian PAN (tax ID) numbers: 5 letters + 4 digits + 1 letter."""
        entities = []
        for m in _PAN_CANDIDATE_RE.finditer(text):
            candidate = m.group(0)
            if self.enable_validation and not is_valid_pan(candidate):
                continue
            entity = PIIEntity(
                entity_type=PIIType.PAN,
                original_text=candidate,
                start=m.start(),
                end=m.end(),
                confidence=0.95,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalize_pan(candidate))
            entities.append(entity)
        return entities

    def _detect_aadhaar(self, text: str) -> List[PIIEntity]:
        """
        Detect Indian Aadhaar (national ID) numbers.

        Format check (12 digits, not starting 0/1) alone is too loose — many
        arbitrary 12-digit runs would pass. The Verhoeff checksum (validated
        in ``is_valid_aadhaar``) is the precision filter, playing the same
        role Luhn plays for credit cards.
        """
        entities = []
        for m in _AADHAAR_CANDIDATE_RE.finditer(text):
            candidate = m.group(0)
            if self.enable_validation and not is_valid_aadhaar(candidate):
                continue
            entity = PIIEntity(
                entity_type=PIIType.AADHAAR,
                original_text=candidate,
                start=m.start(),
                end=m.end(),
                confidence=0.95,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalize_aadhaar(candidate))
            entities.append(entity)
        return entities

    def _detect_credit_card(self, text: str) -> List[PIIEntity]:
        entities = []
        for m in _CARD_RE.finditer(text):
            candidate = m.group(0)
            normalized = normalize_card(candidate)
            if len(normalized) < 13 or len(normalized) > 19:
                continue
            # Luhn validation is the critical filter against false positives
            if self.enable_validation and not luhn_check(candidate):
                continue
            entity = PIIEntity(
                entity_type=PIIType.CREDIT_CARD,
                original_text=candidate,
                start=m.start(),
                end=m.end(),
                confidence=0.95,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalized)
            entities.append(entity)
            logger.debug("Credit card candidate at [%d:%d].", m.start(), m.end())
        return entities

    def _detect_ip(self, text: str) -> List[PIIEntity]:
        entities = []
        for m in _IPV4_RE.finditer(text):
            candidate = m.group(0)
            if self.enable_validation and not is_valid_ipv4(candidate):
                continue
            entity = PIIEntity(
                entity_type=PIIType.IP_ADDRESS,
                original_text=candidate,
                start=m.start(),
                end=m.end(),
                confidence=0.99,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalize_ip(candidate))
            entities.append(entity)
        return entities

    def _detect_dob(self, text: str) -> List[PIIEntity]:
        entities = []
        for m in _DOB_KEYWORD_RE.finditer(text):
            date_str = m.group(1)
            entity = PIIEntity(
                entity_type=PIIType.DOB,
                original_text=date_str,
                start=m.start(1),
                end=m.end(1),
                confidence=0.92,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", date_str.strip().lower())
            entities.append(entity)
            logger.debug("DOB candidate at [%d:%d].", m.start(1), m.end(1))
        return entities

    def _detect_phone(self, text: str) -> List[PIIEntity]:
        """
        Detect phone numbers.

        Strategy:
        1. Find candidates with the broad regex.
        2. Validate with phonenumbers library (required).
        3. Normalise to E.164 for consistency key.

        This is intentionally run LAST because the broad phone regex can
        overlap with SSN, credit card, or IP spans that were already found.
        The ``_remove_internal_overlaps`` step handles any remaining conflicts.
        """
        entities = []
        for m in _PHONE_RE.finditer(text):
            candidate = m.group(0).strip()
            if len(re.sub(r"\D", "", candidate)) < 7:
                continue  # Too few digits to be a real phone number
            if self.enable_validation and not is_valid_phone(candidate):
                continue
            normalized = normalize_phone(candidate) or candidate
            entity = PIIEntity(
                entity_type=PIIType.PHONE,
                original_text=candidate,
                start=m.start(),
                end=m.start() + len(candidate),
                confidence=0.85,
                source="regex",
            )
            object.__setattr__(entity, "normalized_value", normalized)
            entities.append(entity)
        return entities

    # ----------------------------------------------------------------------- #
    # Internal overlap resolution (within this detector only)                  #
    # ----------------------------------------------------------------------- #

    @staticmethod
    def _remove_internal_overlaps(entities: List[PIIEntity]) -> List[PIIEntity]:
        """
        Remove overlapping entities within a single detector's output.

        When two candidates from the same detector overlap (e.g. a phone
        regex matching inside an SSN context match), keep the one with higher
        confidence.  Ties are broken by preferring the longer span (more
        specific).
        """
        if not entities:
            return entities

        # Sort by start position, then by descending confidence
        sorted_ents = sorted(
            entities,
            key=lambda e: (e.start, -e.confidence, -(e.end - e.start)),
        )
        kept: List[PIIEntity] = []
        last_end = -1
        for ent in sorted_ents:
            if ent.start >= last_end:
                kept.append(ent)
                last_end = ent.end
            else:
                # Overlap: compare with the last kept entity
                if ent.confidence > kept[-1].confidence or (
                    ent.confidence == kept[-1].confidence
                    and (ent.end - ent.start) > (kept[-1].end - kept[-1].start)
                ):
                    kept[-1] = ent
                    last_end = ent.end
        return kept

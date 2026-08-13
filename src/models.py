"""
models.py
---------
Core data models for the PII Redaction Tool.

``PIIEntity`` is the single canonical unit exchanged between every component
in the pipeline.  Using a dataclass (rather than raw dicts) gives us:

* Type safety and IDE auto-complete.
* A clear, self-documenting schema.
* Easy serialisation to/from JSON for evaluation and audit logging.

Design notes
------------
* ``start`` / ``end`` are character offsets into the *full document text*
  (not a single paragraph).  The ``DocumentProcessor`` maintains a running
  offset map so detectors always work on the globally-indexed string.
* ``confidence`` is a float in [0, 1].  Regex-based detectors with
  validation pass ``1.0``; NER entities use the spaCy model's internal
  score.  This drives conflict resolution in ``EntityMerger``.
* ``source`` is one of ``"regex"``, ``"ner"``, or ``"validator"``.
* ``replacement`` starts as ``None`` and is populated by
  ``ReplacementEngine`` before the redaction pass.
* ``normalized_value`` holds the canonical form used as the mapping key
  (e.g. lower-cased email, E.164 phone) so two different textual
  representations of the same PII map to the same fake value.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional
import json


class PIIType(str, Enum):
    """All recognised PII categories."""

    EMAIL = "EMAIL"
    PHONE = "PHONE"
    SSN = "SSN"
    CREDIT_CARD = "CREDIT_CARD"
    IP_ADDRESS = "IP_ADDRESS"
    DOB = "DOB"
    FULL_NAME = "FULL_NAME"
    COMPANY = "COMPANY"
    ADDRESS = "ADDRESS"

    # Extended types: not in the assignment's base list of 9, but present in
    # the actual source document (an Indian Red Herring Prospectus with
    # embedded PAN/Aadhaar card scans). PAN and Aadhaar are India's
    # equivalents of a US SSN — added so the tool is honest about this
    # specific input, documented explicitly in the README.
    PAN = "PAN"
    AADHAAR = "AADHAAR"

    # ------------------------------------------------------------------ #
    # Extensibility: to add a new type (e.g. PASSPORT) just add a line    #
    # here, create a detector subclass, and register it in redactor.py.   #
    # ------------------------------------------------------------------ #


@dataclass
class PIIEntity:
    """
    A single detected PII span.

    Attributes
    ----------
    entity_type : PIIType
        Category of the detected PII.
    original_text : str
        The verbatim text as it appears in the document.
    start : int
        Character offset of the first character (inclusive) in the full
        document string.
    end : int
        Character offset one past the last character (exclusive).
    confidence : float
        Detection confidence in [0, 1].
    source : str
        Which detector found this entity: ``"regex"``, ``"ner"``, or
        ``"validator"``.
    replacement : Optional[str]
        The fake value that will replace ``original_text``.  Populated by
        ``ReplacementEngine``; ``None`` until then.
    normalized_value : str
        Canonical form of the original text used as the consistency key.
        For example, ``"John.DOE@gmail.com"`` normalises to
        ``"john.doe@gmail.com"``.
    """

    entity_type: PIIType
    original_text: str
    start: int
    end: int
    confidence: float = 1.0
    source: str = "regex"
    replacement: Optional[str] = None
    normalized_value: str = field(init=False)

    def __post_init__(self) -> None:
        # Default normalization: strip whitespace and lower-case.
        # Detector-specific normalization happens in normalizer.py and
        # may override this after construction.
        object.__setattr__(
            self,
            "normalized_value",
            self.original_text.strip().lower(),
        )

    # ------------------------------------------------------------------ #
    # Overlap helpers                                                       #
    # ------------------------------------------------------------------ #

    def overlaps(self, other: "PIIEntity") -> bool:
        """Return True if this entity's span overlaps with *other*."""
        return self.start < other.end and other.start < self.end

    def contains(self, other: "PIIEntity") -> bool:
        """Return True if this entity fully contains *other*."""
        return self.start <= other.start and self.end >= other.end

    # ------------------------------------------------------------------ #
    # Serialisation                                                         #
    # ------------------------------------------------------------------ #

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dictionary (no raw PII in keys)."""
        return {
            "entity_type": self.entity_type.value,
            "original_text": self.original_text,  # kept for evaluation output
            "start": self.start,
            "end": self.end,
            "confidence": round(self.confidence, 4),
            "source": self.source,
            "replacement": self.replacement,
            "normalized_value": self.normalized_value,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PIIEntity":
        """Reconstruct a ``PIIEntity`` from a serialised dictionary."""
        entity = cls(
            entity_type=PIIType(data["entity_type"]),
            original_text=data["original_text"],
            start=data["start"],
            end=data["end"],
            confidence=data.get("confidence", 1.0),
            source=data.get("source", "regex"),
        )
        entity.replacement = data.get("replacement")
        # Override normalized_value if stored
        if "normalized_value" in data:
            object.__setattr__(entity, "normalized_value", data["normalized_value"])
        return entity

    def to_json(self) -> str:
        """Compact JSON string."""
        return json.dumps(self.to_dict())

    def __repr__(self) -> str:
        return (
            f"PIIEntity(type={self.entity_type.value}, "
            f"start={self.start}, end={self.end}, "
            f"confidence={self.confidence:.2f}, source={self.source!r})"
        )


@dataclass
class RedactionSummary:
    """
    High-level statistics produced after a full redaction run.

    This object is safe to log and display: it contains counts and
    confidence averages, never raw PII text.
    """

    input_path: str
    output_path: str
    total_entities: int = 0
    counts_by_type: dict = field(default_factory=dict)
    avg_confidence_by_type: dict = field(default_factory=dict)
    dry_run: bool = False
    images_scanned: int = 0
    images_redacted: int = 0

    def to_dict(self) -> dict:
        return {
            "input_path": self.input_path,
            "output_path": self.output_path,
            "total_entities": self.total_entities,
            "counts_by_type": self.counts_by_type,
            "avg_confidence_by_type": self.avg_confidence_by_type,
            "dry_run": self.dry_run,
            "images_scanned": self.images_scanned,
            "images_redacted": self.images_redacted,
        }


@dataclass
class GroundTruthEntry:
    """
    A single manually-annotated PII span used for evaluation.

    The schema mirrors ``PIIEntity`` but does not contain ``replacement``
    or ``source`` — those are pipeline artefacts, not ground truth.
    """

    text: str
    entity_type: str          # PIIType string value
    start: int
    end: int

    @classmethod
    def from_dict(cls, data: dict) -> "GroundTruthEntry":
        return cls(
            text=data["text"],
            entity_type=data["entity_type"],
            start=data["start"],
            end=data["end"],
        )

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "entity_type": self.entity_type,
            "start": self.start,
            "end": self.end,
        }

"""
utils.py
--------
Shared utilities: structured logging, privacy-safe log helpers, and minor
text-processing utilities reused across the pipeline.

Design notes
------------
* ``get_logger`` returns a coloured, levelled logger.  All pipeline modules
  call this rather than configuring logging themselves.
* ``safe_position_log`` enforces the privacy rule: log *position*, not value.
* ``overlaps`` is the canonical span-overlap predicate (also on PIIEntity,
  but provided here as a free function for use before entity objects exist).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

try:
    import colorlog  # type: ignore

    _HAS_COLORLOG = True
except ImportError:
    _HAS_COLORLOG = False


# --------------------------------------------------------------------------- #
# Logging                                                                       #
# --------------------------------------------------------------------------- #

_LOGGERS: dict[str, logging.Logger] = {}


def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """
    Return (and cache) a named logger with coloured output when colorlog is
    available, falling back to standard StreamHandler otherwise.

    Parameters
    ----------
    name:
        Logger name, typically ``__name__`` of the calling module.
    level:
        Logging level string (e.g. ``"DEBUG"``, ``"INFO"``).
    """
    if name in _LOGGERS:
        return _LOGGERS[name]

    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    if not logger.handlers:
        if _HAS_COLORLOG:
            handler = colorlog.StreamHandler(sys.stdout)
            handler.setFormatter(
                colorlog.ColoredFormatter(
                    "%(log_color)s%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    datefmt="%H:%M:%S",
                    log_colors={
                        "DEBUG": "cyan",
                        "INFO": "green",
                        "WARNING": "yellow",
                        "ERROR": "red",
                        "CRITICAL": "bold_red",
                    },
                )
            )
        else:
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    datefmt="%H:%M:%S",
                )
            )
        logger.addHandler(handler)

    _LOGGERS[name] = logger
    return logger


def set_global_log_level(level: str) -> None:
    """Retroactively update all cached loggers to *level*."""
    numeric = getattr(logging, level.upper(), logging.INFO)
    for logger in _LOGGERS.values():
        logger.setLevel(numeric)
        for handler in logger.handlers:
            handler.setLevel(numeric)


# --------------------------------------------------------------------------- #
# Privacy-safe logging helpers                                                  #
# --------------------------------------------------------------------------- #

def log_entity_detected(logger: logging.Logger, entity_type: str, start: int, end: int) -> None:
    """
    Log detection of a PII entity WITHOUT including the actual PII text.

    Complies with requirement §22 (Security / Privacy): do not log raw PII.
    """
    logger.debug("Detected %s at positions [%d:%d].", entity_type, start, end)


def log_replacement_applied(logger: logging.Logger, entity_type: str, start: int, end: int) -> None:
    """Log that a replacement was applied at *start*–*end*."""
    logger.debug("Applied replacement for %s at [%d:%d].", entity_type, start, end)


# --------------------------------------------------------------------------- #
# Span utilities                                                                #
# --------------------------------------------------------------------------- #

def spans_overlap(start1: int, end1: int, start2: int, end2: int) -> bool:
    """
    Return True if [start1, end1) overlaps with [start2, end2).

    Uses half-open interval semantics (same as Python slices).
    Adjacent spans (end1 == start2) are NOT considered overlapping.
    """
    return start1 < end2 and start2 < end1


def span_contains(outer_start: int, outer_end: int, inner_start: int, inner_end: int) -> bool:
    """Return True if the outer span fully contains the inner span."""
    return outer_start <= inner_start and outer_end >= inner_end


# --------------------------------------------------------------------------- #
# Text utilities                                                                #
# --------------------------------------------------------------------------- #

def extract_context(text: str, start: int, end: int, window: int = 30) -> str:
    """
    Return a short context window around a span for debugging.

    The raw span text is included; call only when debugging with non-PII data
    or in test environments.
    """
    ctx_start = max(0, start - window)
    ctx_end = min(len(text), end + window)
    snippet = text[ctx_start:ctx_end].replace("\n", " ")
    return f"…{snippet}…"


def ensure_dir(path: Path) -> Path:
    """Create *path* and all parents if they don't exist; return *path*."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def count_by_type(entities: list) -> dict[str, int]:
    """
    Return a ``{entity_type: count}`` dict for a list of ``PIIEntity``.

    Uses the string value of ``PIIType`` so the result is JSON-serialisable.
    """
    counts: dict[str, int] = {}
    for e in entities:
        key = e.entity_type.value if hasattr(e.entity_type, "value") else str(e.entity_type)
        counts[key] = counts.get(key, 0) + 1
    return counts


def avg_confidence_by_type(entities: list) -> dict[str, float]:
    """Return mean confidence per entity type."""
    totals: dict[str, list[float]] = {}
    for e in entities:
        key = e.entity_type.value if hasattr(e.entity_type, "value") else str(e.entity_type)
        totals.setdefault(key, []).append(e.confidence)
    return {k: round(sum(v) / len(v), 4) for k, v in totals.items()}


def redact_for_log(text: str) -> str:
    """
    Return a privacy-safe representation of *text* for log messages.

    Shows length and first/last characters only, never the full value.
    Example: ``"john@example.com"`` → ``"j***m (len=16)"``
    """
    if not text:
        return "(empty)"
    if len(text) <= 2:
        return f"*{'*' * len(text)}* (len={len(text)})"
    return f"{text[0]}{'*' * (len(text) - 2)}{text[-1]} (len={len(text)})"

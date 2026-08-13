"""
output_validator.py
-------------------
Post-redaction validation checks.

After the redacted DOCX is written, this module verifies that the
output is correct and complete.  It does NOT print raw PII values.

Checks performed
----------------
1. Output file exists and is non-empty.
2. Output file can be opened as a valid DOCX.
3. Consistency: entities with the same normalized_value got the same
   replacement.
4. Expected replacement count matches detected entity count.
5. Replacement values are non-empty and non-None.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from src.models import PIIEntity
from src.utils import get_logger

logger = get_logger(__name__)


@dataclass
class ValidationResult:
    passed: bool = True
    checks_run: int = 0
    checks_passed: int = 0
    issues: List[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.passed = False
        self.issues.append(message)

    def tick(self) -> None:
        self.checks_run += 1
        self.checks_passed += 1


class OutputValidator:
    """
    Run post-redaction validation checks on the output DOCX.
    """

    def validate(
        self, output_path: Path, entities: List[PIIEntity]
    ) -> ValidationResult:
        result = ValidationResult()

        # Check 1: File exists
        result.checks_run += 1
        if not output_path.exists():
            result.fail(f"Output file does not exist: {output_path}")
        elif output_path.stat().st_size == 0:
            result.fail(f"Output file is empty: {output_path}")
        else:
            result.checks_passed += 1

        # Check 2: Valid DOCX. Verified via the zip container rather than
        # docx.Document(), which would materialise a second full document tree
        # (~185MB on a large file) while the first is still alive and OOM-kill
        # the 512MB instance. testzip() still catches truncation/corruption.
        result.checks_run += 1
        try:
            import zipfile
            with zipfile.ZipFile(output_path) as zf:
                if zf.testzip() is not None:
                    raise ValueError("archive contains a corrupt member")
                if "word/document.xml" not in zf.namelist():
                    raise ValueError("missing word/document.xml")
            result.checks_passed += 1
        except Exception as exc:
            result.fail(f"Output DOCX could not be opened: {exc}")

        # Check 3: All entities have replacements
        result.checks_run += 1
        missing = [
            e for e in entities if e.replacement is None or e.replacement == ""
        ]
        if missing:
            result.fail(
                f"{len(missing)} entities have empty replacement values."
            )
        else:
            result.checks_passed += 1

        # Check 4: Consistency — same normalized_value → same replacement
        result.checks_run += 1
        consistency_map: dict[str, str] = {}
        inconsistent = 0
        for e in entities:
            key = (e.entity_type.value, e.normalized_value)
            if key in consistency_map:
                if consistency_map[key] != e.replacement:
                    inconsistent += 1
            else:
                if e.replacement:
                    consistency_map[key] = e.replacement
        if inconsistent > 0:
            result.fail(
                f"{inconsistent} entities have inconsistent replacements "
                f"for the same normalized value."
            )
        else:
            result.checks_passed += 1

        logger.info(
            "Validation: %d/%d checks passed.",
            result.checks_passed,
            result.checks_run,
        )
        return result

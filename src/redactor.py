"""
redactor.py
-----------
Main pipeline orchestrator.

Wires together all pipeline components:
  DocumentProcessor → Detectors → EntityMerger → ReplacementEngine →
  DocumentProcessor.apply_replacements → OutputValidator

This is the only module that imports from all other modules, keeping the
dependency graph clean and unidirectional.

Performance notes
-----------------
* Text is extracted ONCE from the DOCX (O(n) in document size).
* Detectors run sequentially on the same string (could be parallelised in
  future; see §38 of requirements for optional improvements).
* Replacements are applied in a single reverse-order pass (O(e) in entities).
* Total complexity: O(n + e·d) where n=text length, e=entities, d=detectors.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from src.config import Config, DEFAULT_CONFIG
from src.document_processor import DocumentProcessor
from src.entity_merger import EntityMerger
from src.models import PIIEntity, PIIType, RedactionSummary
from src.regex_detector import RegexDetector
from src.replacement import ReplacementEngine
from src.utils import get_logger, count_by_type, avg_confidence_by_type, ensure_dir
from src.image_extractor import extract_images
from src.image_redactor import build_redacted_placeholder
from src.docx_image_patcher import patch_images

logger = get_logger(__name__)


class Redactor:
    """
    Full PII redaction pipeline.

    Parameters
    ----------
    config:
        Runtime configuration.  Defaults to ``DEFAULT_CONFIG`` (seed=42,
        all types enabled, NER enabled).
    """

    def __init__(self, config: Config = DEFAULT_CONFIG) -> None:
        self.config = config
        self._detectors = self._build_detectors()
        self._merger = EntityMerger(config.confidence_thresholds)
        self._engine = ReplacementEngine(seed=config.faker_seed)
        self._ocr_detector = self._build_ocr_detector()

    # ----------------------------------------------------------------------- #
    # Public entry point                                                        #
    # ----------------------------------------------------------------------- #

    def redact(
        self,
        input_path: Path,
        output_path: Optional[Path] = None,
    ) -> tuple[List[PIIEntity], RedactionSummary]:
        """
        Execute the full pipeline on *input_path*.

        Parameters
        ----------
        input_path:
            Path to the source DOCX file.
        output_path:
            Destination path for the redacted DOCX.  If None and ``dry_run``
            is False, defaults to ``config.output_dir / "redacted_output.docx"``.

        Returns
        -------
        (entities, summary)
            ``entities`` is the full list of detected+replaced PIIEntity objects.
            ``summary`` is a ``RedactionSummary`` safe for display and logging.
        """
        if output_path is None and not self.config.dry_run:
            output_path = self.config.output_dir / "redacted_output.docx"

        logger.info("=== PII Redaction Pipeline Starting ===")
        logger.info("Input : %s", input_path)
        if not self.config.dry_run:
            logger.info("Output: %s", output_path)

        # Step 1: Load document
        processor = DocumentProcessor(input_path)
        full_text = processor.full_text

        if not full_text.strip():
            logger.warning("Document appears to be empty.")
            return [], self._make_summary(input_path, output_path, [])

        # Step 2: Detect PII
        entity_lists = []
        for detector in self._detectors:
            logger.info("Running %s …", detector.name)
            detected = detector.detect(full_text)
            logger.info("  -> %d candidates found.", len(detected))
            entity_lists.append(detected)

        # Step 3: Merge & resolve overlaps
        entities = self._merger.merge(entity_lists)

        # Step 4: Generate replacements
        self._engine.populate_replacements(entities)

        # Step 5: Apply to document (unless dry run)
        images_scanned = 0
        images_redacted = 0
        if not self.config.dry_run:
            assert output_path is not None
            replaced_count = processor.apply_replacements(entities)
            processor.save(output_path)
            logger.info("Wrote redacted document with %d replacements.", replaced_count)

            # Step 5b: OCR-based image redaction (PII embedded in pictures,
            # e.g. scanned ID cards). Runs on the just-saved output file so
            # it patches the same document the text redactions landed in.
            images_scanned, images_redacted = self._process_images(output_path)
        else:
            logger.info("[DRY RUN] Skipping document write.")
            images_scanned, images_redacted = self._process_images(input_path, dry_run=True)

        # Step 6: Validate output
        if not self.config.dry_run and output_path:
            self._validate_output(output_path, entities)

        # Step 7: Build summary
        summary = self._make_summary(
            input_path, output_path, entities, images_scanned, images_redacted
        )
        self._log_summary(summary)

        return entities, summary

    # ----------------------------------------------------------------------- #
    # Entity export (for evaluation)                                            #
    # ----------------------------------------------------------------------- #

    def export_entities_json(
        self, entities: List[PIIEntity], path: Path
    ) -> None:
        """Write entity list to a JSON file for evaluation."""
        ensure_dir(path.parent)
        data = [e.to_dict() for e in entities]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        logger.info("Exported %d entities to '%s'.", len(entities), path)

    # ----------------------------------------------------------------------- #
    # Private helpers                                                           #
    # ----------------------------------------------------------------------- #

    def _build_detectors(self):
        """Instantiate and return the active detectors list."""
        detectors = []

        if self.config.enable_regex:
            detectors.append(
                RegexDetector(enable_validation=self.config.enable_validation)
            )

        if self.config.enable_ner:
            try:
                from src.ner_detector import NERDetector
                detectors.append(NERDetector(model_name=self.config.spacy_model))
            except RuntimeError as exc:
                logger.error("NER detector unavailable: %s", exc)
                logger.warning("Continuing with regex-only detection.")

        if not detectors:
            raise RuntimeError(
                "No detectors available. Enable at least one of: "
                "enable_regex, enable_ner in Config."
            )

        logger.info("Active detectors: %s", [d.name for d in detectors])
        return detectors

    def _build_ocr_detector(self):
        """Instantiate the OCR detector, or None if OCR is disabled/unavailable."""
        if not self.config.enable_ocr:
            return None
        try:
            from src.ocr_detector import OCRDetector
            return OCRDetector(
                tesseract_cmd=self.config.tesseract_cmd,
                min_text_chars=self.config.ocr_min_text_chars,
                languages=self.config.ocr_languages,
            )
        except RuntimeError as exc:
            logger.warning(
                "OCR detector unavailable (%s). Images embedded in the "
                "document will NOT be scanned for PII. Install pytesseract "
                "+ the Tesseract OCR engine to enable this.",
                exc,
            )
            return None

    def _process_images(
        self, docx_path: Path, dry_run: bool = False
    ) -> tuple[int, int]:
        """
        Scan every image embedded in *docx_path* for PII via OCR and, unless
        *dry_run*, replace PII-bearing images in place with a redacted
        placeholder (see ``image_redactor.build_redacted_placeholder``).

        Returns
        -------
        (images_scanned, images_redacted)
        """
        if self._ocr_detector is None:
            return 0, 0

        images = extract_images(docx_path)
        if not images:
            return 0, 0

        classifications = self._ocr_detector.classify_all(images)
        pii_images = [c for c in classifications if c.contains_pii]

        if dry_run or not pii_images:
            return len(images), len(pii_images)

        image_by_path = {img.zip_path: img for img in images}
        replacements = {}
        for c in pii_images:
            original = image_by_path[c.zip_path].data
            if self.config.image_redaction_mode == "selective" and c.words:
                from src.image_redactor import build_selectively_redacted
                replacements[c.zip_path] = build_selectively_redacted(original, c.words)
            else:
                replacements[c.zip_path] = build_redacted_placeholder(
                    original, label=f"REDACTED\n{c.document_label}"
                )
        patched = patch_images(docx_path, replacements, docx_path)
        logger.info(
            "Image redaction: %d image(s) scanned, %d patched (contained PII).",
            len(images), patched,
        )
        return len(images), patched

    def _validate_output(self, output_path: Path, entities: List[PIIEntity]) -> None:
        """Run post-redaction sanity checks."""
        from src.output_validator import OutputValidator
        validator = OutputValidator()
        result = validator.validate(output_path, entities)
        if result.passed:
            logger.info("Output validation PASSED (%d checks).", result.checks_run)
        else:
            logger.warning(
                "Output validation: %d/%d checks passed. Issues: %s",
                result.checks_passed,
                result.checks_run,
                "; ".join(result.issues),
            )

    @staticmethod
    def _make_summary(
        input_path: Path,
        output_path: Optional[Path],
        entities: List[PIIEntity],
        images_scanned: int = 0,
        images_redacted: int = 0,
    ) -> RedactionSummary:
        return RedactionSummary(
            input_path=str(input_path),
            output_path=str(output_path) if output_path else "N/A (dry run)",
            total_entities=len(entities),
            counts_by_type=count_by_type(entities),
            avg_confidence_by_type=avg_confidence_by_type(entities),
            images_scanned=images_scanned,
            images_redacted=images_redacted,
        )

    @staticmethod
    def _log_summary(summary: RedactionSummary) -> None:
        logger.info("=== Redaction Summary ===")
        logger.info("Total entities: %d", summary.total_entities)
        for ptype, count in sorted(summary.counts_by_type.items()):
            logger.info("  %-15s : %d", ptype, count)
        if summary.images_scanned:
            logger.info(
                "Images: %d scanned, %d contained PII (redacted)",
                summary.images_scanned, summary.images_redacted,
            )

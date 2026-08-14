"""
document_processor.py
----------------------
Read and write DOCX files, and expose a flat text view with offset mapping.

Why not just read raw text?
----------------------------
python-docx exposes document structure: paragraphs, runs, tables, headers,
footers, text boxes.  If we read plain text and then try to write back, we
lose all formatting (bold, italic, underline, fonts).

Our approach:
1. Extract ALL text from the document into a single flat string.
2. Build an *offset map*: for every character position in the flat string,
   record which (paragraph_index OR table_cell OR header/footer) + character
   offset within that element it corresponds to.
3. Detectors work on the flat string (simple and fast).
4. The redactor uses the offset map to apply replacements back to the correct
   DOCX run, preserving formatting.

Supported DOCX structures
--------------------------
✓ Body paragraphs
✓ Tables (all cells)
✓ Headers and footers (primary section only)
✓ Bold / italic / underline / font (run-level formatting is preserved)
✗ Text boxes / drawing frames  (complex shapes — not supported, documented)
✗ Comments and tracked changes (not supported)
✗ Embedded images with text   (not supported — would require OCR)
✗ SmartArt / WordArt          (not supported)

These limitations are documented in the README and comments below.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from src.utils import get_logger

logger = get_logger(__name__)


# --------------------------------------------------------------------------- #
# Data structures                                                               #
# --------------------------------------------------------------------------- #

@dataclass
class TextSegment:
    """
    A continuous text segment from the DOCX.

    ``global_start`` and ``global_end`` are offsets in the concatenated
    full-document string.  ``paragraph_index`` and ``run_index`` identify
    which run this segment came from so we can write the replacement back.
    """
    global_start: int
    global_end: int
    text: str
    # Location identifiers
    location_type: str          # "body", "table", "header", "footer"
    paragraph_index: int = -1
    table_index: int = -1
    row_index: int = -1
    col_index: int = -1
    run_index: int = -1
    header_footer_para_index: int = -1
    is_header: bool = False
    is_footer: bool = False
    section_index: int = -1


# --------------------------------------------------------------------------- #
# DocumentProcessor                                                             #
# --------------------------------------------------------------------------- #

class DocumentProcessor:
    """
    Load a DOCX file and expose text + offset map.

    Usage
    -----
    >>> proc = DocumentProcessor(Path("data/input/input.docx"))
    >>> full_text = proc.full_text
    >>> # ... run detectors on full_text ...
    >>> proc.apply_replacements(entities)
    >>> proc.save(Path("data/output/redacted_output.docx"))
    """

    def __init__(self, input_path: Path) -> None:
        if not input_path.exists():
            raise FileNotFoundError(f"Input file not found: {input_path}")
        if input_path.suffix.lower() != ".docx":
            raise ValueError(
                f"Unsupported file format: '{input_path.suffix}'. Only .docx is supported."
            )
        try:
            self._doc = Document(str(input_path))
        except Exception as exc:
            raise ValueError(f"Failed to open DOCX file '{input_path}': {exc}") from exc

        self.input_path = input_path
        self._segments: List[TextSegment] = []
        self._full_text: str = ""
        self._build_offset_map()
        logger.info(
            "Loaded '%s' — %d characters, %d segments.",
            input_path.name, len(self._full_text), len(self._segments),
        )

    # ----------------------------------------------------------------------- #
    # Public properties                                                         #
    # ----------------------------------------------------------------------- #

    @property
    def full_text(self) -> str:
        """The entire document text as a single string."""
        return self._full_text

    @property
    def segments(self) -> List[TextSegment]:
        """All text segments with their DOCX location metadata."""
        return self._segments

    # ----------------------------------------------------------------------- #
    # Offset map construction                                                   #
    # ----------------------------------------------------------------------- #

    def _build_offset_map(self) -> None:
        """
        Walk the DOCX structure and build ``_segments`` + ``_full_text``.

        Paragraphs are separated by newlines so NER models see sentence
        boundaries naturally.
        """
        parts: List[str] = []
        pos = 0

        def _record_paragraph(
            para: Paragraph,
            location_type: str,
            paragraph_index: int,
            table_index: int = -1,
            row_index: int = -1,
            col_index: int = -1,
            is_header: bool = False,
            is_footer: bool = False,
            header_footer_para_index: int = -1,
            section_index: int = -1,
        ) -> None:
            nonlocal pos
            runs = [Run(r, para) for r in para._element.xpath('.//w:r')]
            for run_idx, run in enumerate(runs):
                run_text = run.text
                if not run_text:
                    continue
                seg = TextSegment(
                    global_start=pos,
                    global_end=pos + len(run_text),
                    text=run_text,
                    location_type=location_type,
                    paragraph_index=paragraph_index,
                    table_index=table_index,
                    row_index=row_index,
                    col_index=col_index,
                    run_index=run_idx,
                    is_header=is_header,
                    is_footer=is_footer,
                    header_footer_para_index=header_footer_para_index,
                    section_index=section_index,
                )
                self._segments.append(seg)
                parts.append(run_text)
                pos += len(run_text)
            # Newline between paragraphs
            parts.append("\n")
            pos += 1

        # ---- Body paragraphs ----
        for para_idx, para in enumerate(self._doc.paragraphs):
            _record_paragraph(para, "body", para_idx)

        # ---- Tables ----
        # python-docx's Row.cells returns one entry per GRID column, so a
        # horizontally-merged cell (spanning N columns) yields the *same*
        # underlying <w:tc> N times. Recording it once per repetition would
        # duplicate its text in full_text and, worse, create multiple
        # TextSegments pointing at the same run — each carrying its own
        # (stale) copy of the run's text, so applying replacements to both
        # would corrupt the run on the second pass. Deduplicate by the
        # underlying element identity, per row, so each physical cell is
        # only ever recorded once. Found empirically: 109 of 878 rows in
        # the real assignment document use merged cells.
        for tbl_idx, table in enumerate(self._doc.tables):
            for row_idx, row in enumerate(table.rows):
                seen_tc_ids: set[int] = set()
                for col_idx, cell in enumerate(row.cells):
                    tc_id = id(cell._tc)
                    if tc_id in seen_tc_ids:
                        continue
                    seen_tc_ids.add(tc_id)
                    for para_idx, para in enumerate(cell.paragraphs):
                        _record_paragraph(
                            para, "table", para_idx,
                            table_index=tbl_idx,
                            row_index=row_idx,
                            col_index=col_idx,
                        )

        # ---- Headers and Footers ----
        # Each section has its own header/footer; retrieval in _get_run must
        # target the SAME section a segment came from, not just the first
        # one, or text gets attributed to the wrong section's header/footer
        # on any document with more than one section.
        for sect_idx, section in enumerate(self._doc.sections):
            for para_idx, para in enumerate(section.header.paragraphs):
                _record_paragraph(
                    para, "header", -1,
                    is_header=True,
                    header_footer_para_index=para_idx,
                    section_index=sect_idx,
                )
            for para_idx, para in enumerate(section.footer.paragraphs):
                _record_paragraph(
                    para, "footer", -1,
                    is_footer=True,
                    header_footer_para_index=para_idx,
                    section_index=sect_idx,
                )

        self._full_text = "".join(parts)

    # ----------------------------------------------------------------------- #
    # Replacement application                                                   #
    # ----------------------------------------------------------------------- #

    def apply_replacements(self, entities: list) -> int:
        """
        Apply PIIEntity replacements back to the DOCX runs.

        Returns the count of successful replacements.

        Strategy
        --------
        For each entity (sorted by start DESC so offsets don't shift):
          1. Find all segments that the entity's span overlaps.
          2. Within each overlapping run, replace the substring.

        Multi-run spans
        ---------------
        A PII value can span multiple runs (e.g. bold first name, normal
        last name).  In that case we:
        * Replace the text in all overlapping runs.
        * Merge the visible text so the final replacement appears correctly.
        * This is a best-effort approach; very complex run splits may result
          in partial formatting on the replacement text.
        """
        from src.models import PIIEntity  # avoid circular import

        if not entities:
            return 0

        # Work in reverse order so earlier spans are not invalidated by
        # offset shifts caused by string-length differences.
        sorted_entities = sorted(entities, key=lambda e: e.start, reverse=True)

        replaced_count = 0
        for entity in sorted_entities:
            if entity.replacement is None:
                logger.warning(
                    "Entity %s at [%d:%d] has no replacement set; skipping.",
                    entity.entity_type.value, entity.start, entity.end,
                )
                continue

            overlapping = self._get_overlapping_segments(entity.start, entity.end)
            if not overlapping:
                logger.debug(
                    "No overlapping segments for entity at [%d:%d].",
                    entity.start, entity.end,
                )
                continue

            self._apply_to_segments(entity, overlapping)
            replaced_count += 1

        logger.info("Applied %d replacements to document.", replaced_count)
        return replaced_count

    def _get_overlapping_segments(self, start: int, end: int) -> List[TextSegment]:
        """Return segments whose character range overlaps [start, end)."""
        return [
            seg for seg in self._segments
            if seg.global_start < end and seg.global_end > start
        ]

    def _apply_to_segments(self, entity, segments: List[TextSegment]) -> None:
        """
        Write *entity.replacement* into the overlapping DOCX runs.

        Single-run case: simple substring replacement.
        Multi-run case:  put the full replacement in the first run,
                         clear the remaining runs.
        """
        replacement = entity.replacement

        if len(segments) == 1:
            seg = segments[0]
            run = self._get_run(seg)
            if run is None:
                return
            # Replace only the overlapping portion within this run
            local_start = max(entity.start - seg.global_start, 0)
            local_end = min(entity.end - seg.global_start, len(seg.text))
            new_text = seg.text[:local_start] + replacement + seg.text[local_end:]
            run.text = new_text
            seg.text = new_text
        else:
            # Multi-run: write replacement in first run, clear rest
            first_seg = segments[0]
            first_run = self._get_run(first_seg)
            if first_run is None:
                return

            local_start = max(entity.start - first_seg.global_start, 0)
            new_text = first_seg.text[:local_start] + replacement
            first_run.text = new_text
            first_seg.text = new_text

            for seg in segments[1:]:
                run = self._get_run(seg)
                if run is None:
                    continue
                local_end = min(entity.end - seg.global_start, len(seg.text))
                new_rest = seg.text[local_end:]
                run.text = new_rest
                seg.text = new_rest

    def _get_run(self, seg: TextSegment) -> Optional[Run]:
        """Retrieve the DOCX Run object referenced by *seg*."""
        try:
            if seg.location_type == "body":
                para = self._doc.paragraphs[seg.paragraph_index]
                runs = [Run(r, para) for r in para._element.xpath('.//w:r')]
                return runs[seg.run_index]

            elif seg.location_type == "table":
                table = self._doc.tables[seg.table_index]
                cell = table.cell(seg.row_index, seg.col_index)
                para = cell.paragraphs[seg.paragraph_index]
                runs = [Run(r, para) for r in para._element.xpath('.//w:r')]
                return runs[seg.run_index]

            elif seg.location_type == "header":
                section = self._doc.sections[seg.section_index]
                para = section.header.paragraphs[seg.header_footer_para_index]
                runs = [Run(r, para) for r in para._element.xpath('.//w:r')]
                return runs[seg.run_index]

            elif seg.location_type == "footer":
                section = self._doc.sections[seg.section_index]
                para = section.footer.paragraphs[seg.header_footer_para_index]
                runs = [Run(r, para) for r in para._element.xpath('.//w:r')]
                return runs[seg.run_index]

        except (IndexError, AttributeError) as exc:
            logger.warning("Could not retrieve run for segment: %s", exc)
        return None

    # ----------------------------------------------------------------------- #
    # Save                                                                      #
    # ----------------------------------------------------------------------- #

    def save(self, output_path: Path) -> None:
        """Save the (modified) document to *output_path*."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._doc.save(str(output_path))
            logger.info("Redacted document saved to '%s'.", output_path)
        except PermissionError as exc:
            raise PermissionError(
                f"Cannot write to '{output_path}'. Is the file open in Word? {exc}"
            ) from exc

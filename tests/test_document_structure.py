"""
test_document_structure.py
----------------------------
Regression tests for DocumentProcessor bugs found by running against the
real assignment document (a 47k-word Red Herring Prospectus with 76 tables,
109 of ~878 rows using merged cells, and 85 sections):

1. Merged table cells: python-docx's Row.cells returns the same underlying
   <w:tc> once per spanned grid column, which used to duplicate text in
   full_text and could corrupt replacements (two TextSegments writing to
   the same run with independently-tracked stale offsets).
2. Multi-section header/footer: _get_run used to return the FIRST
   section's header/footer unconditionally regardless of which section a
   segment actually came from.
"""

from pathlib import Path

import docx
import pytest

from src.document_processor import DocumentProcessor


class TestMergedCellDeduplication:
    @pytest.fixture
    def merged_cell_docx(self, tmp_path) -> Path:
        doc = docx.Document()
        table = doc.add_table(rows=2, cols=3)
        # Merge the first row's three cells into one horizontally-spanning cell.
        merged = table.cell(0, 0).merge(table.cell(0, 2))
        merged.text = "Employee SSN: 234-56-7890"
        table.cell(1, 0).text = "A"
        table.cell(1, 1).text = "B"
        table.cell(1, 2).text = "C"

        path = tmp_path / "merged.docx"
        doc.save(str(path))
        return path

    def test_merged_cell_text_appears_once(self, merged_cell_docx):
        proc = DocumentProcessor(merged_cell_docx)
        occurrences = proc.full_text.count("234-56-7890")
        assert occurrences == 1

    def test_segments_do_not_duplicate_merged_cell(self, merged_cell_docx):
        proc = DocumentProcessor(merged_cell_docx)
        # Only one segment should exist per run of the merged cell's text,
        # not one per spanned grid column.
        matching = [s for s in proc.segments if "234-56-7890" in s.text]
        assert len(matching) == 1

    def test_replacement_in_merged_cell_applies_cleanly(self, merged_cell_docx, tmp_path):
        from src.models import PIIEntity, PIIType

        proc = DocumentProcessor(merged_cell_docx)
        idx = proc.full_text.find("234-56-7890")
        entity = PIIEntity(
            entity_type=PIIType.SSN,
            original_text="234-56-7890",
            start=idx,
            end=idx + len("234-56-7890"),
        )
        entity.replacement = "999-99-9999"
        replaced = proc.apply_replacements([entity])
        assert replaced == 1

        out_path = tmp_path / "merged_out.docx"
        proc.save(out_path)

        reopened = docx.Document(str(out_path))
        full_text = "\n".join(
            cell.text for table in reopened.tables for row in table.rows for cell in row.cells
        )
        assert "999-99-9999" in full_text
        assert "234-56-7890" not in full_text


class TestMultiSectionHeaderFooter:
    @pytest.fixture
    def multi_section_docx(self, tmp_path) -> Path:
        doc = docx.Document()
        doc.sections[0].header.paragraphs[0].text = "Section 0 header: contact@example.com"
        doc.sections[0].footer.paragraphs[0].text = "Section 0 footer"
        doc.add_paragraph("Body text before section break.")

        # Start a new section with its own header/footer.
        new_section = doc.add_section()
        new_section.header.is_linked_to_previous = False
        new_section.footer.is_linked_to_previous = False
        new_section.header.paragraphs[0].text = "Section 1 header: SSN 234-56-7890"
        new_section.footer.paragraphs[0].text = "Section 1 footer"
        doc.add_paragraph("Body text after section break.")

        path = tmp_path / "multisection.docx"
        doc.save(str(path))
        return path

    def test_both_section_headers_captured(self, multi_section_docx):
        proc = DocumentProcessor(multi_section_docx)
        assert "Section 0 header" in proc.full_text
        assert "Section 1 header" in proc.full_text

    def test_replacement_targets_correct_section(self, multi_section_docx, tmp_path):
        """
        Regression: _get_run used to always resolve header segments against
        doc.sections[0], so a replacement meant for section 1's header could
        silently land in (or fail against) section 0's header instead.
        """
        from src.models import PIIEntity, PIIType

        proc = DocumentProcessor(multi_section_docx)
        idx = proc.full_text.find("234-56-7890")
        assert idx != -1
        entity = PIIEntity(
            entity_type=PIIType.SSN,
            original_text="234-56-7890",
            start=idx,
            end=idx + len("234-56-7890"),
        )
        entity.replacement = "111-11-1111"
        proc.apply_replacements([entity])

        out_path = tmp_path / "multisection_out.docx"
        proc.save(out_path)

        reopened = docx.Document(str(out_path))
        section0_header = reopened.sections[0].header.paragraphs[0].text
        section1_header = reopened.sections[1].header.paragraphs[0].text

        assert "111-11-1111" in section1_header
        assert "234-56-7890" not in section1_header
        # Section 0's header must be untouched.
        assert "contact@example.com" in section0_header

"""
test_image_redaction.py
-------------------------
Unit tests for whole-image redaction and DOCX-level image patching.

Uses synthetic images (see test_image_classification.py for why real
scanned ID cards are never committed as test fixtures).
"""

import io
import zipfile
from pathlib import Path

import docx
import pytest
from PIL import Image, ImageDraw

from src.docx_image_patcher import patch_images
from src.image_extractor import extract_images
from src.image_redactor import build_redacted_placeholder


def _render_text_image(lines: list[str], size=(300, 200)) -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 10
    for line in lines:
        draw.text((10, y), line, fill=(0, 0, 0))
        y += 20
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


class TestBuildRedactedPlaceholder:
    def test_same_dimensions_as_original(self):
        original = _render_text_image(["hello"], size=(300, 200))
        redacted = build_redacted_placeholder(original)
        with Image.open(io.BytesIO(redacted)) as img:
            assert img.size == (300, 200)

    def test_output_differs_from_original(self):
        original = _render_text_image(["PAN: ABCDE1234F"], size=(300, 200))
        redacted = build_redacted_placeholder(original)
        assert redacted != original

    def test_handles_corrupt_input_gracefully(self):
        redacted = build_redacted_placeholder(b"not a real image")
        # Falls back to a default size rather than raising.
        with Image.open(io.BytesIO(redacted)) as img:
            assert img.size == (400, 300)


class TestDocxImagePatching:
    @pytest.fixture
    def sample_docx(self, tmp_path) -> Path:
        """Build a small docx with two embedded images: a logo and an ID card."""
        logo_path = tmp_path / "logo.png"
        id_card_path = tmp_path / "id_card.png"
        logo_path.write_bytes(_render_text_image(["ACME"], size=(100, 50)))
        id_card_path.write_bytes(
            _render_text_image(["PAN: ABCDE1234F", "Name: Test Person"], size=(300, 150))
        )

        doc = docx.Document()
        doc.add_paragraph("Cover page")
        doc.add_picture(str(logo_path))
        doc.add_paragraph("ID proof attached below")
        doc.add_picture(str(id_card_path))

        docx_path = tmp_path / "sample.docx"
        doc.save(str(docx_path))
        return docx_path

    def test_extract_images_finds_both(self, sample_docx):
        images = extract_images(sample_docx)
        assert len(images) == 2

    def test_patch_replaces_only_targeted_image(self, sample_docx, tmp_path):
        images = extract_images(sample_docx)
        # Target only the second image (simulating "this one contains PII").
        target = images[1]
        replacement_bytes = build_redacted_placeholder(target.data)

        output_path = tmp_path / "patched.docx"
        replaced = patch_images(
            sample_docx, {target.zip_path: replacement_bytes}, output_path
        )
        assert replaced == 1

        patched_images = extract_images(output_path)
        assert len(patched_images) == 2
        # First image (logo) must be byte-identical to the original.
        assert patched_images[0].data == images[0].data
        # Second image (ID card) must have changed.
        assert patched_images[1].data != images[1].data
        assert patched_images[1].data == replacement_bytes

    def test_patched_docx_is_still_valid(self, sample_docx, tmp_path):
        images = extract_images(sample_docx)
        replacement_bytes = build_redacted_placeholder(images[1].data)
        output_path = tmp_path / "patched.docx"
        patch_images(sample_docx, {images[1].zip_path: replacement_bytes}, output_path)

        # Must still open as a valid docx with the original text intact.
        doc = docx.Document(str(output_path))
        text = "\n".join(p.text for p in doc.paragraphs)
        assert "Cover page" in text
        assert "ID proof attached below" in text

    def test_patched_docx_entry_count_unchanged(self, sample_docx, tmp_path):
        images = extract_images(sample_docx)
        replacement_bytes = build_redacted_placeholder(images[1].data)
        output_path = tmp_path / "patched.docx"
        patch_images(sample_docx, {images[1].zip_path: replacement_bytes}, output_path)

        with zipfile.ZipFile(sample_docx) as z_orig, zipfile.ZipFile(output_path) as z_new:
            assert len(z_orig.namelist()) == len(z_new.namelist())

    def test_no_replacements_is_a_noop_copy(self, sample_docx, tmp_path):
        output_path = tmp_path / "unchanged.docx"
        replaced = patch_images(sample_docx, {}, output_path)
        assert replaced == 0
        assert output_path.read_bytes() == sample_docx.read_bytes()

    def test_patch_in_place(self, sample_docx):
        images = extract_images(sample_docx)
        replacement_bytes = build_redacted_placeholder(images[1].data)
        patch_images(sample_docx, {images[1].zip_path: replacement_bytes}, sample_docx)

        reloaded = extract_images(sample_docx)
        assert reloaded[1].data == replacement_bytes
        assert reloaded[0].data == images[0].data

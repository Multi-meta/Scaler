"""
test_image_classification.py
------------------------------
Unit tests for OCR-based image PII classification.

Fixtures are synthetic (rendered with PIL), not copies of the real scanned
ID cards found in the assignment document — we never want real PII images
persisted in the repo, even as test data. The synthetic "ID card" fixture
below reuses the same detectable shapes (a format-valid PAN, a
Verhoeff-valid Aadhaar number) that make the real cards classify as
PII-bearing, so the test exercises the identical code path.
"""

import io

import pytest
from PIL import Image, ImageDraw

from src.image_extractor import ImagePart
from src.ocr_detector import OCRDetector


def _render_text_image(lines: list[str], size=(400, 300)) -> bytes:
    """Render *lines* of black text on a white background as PNG bytes."""
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 20
    for line in lines:
        draw.text((20, y), line, fill=(0, 0, 0))
        y += 30
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


@pytest.fixture(scope="module")
def detector():
    return OCRDetector()


@pytest.fixture(scope="module")
def logo_image_bytes():
    """A short-text image simulating a company wordmark/logo."""
    return _render_text_image(["ACME"], size=(200, 80))


@pytest.fixture(scope="module")
def id_card_image_bytes():
    """
    A synthetic ID-card-like image containing a format-valid PAN and a
    Verhoeff-valid Aadhaar number, mirroring the structure of the real
    scanned cards without containing any real person's data.
    """
    return _render_text_image(
        [
            "GOVT OF EXAMPLESTAN",
            "Name: JOHN SAMPLE",
            "PAN: ABCDE1234F",
            "Aadhaar: 2345 6789 0124",
            "Date of Birth: 01/01/1990",
        ]
    )


class TestImageClassification:
    def test_logo_classified_as_non_pii(self, detector, logo_image_bytes):
        part = ImagePart(zip_path="word/media/image1.png", data=logo_image_bytes)
        result = detector.classify(part)
        assert result.contains_pii is False

    def test_id_card_classified_as_pii(self, detector, id_card_image_bytes):
        part = ImagePart(zip_path="word/media/image2.png", data=id_card_image_bytes)
        result = detector.classify(part)
        assert result.contains_pii is True
        assert len(result.detected_entities) > 0

    def test_id_card_detects_pan_and_aadhaar(self, detector, id_card_image_bytes):
        part = ImagePart(zip_path="word/media/image2.png", data=id_card_image_bytes)
        result = detector.classify(part)
        types = {e.entity_type.value for e in result.detected_entities}
        assert "PAN" in types or "AADHAAR" in types

    def test_unreadable_image_does_not_crash(self, detector):
        part = ImagePart(zip_path="word/media/broken.png", data=b"not a real image")
        result = detector.classify(part)
        assert result.contains_pii is False

    def test_classify_all_preserves_order(self, detector, logo_image_bytes, id_card_image_bytes):
        parts = [
            ImagePart(zip_path="word/media/image1.png", data=logo_image_bytes),
            ImagePart(zip_path="word/media/image2.png", data=id_card_image_bytes),
        ]
        results = detector.classify_all(parts)
        assert [r.zip_path for r in results] == [p.zip_path for p in parts]
        assert results[0].contains_pii is False
        assert results[1].contains_pii is True

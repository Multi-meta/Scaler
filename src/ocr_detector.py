"""
ocr_detector.py
----------------
OCR-based PII detection for images embedded in a document.

Why OCR at all?
---------------
``RegexDetector``/``NERDetector`` only ever see text that python-docx
exposes as paragraph runs. A scanned or photographed image (e.g. an ID
card) carries its PII as pixels, not text runs — invisible to the rest of
the pipeline. This module OCRs embedded images and feeds the extracted
text back through the *same* ``RegexDetector`` used for body text, so PAN,
Aadhaar, DOB, email, and phone patterns are all detected with one shared
ruleset rather than a duplicated one.

What OCR does NOT need to do here
----------------------------------
Because the redaction strategy (see ``image_redactor.py``) blacks out the
*entire* image once it is classified as PII-bearing — not just the
detected text spans — OCR does not need pixel-perfect transcription. It
only needs to reliably answer "does this image contain PII-shaped text?".
That is a much lower bar than full-accuracy OCR, which is why a plain
English-only Tesseract pass is sufficient here even though the two ID
cards in the source document mix Hindi and English: every field that
matters for detection (name, DOB, PAN/Aadhaar number, address) is also
printed in English on both cards. Verified by spot-checking OCR output
against the known card contents before relying on this design.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from src.image_extractor import ImagePart
from src.models import PIIEntity
from src.regex_detector import RegexDetector
from src.utils import get_logger

logger = get_logger(__name__)


@dataclass
class ImageClassification:
    """Result of OCR-scanning one embedded image."""

    zip_path: str
    contains_pii: bool
    ocr_text_length: int
    detected_entities: List[PIIEntity] = field(default_factory=list)
    ocr_text: str = ""
    words: List[dict] = field(default_factory=list)

    @property
    def document_label(self) -> str:
        """
        Best-effort name for the kind of document this image is, used on the
        redaction placeholder so the reader still knows *what* was attached
        even though the contents are gone.
        """
        # Prefer the PII types actually detected — more reliable than matching
        # header text, which English-only OCR garbles on Devanagari cards.
        detected = {e.entity_type.value for e in self.detected_entities}
        if "AADHAAR" in detected:
            return "AADHAAR CARD"
        if "PAN" in detected:
            return "PAN CARD"

        t = self.ocr_text.lower()
        if "permanent account number" in t or "income tax department" in t:
            return "PAN CARD"
        # "uidai" catches the card even under English-only OCR, which garbles
        # the Devanagari "आधार" wordmark but still reads uidai.gov.in.
        if (
            "aadhaar" in t
            or "unique identification authority" in t
            or "uidai" in t
            or "आधार" in self.ocr_text
        ):
            return "AADHAAR CARD"
        if "passport" in t:
            return "PASSPORT"
        if "driving licence" in t or "driving license" in t:
            return "DRIVING LICENCE"
        return "IDENTITY DOCUMENT"


class OCRDetector:
    """
    Run OCR over embedded images and classify each as PII-bearing or not.

    Parameters
    ----------
    tesseract_cmd:
        Optional explicit path to the ``tesseract`` binary. Windows installs
        are frequently not on ``PATH`` by default.
    min_text_chars:
        Images whose OCR'd text is shorter than this are assumed to be
        logos/decorative graphics and are skipped without running PII
        detection on them — avoids wasting a regex pass on a wordmark.
    """

    def __init__(
        self,
        tesseract_cmd: Optional[str] = None,
        min_text_chars: int = 15,
        languages: str = "eng",
    ) -> None:
        try:
            import pytesseract  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "pytesseract is not installed. Run: pip install pytesseract Pillow"
            ) from exc

        self._pytesseract = pytesseract
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

        # Confirm the underlying Tesseract binary is actually reachable —
        # pytesseract import succeeding doesn't mean the engine is installed.
        # On Windows the UB-Mannheim installer doesn't add it to PATH, so
        # fall back to its default install location before giving up.
        _WINDOWS_DEFAULT_PATHS = (
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        )
        try:
            pytesseract.get_tesseract_version()
        except Exception:
            found = False
            for candidate in _WINDOWS_DEFAULT_PATHS:
                if Path(candidate).exists():
                    pytesseract.pytesseract.tesseract_cmd = candidate
                    try:
                        pytesseract.get_tesseract_version()
                        found = True
                        break
                    except Exception:
                        continue
            if not found:
                raise RuntimeError(
                    "pytesseract is installed but the Tesseract OCR engine "
                    "binary was not found. Install it (e.g. `winget install "
                    "--id UB-Mannheim.TesseractOCR`) or pass tesseract_cmd "
                    "explicitly."
                )

        self.min_text_chars = min_text_chars
        self.languages = languages
        self._text_detector = RegexDetector(enable_validation=True)

    def classify(self, image: ImagePart) -> ImageClassification:
        """OCR *image* and decide whether it contains PII."""
        from PIL import Image, UnidentifiedImageError

        try:
            pil_image = Image.open(io.BytesIO(image.data))
            pil_image.load()
        except (UnidentifiedImageError, OSError) as exc:
            logger.warning("Could not open image %s: %s", image.zip_path, exc)
            return ImageClassification(image.zip_path, False, 0)

        try:
            ocr_text = self._pytesseract.image_to_string(
                pil_image, lang=self.languages
            )
        except Exception as exc:
            logger.warning("OCR failed for %s: %s", image.zip_path, exc)
            return ImageClassification(image.zip_path, False, 0)

        stripped = ocr_text.strip()
        if len(stripped) < self.min_text_chars:
            logger.debug(
                "Image %s has minimal OCR text (%d chars) — treated as a "
                "logo/graphic, not scanned for PII.",
                image.zip_path, len(stripped),
            )
            return ImageClassification(image.zip_path, False, len(stripped))

        words: List[dict] = []
        try:
            from pytesseract import Output

            data = self._pytesseract.image_to_data(
                pil_image, lang=self.languages, output_type=Output.DICT
            )
            for i in range(len(data["text"])):
                if not (data["text"][i] or "").strip():
                    continue
                words.append({
                    "text": data["text"][i],
                    "left": data["left"][i], "top": data["top"][i],
                    "width": data["width"][i], "height": data["height"][i],
                    "conf": data["conf"][i],
                })
        except Exception as exc:  # word boxes are only needed for selective mode
            logger.debug("Could not get OCR word boxes for %s: %s", image.zip_path, exc)

        # Reuse the body-text regex detector (EMAIL, PHONE, SSN, CREDIT_CARD,
        # IP_ADDRESS, DOB, PAN, AADHAAR) against the OCR'd text. Any hit is
        # treated as sufficient evidence the image is a PII-bearing document
        # (e.g. an ID card) — this also implicitly covers the printed name
        # next to it, which we don't separately NER-tag per image.
        entities = self._text_detector.detect(ocr_text)
        contains_pii = len(entities) > 0

        logger.info(
            "Image %s: OCR %d chars, %d PII entities detected -> %s",
            image.zip_path, len(stripped), len(entities),
            "REDACT" if contains_pii else "skip",
        )
        return ImageClassification(
            image.zip_path, contains_pii, len(stripped), entities,
            ocr_text=ocr_text, words=words,
        )

    def classify_all(self, images: List[ImagePart]) -> List[ImageClassification]:
        """Classify every image in *images*, in order."""
        return [self.classify(img) for img in images]

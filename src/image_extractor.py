"""
image_extractor.py
-------------------
Extract embedded image parts from a DOCX package.

A .docx is a zip archive; embedded pictures live under ``word/media/*``.
python-docx does not expose an API that returns raw bytes keyed by their
internal zip path, so we read the package directly with ``zipfile``. This
keeps image handling decoupled from ``DocumentProcessor``, which only deals
with text runs.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass(frozen=True)
class ImagePart:
    """One embedded image from ``word/media/*`` inside a DOCX package."""

    zip_path: str  # e.g. "word/media/image4.png"
    data: bytes


def extract_images(docx_path: Path) -> List[ImagePart]:
    """Return every image part embedded in *docx_path*, in package order."""
    images: List[ImagePart] = []
    with zipfile.ZipFile(docx_path) as zf:
        for info in zf.infolist():
            if info.filename.startswith("word/media/"):
                images.append(ImagePart(zip_path=info.filename, data=zf.read(info.filename)))
    return images

"""
docx_image_patcher.py
----------------------
Replace specific embedded image parts inside a saved DOCX file.

python-docx has no supported API to swap an existing picture's bytes in
place. Since a .docx is a zip archive, the reliable technique is to
rewrite the archive: copy every entry byte-for-byte except the media parts
being replaced. This is the standard way to touch OOXML media parts
without fighting the python-docx object model.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Dict


def patch_images(
    docx_path: Path,
    image_replacements: Dict[str, bytes],
    output_path: Path,
) -> int:
    """
    Write a copy of *docx_path* to *output_path* with the given image parts
    replaced.

    Parameters
    ----------
    docx_path:
        Source .docx (text redactions already applied and saved).
    image_replacements:
        Mapping of zip-internal path (e.g. ``"word/media/image4.png"``) to
        the new image bytes.
    output_path:
        Where to write the patched .docx. May be the same path as
        *docx_path* — the new archive is built in a temp file first and
        only swapped in at the end, so this is safe.

    Returns
    -------
    int
        Number of image parts actually replaced.
    """
    if not image_replacements:
        if docx_path != output_path:
            output_path.write_bytes(docx_path.read_bytes())
        return 0

    replaced = 0
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")

    with zipfile.ZipFile(docx_path, "r") as src, zipfile.ZipFile(
        tmp_path, "w", zipfile.ZIP_DEFLATED
    ) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename in image_replacements:
                data = image_replacements[item.filename]
                replaced += 1
            dst.writestr(item, data)

    tmp_path.replace(output_path)
    return replaced

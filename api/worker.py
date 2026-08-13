"""Runs a single redaction inside a short-lived child process.

Why a separate process at all?
------------------------------
The pipeline's peak is dominated by the lxml tree python-docx builds: a 1.8MB
.docx expands its 11.5MB word/document.xml into roughly 200MB of nodes. That
memory is freed at the end of a request but is *not* returned to the OS — the
allocator keeps it, fragmented, in the heap. So a long-lived server process
ratchets upward: the first large document leaves RSS at ~366MB of Render's
512MB, and the second one OOM-kills the worker mid-request. Render's proxy
then answers 502 with no CORS headers, which the browser reports as a missing
Access-Control-Allow-Origin.

Running the work in a child that exits afterwards hands every byte back to the
OS, so peak is per-request rather than cumulative.

This module is deliberately import-light at module scope: ``max_tasks_per_child``
forces the 'spawn' start method, so a fresh interpreter re-imports this file for
every request and anything imported here is paid for on every call.
"""
from __future__ import annotations

from pathlib import Path


def run_redaction(
    in_path: str,
    out_path: str,
    seed: int,
    image_redaction: str,
    enable_ocr: bool,
    enable_ner: bool,
    spacy_model: str,
) -> dict[str, int]:
    """Redact *in_path* into *out_path*; return per-type entity counts.

    Only the counts cross the process boundary — never entity values, which
    would put the document's PII into the parent process and its logs.
    """
    from src.config import Config
    from src.redactor import Redactor
    from src.utils import count_by_type

    config = Config(
        faker_seed=seed,
        enable_ner=enable_ner,
        enable_ocr=enable_ocr,
        image_redaction_mode=image_redaction,
        spacy_model=spacy_model,
        output_dir=Path(out_path).parent,
        dry_run=False,
    )
    entities, _summary = Redactor(config=config).redact(
        input_path=Path(in_path), output_path=Path(out_path)
    )
    return count_by_type(entities)

"""FastAPI wrapper around the redaction pipeline."""
from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import os
import shutil
import tempfile
from concurrent.futures import BrokenExecutor, ProcessPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

load_dotenv()  # local dev only — Render sets real env vars directly, this is a no-op there

from api.worker import run_redaction

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

logger = logging.getLogger(__name__)

# The redaction itself runs in a child process that is retired after a single
# task, so its peak memory is handed back to the OS instead of accumulating in
# this process — see api/worker.py for the full reasoning. max_tasks_per_child
# requires the 'spawn' start method ('fork' raises ValueError).
#
# max_workers=1 is a memory limit, not a throughput choice: one child peaks at
# ~300MB on a large document and the free Render instance only has 512MB, so
# two at once would not fit. Concurrent requests queue on _redact_lock.
_pool: ProcessPoolExecutor | None = None
_redact_lock = asyncio.Lock()


def _new_pool() -> ProcessPoolExecutor:
    return ProcessPoolExecutor(
        max_workers=1,
        max_tasks_per_child=1,
        mp_context=multiprocessing.get_context("spawn"),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool
    _pool = _new_pool()
    try:
        yield
    finally:
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None


app = FastAPI(title="PII Redaction API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")],
    # Vercel preview deploys get random subdomains — allow them by pattern:
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Redaction-Summary"],  # without this the browser cannot read it
)


@app.get("/healthz")
def healthz():
    """Cheap liveness probe. Also useful as a warm-up ping (see Phase 8).

    Redaction runs in a child process, so this keeps answering while a document
    is being processed. When the work ran inline it blocked the event loop for
    ~20s and Render's health checks could time out and recycle the instance.
    """
    return {"status": "ok"}


@app.post("/api/redact")
async def redact(
    file: UploadFile = File(...),
    seed: int = Form(42),
    image_redaction: str = Form("blackout"),
    enable_ocr: bool = Form(True),
    enable_ner: bool = Form(True),
):
    global _pool

    if not file.filename or not file.filename.lower().endswith(".docx"):
        raise HTTPException(400, "Only .docx files are supported.")

    # Ephemeral workspace — uploads contain real PII and must never persist.
    tmpdir = Path(tempfile.mkdtemp(prefix="redact_"))
    in_path = tmpdir / "input.docx"
    out_path = tmpdir / "redacted.docx"

    try:
        size = 0
        with in_path.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "File exceeds the 10 MB limit.")
                fh.write(chunk)

        loop = asyncio.get_running_loop()
        async with _redact_lock:
            if _pool is None:
                raise HTTPException(503, "Server is shutting down.")
            try:
                counts = await loop.run_in_executor(
                    _pool,
                    run_redaction,
                    str(in_path),
                    str(out_path),
                    seed,
                    image_redaction,
                    enable_ocr,
                    enable_ner,
                    os.getenv("SPACY_MODEL", "en_core_web_sm"),
                )
            except BrokenExecutor:
                # The child died without raising — on this instance that means
                # the kernel OOM-killed it, which permanently breaks the pool.
                # Replace it so the API keeps serving instead of failing every
                # later request.
                logger.exception("Redaction worker died; replacing the pool")
                _pool.shutdown(wait=False, cancel_futures=True)
                _pool = _new_pool()
                raise HTTPException(
                    503, "Document too large or complex to process. Try a smaller file."
                )

        # counts is type -> int only; no PII values leave the worker process.
        return FileResponse(
            path=out_path,
            media_type=DOCX_MIME,
            filename=f"redacted_{Path(file.filename).name}",
            headers={"X-Redaction-Summary": json.dumps(counts)},
            # Delete the temp dir only AFTER the response is fully streamed.
            background=BackgroundTask(shutil.rmtree, tmpdir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        # Never echo exception text to the client — it can contain document contents.
        logger.exception("Redaction failed")
        return JSONResponse({"error": "Redaction failed."}, status_code=500)

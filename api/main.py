"""FastAPI wrapper around the redaction pipeline."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

load_dotenv()  # local dev only — Render sets real env vars directly, this is a no-op there

from src.config import Config
from src.redactor import Redactor
from src.utils import count_by_type

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

app = FastAPI(title="PII Redaction API")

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
    """Cheap liveness probe. Also useful as a warm-up ping (see Phase 8)."""
    return {"status": "ok"}


@app.post("/api/redact")
async def redact(
    file: UploadFile = File(...),
    seed: int = Form(42),
    image_redaction: str = Form("blackout"),
    enable_ocr: bool = Form(True),
    enable_ner: bool = Form(True),
):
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

        config = Config(
            faker_seed=seed,
            enable_ner=enable_ner,
            enable_ocr=enable_ocr,
            image_redaction_mode=image_redaction,
            spacy_model=os.getenv("SPACY_MODEL", "en_core_web_sm"),
            output_dir=tmpdir,
            dry_run=False,
        )
        entities, _summary = Redactor(config=config).redact(
            input_path=in_path, output_path=out_path
        )

        counts = count_by_type(entities)  # type -> int only; no PII values leave the server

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
        import logging
        logging.exception("Redaction failed")
        return JSONResponse({"error": "Redaction failed."}, status_code=500)

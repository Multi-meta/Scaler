# Web Deployment Plan — Next.js on Vercel + FastAPI on Render

Turning the existing CLI (`python -m src.main`) into a web app.

```
Browser ──upload .docx──▶  Next.js (Vercel)  ──direct fetch──▶  FastAPI (Render, Docker)
                            TS / React / App Router              src/redactor.py pipeline
       ◀──redacted .docx + PII counts──────────────────────────  spaCy + Tesseract
```

---

## Two constraints that decide the architecture

Read these first — they drive nearly every choice below.

**1. Tesseract is a system binary, not a pip package.** `src/ocr_detector.py` shells out to
the Tesseract OCR engine. Render's native Python runtime gives you no `apt-get`, so
**the backend must deploy as a Docker service on Render**, not a native Python service.
This is not optional unless you ship with `--no-ocr` permanently.

**2. spaCy `en_core_web_lg` will not fit in 512 MB.** `src/config.py` defaults to
`spacy_model: str = "en_core_web_lg"` (~560 MB on disk, plus RAM to load it). Render's
free/starter tier is 512 MB — it will OOM on boot. You must either drop to
`en_core_web_sm` (~12 MB) or pay for a 2 GB instance.

> ⚠️ **Accuracy caveat:** the F1/precision numbers in `reports/evaluation_report.md` were
> produced with `en_core_web_lg`. If you ship `sm`, NER-detected types (`FULL_NAME`,
> `COMPANY`, `ADDRESS`) will measurably regress. Regex types (email, phone, SSN, credit
> card, IP) are unaffected. Re-run the evaluation on `sm` before quoting any numbers on
> the site.

**Recommendation:** start on `sm` to get end-to-end working cheaply, then upgrade the
Render instance to 2 GB and switch to `lg` via an env var once it's live.

---

## Phase 0 — Decisions & prerequisites

| Decision | Recommended | Why |
|---|---|---|
| Repo layout | Monorepo — add `web/` to this repo | Vercel supports a "Root Directory" setting; keeps eval + API + UI versioned together |
| Who calls the backend | **Browser → Render directly** | Sidesteps Vercel's serverless function timeout entirely. Only needs CORS. |
| Sync or async | Sync + a file-size cap for v1 | A job queue is real work; defer until you actually hit timeouts |
| spaCy model | `en_core_web_sm` first, env-var switchable | Fits in memory; upgrade later |

**Prereqs:** Docker Desktop installed locally, a Render account, a Vercel account.

> **Why "browser → Render directly" matters:** if you proxy through a Next.js route
> handler, you inherit Vercel's function timeout (10 s on Hobby). Redacting a large
> DOCX with OCR takes far longer than that. Calling Render straight from the browser
> has no such limit. The tradeoff is that your Render URL is public — Phase 8 handles that.

---

## Phase 1 — Wrap the pipeline in a FastAPI service (local)

**Goal:** `POST /api/redact` with a `.docx` returns the redacted `.docx` + PII counts.

### 1.1 Add API dependencies

Create `requirements-api.txt` (keeps the CLI's deps clean):

```
-r requirements.txt
fastapi>=0.115.0
uvicorn[standard]>=0.32.0
python-multipart>=0.0.9     # REQUIRED for file uploads — easy to forget, fails at runtime without it
```

### 1.2 Design the response shape

The endpoint must return **two things**: the redacted file and the entity counts.
Cleanest stateless option — file as the body, summary in a custom header:

- Body: the `.docx` bytes
- Header: `X-Redaction-Summary: {"EMAIL":4,"PHONE":2,...}`

This avoids base64 bloat and avoids server-side state. **Gotcha:** browsers cannot read
custom response headers cross-origin unless the server sets `expose_headers` — covered in 1.3.

### 1.3 Create `api/main.py`

```python
"""FastAPI wrapper around the redaction pipeline."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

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
    except Exception as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        # Never echo exception text to the client — it can contain document contents.
        import logging
        logging.exception("Redaction failed")
        return JSONResponse({"error": "Redaction failed."}, status_code=500)
```

> 🔒 **PII discipline.** Note three deliberate choices: the temp dir is deleted via
> `BackgroundTask` (not `finally` — `FileResponse` streams *after* the handler returns,
> so a `finally` would delete the file before it's sent); only **counts** are returned,
> never extracted values; and exception text is never sent to the client. This is the
> same reasoning that already keeps `ground_truth_prospectus.json` out of the repo.

### 1.4 Verify locally

```bash
pip install -r requirements-api.txt && python -m spacy download en_core_web_sm && uvicorn api.main:app --reload
```

Then check it end to end:

```bash
curl -X POST http://localhost:8000/api/redact -F "file=@data/input/input.docx" -D headers.txt -o out.docx
```

✅ **Checkpoint:** `out.docx` opens in Word with fake names, and `headers.txt` contains
`X-Redaction-Summary` with non-zero counts.

---

## Phase 2 — Dockerize the backend

**Goal:** the same result as Phase 1, but inside a container (this is what Render runs).

### 2.1 Create `Dockerfile`

```dockerfile
FROM python:3.11-slim

# Tesseract must come from apt — this is the whole reason we use Docker on Render.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-hin \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt

# Bake the model into the image at BUILD time, never download at runtime.
ARG SPACY_MODEL=en_core_web_sm
RUN python -m spacy download ${SPACY_MODEL}

COPY src/ ./src/
COPY api/ ./api/

ENV PYTHONUNBUFFERED=1 \
    SPACY_MODEL=en_core_web_sm

# Render injects $PORT; shell form is required for variable expansion.
CMD uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
```

> **On `--workers 1`:** each worker loads its own copy of the spaCy model. On a
> memory-constrained instance, more workers = OOM. Scale with Render instances, not workers.

> **On the `tessdata/` folder:** this repo already vendors `eng`, `hin`, and `osd`
> traineddata. The apt packages above make those redundant — but if you'd rather use the
> vendored ones (to pin exact versions), `COPY tessdata/ ./tessdata/` and set
> `ENV TESSDATA_PREFIX=/app/tessdata`, then drop the `-eng`/`-hin` apt packages.

### 2.2 Add `.dockerignore`

Critical — without it you ship the venv, the real PII source document, and git history:

```
.venv/
.git/
__pycache__/
*.pyc
.pytest_cache/
web/
data/
tests/
Red Herring Prospectus.docx
```

### 2.3 Verify

```bash
docker build -t pii-api . && docker run --rm -p 8000:8000 pii-api
```

✅ **Checkpoint:** same `curl` as Phase 1.4 succeeds against the container. Also run
`docker stats` while a request is in flight and note peak memory — that number picks
your Render plan.

---

## Phase 3 — Deploy the backend to Render

1. Commit and push `Dockerfile`, `.dockerignore`, `api/`, `requirements-api.txt`.
2. Render Dashboard → **New → Web Service** → connect the `Multi-meta/Scaler` repo.
3. Settings:
   - **Runtime:** Docker (auto-detected from the `Dockerfile`)
   - **Instance type:** see the memory note below
   - **Health check path:** `/healthz`
   - **Environment variables:** `SPACY_MODEL=en_core_web_sm`, `FRONTEND_ORIGIN` (fill in after Phase 6)
4. Deploy, then watch the log stream for the spaCy load and any OOM kill.

**Instance sizing** (verify current pricing — plans change):

| Plan | RAM | Verdict |
|---|---|---|
| Free | 512 MB | Works with `sm`, but spins down after ~15 min idle → ~50 s cold start |
| Starter | 512 MB | Same RAM, no spin-down. Good default for a demo. |
| Standard | 2 GB | Required for `en_core_web_lg` |

✅ **Checkpoint:** `curl https://<your-service>.onrender.com/healthz` returns `{"status":"ok"}`,
and the full `curl` upload from 1.4 works against the live URL.

---

## Phase 4 — Scaffold the Next.js frontend

```bash
npx create-next-app@latest web --typescript --tailwind --eslint --app --src-dir --import-alias "@/*"
```

Add to the repo's `.gitignore`:

```
web/node_modules/
web/.next/
web/out/
.vercel
```

Create `web/.env.local`:

```
NEXT_PUBLIC_API_URL=http://localhost:8000
```

> `NEXT_PUBLIC_` prefix is required — the browser makes this call, so the value must be
> inlined into the client bundle at build time.

✅ **Checkpoint:** `npm run dev` in `web/` serves the starter page on `:3000`.

---

## Phase 5 — Build the UI

**Goal:** upload → options → progress → counts table + download.

### 5.1 Types — `web/src/lib/types.ts`

```typescript
export type PIIType =
  | "FULL_NAME" | "EMAIL" | "PHONE" | "ADDRESS" | "COMPANY"
  | "SSN" | "CREDIT_CARD" | "IP_ADDRESS" | "DOB";

export type RedactionSummary = Partial<Record<PIIType, number>>;

export interface RedactionOptions {
  seed: number;
  imageRedaction: "blackout" | "selective";
  enableOcr: boolean;
  enableNer: boolean;
}

export interface RedactionResult {
  summary: RedactionSummary;
  blob: Blob;
  filename: string;
}
```

### 5.2 API client — `web/src/lib/api.ts`

```typescript
import type { RedactionOptions, RedactionResult, RedactionSummary } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL!;

export async function redactDocument(
  file: File,
  opts: RedactionOptions,
): Promise<RedactionResult> {
  const body = new FormData();
  body.append("file", file);
  body.append("seed", String(opts.seed));
  body.append("image_redaction", opts.imageRedaction);
  body.append("enable_ocr", String(opts.enableOcr));
  body.append("enable_ner", String(opts.enableNer));

  const res = await fetch(`${API_URL}/api/redact`, { method: "POST", body });

  if (!res.ok) {
    const detail = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(detail.error ?? detail.detail ?? "Redaction failed");
  }

  // Readable only because the API sets expose_headers (Phase 1.3).
  const raw = res.headers.get("X-Redaction-Summary");
  const summary: RedactionSummary = raw ? JSON.parse(raw) : {};

  return { summary, blob: await res.blob(), filename: `redacted_${file.name}` };
}
```

### 5.3 Components to build

| Component | Responsibility |
|---|---|
| `FileDropzone.tsx` | Drag-drop + click-to-browse; reject non-`.docx` and >10 MB **client-side** |
| `OptionsPanel.tsx` | Seed, image mode, OCR/NER toggles — mirrors the CLI flags |
| `ProgressState.tsx` | Indeterminate spinner + elapsed timer; warn "first request may take ~50 s" on cold start |
| `ResultsTable.tsx` | Counts per PII type + total, plus the download button |

Download handler:

```typescript
const url = URL.createObjectURL(result.blob);
const a = document.createElement("a");
a.href = url; a.download = result.filename; a.click();
URL.revokeObjectURL(url);
```

> ⚠️ **Mirror the `selective` warning in the UI.** `src/main.py` documents that selective
> image redaction is *"best-effort, NOT leak-proof, and requires human review"*. If the UI
> offers that mode, it must surface that warning — a user trusting a silent toggle with a
> scanned ID card is the worst failure mode this app has.

✅ **Checkpoint:** with the Docker backend running locally, a real `.docx` round-trips
through the browser and downloads correctly redacted.

---

## Phase 6 — Deploy the frontend to Vercel

1. Vercel → **Add New → Project** → import the same repo.
2. **Root Directory: `web`** ← the single most-missed setting in a monorepo.
3. Framework preset: Next.js (auto-detected).
4. Environment variable: `NEXT_PUBLIC_API_URL=https://<your-service>.onrender.com`
5. Deploy.

✅ **Checkpoint:** the Vercel URL loads and the options panel renders.

---

## Phase 7 — Connect the two

The pieces work individually; this is where CORS bites.

1. In Render, set `FRONTEND_ORIGIN=https://<your-app>.vercel.app` and redeploy.
2. Confirm the `allow_origin_regex` from 1.3 covers preview deploys (`*.vercel.app`).
3. In the browser devtools **Network** tab, verify:
   - the `OPTIONS` preflight returns 200
   - the `POST` response carries `Access-Control-Expose-Headers: X-Redaction-Summary`

**If counts render as empty but the file downloads fine**, that is *always* the
`expose_headers` line — the request succeeded and the browser silently stripped the header.

✅ **Checkpoint:** full flow works from the public Vercel URL.

---

## Phase 8 — Hardening

| Item | Action |
|---|---|
| Cold starts | Ping `/healthz` on frontend mount to warm the dyno while the user picks a file |
| Abuse | Add `slowapi` rate limiting (e.g. 5 uploads/min/IP) — the API URL is public |
| Size caps | Enforced both client-side (5.3) and server-side (1.3) — keep both |
| Timeouts | Add an `AbortController` with a ~5 min ceiling in `api.ts` |
| Large files | If uploads routinely time out, move to a job queue: `POST` → `202 {job_id}` → poll `GET /api/jobs/{id}` |
| Secrets | Nothing sensitive exists yet — keep it that way; never log document text |
| Retention | Confirm no writes outside `tempfile`; Render disks are ephemeral by default — **do not** attach a persistent disk |

---

## Effort estimate

| Phase | Scope | Rough effort |
|---|---|---|
| 1–2 | FastAPI wrapper + Docker | half a day |
| 3 | Render deploy + memory tuning | 1–3 h (mostly OOM/build iteration) |
| 4–5 | Next.js UI | 1 day |
| 6–7 | Vercel + CORS wiring | 1–2 h |
| 8 | Hardening | half a day |

**Critical path:** Phase 2 → 3. Everything else is predictable; container memory and
Tesseract paths are where the surprises live. Get a `curl` working against the live
Render URL before writing a single line of frontend code.

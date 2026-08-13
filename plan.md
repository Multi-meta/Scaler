# PII Redaction Tool — Compliance Audit & Completion Plan

**Assignment:** `Enterprise Data - Assignment.pdf`
**Audited:** 2026-08-13
**Source document:** `Red Herring Prospectus.docx` (located in the project root 2026-08-13)
**Verdict:** ❌ **Not submission-ready.** Strong code skeleton, but it has never been run against the real document, is not runnable in this environment as pinned, visibly corrupts text on a smaller test document, and — newly discovered — the real document embeds two scanned government ID cards whose PII is entirely inside images. The existing pipeline has zero image-handling capability.

---

## Part 0 — What's Actually In The Document

Before planning further, the document was profiled directly (zip/XML inspection — no dependencies required):

| Property | Value |
|---|---|
| File | `Red Herring Prospectus.docx`, 1.8 MB |
| Internal parts | 168 (zip entries) |
| `word/document.xml` | 12 MB uncompressed |
| Text runs (`<w:t>`) | 48,200 |
| Total characters / words | ~325,000 chars / ~47,000 words |
| Sections (header/footer pairs) | 74 headers, 74 footers — this is a bundle of multiple sub-documents merged into one docx, each carrying its own section break |
| Embedded images | 5 |

**This is a real SEBI-style Red Herring Prospectus** for an IPO — company **KSH International**, lead managers **Nuvama**, **ICICI Securities**, registrar **MUFG Intime**. Scale is roughly 150–250 printed pages. A handful of raw keyword scans on the extracted body text already surfaced signal that shapes the plan below:

| Pattern searched | Hits | Note |
|---|---|---|
| `Director\|Promoter` | 270 | Names of directors/promoters/KMP appear constantly — this is a *statutory disclosure document*; see policy note in §0.2 |
| Email addresses | 52 | e.g. `cs.connect@kshinternational.com`, `ksh.ipo@nuvama.com` |
| `Address` keyword | 20 | |
| `PAN` keyword | 2 (body text) | Bulk of PAN/Aadhaar detail is in the **images**, not body text |
| IPv4-shaped pattern | 1 — `0.000.000.240` | **Already a live false positive** — a page/version artifact, not an IP. Confirms the regex-hardening item in the original audit (§2.8) is not theoretical. |
| 10-digit Indian mobile pattern | 1 | |

### 0.1 Embedded images — the real discovery

| File | Size | Content | Redaction needed? |
|---|---|---|---|
| `image1.png` / `image1.jpeg` / `image2.jpeg` / `image2.png` | 6–19 KB | **KSH company logo** (red/black wordmark) | ❌ No — not PII |
| `image3.png` / `image3.jpeg` | ~2–7 KB | **MUFG Intime logo** | ❌ No — not PII |
| `image4.png` | 770 KB | **Scanned Indian Income-Tax PAN card**: name `VISHAL SINGH`, father's name `SUGRIV SINGH`, PAN `NBWPS1951N`, DOB `06/05/2000`, photo, signature, QR code, NSDL office address on reverse | ✅ **Yes — high-severity PII** |
| `image5.png` | 490 KB | **Scanned Aadhaar card**: name `MERAJ KHAN` (मेराज खान), father's name `Sudhdan Khan`, Aadhaar number `2943 6593 3461`, DOB `12/12/1988`, address in Uttar Pradesh, photo, QR code | ✅ **Yes — high-severity PII** |

The existing pipeline (`DocumentProcessor`, `RegexDetector`, `NERDetector`) only ever touches `python-docx` **text runs**. It has no code path that looks inside `word/media/*` at all. Two of five images in the actual assignment document contain exactly the kind of PII the assignment asks about — arguably more sensitive than anything in the body text (national ID numbers + biometric photos) — and the current tool would ship them untouched in the "redacted" output.

**This is why the OCR phase below is not optional polish — it's required for the deliverable to be honest.**

### 0.2 Policy call: statutory-disclosure names vs. PII

A Red Herring Prospectus is legally required to name real people (promoters, directors, KMP, auditors) and their addresses — this is public-record disclosure, not incidental leakage. The assignment's own rubric explicitly invites this kind of judgment call: *"avoid redacting things that weren't actually PII … reasonable either way, just be explicit about your choice."*

**Decision (documented, not silently applied):** redact uniformly per the assignment's 9 categories regardless of the document's public-filing status. Rationale: (a) the assignment's worked example treats names/emails/phones as unconditionally redactable, (b) building a "public figure" exemption is itself a hard, error-prone classification problem out of scope for 24 hours, (c) it matches this tool's already-stated recall-biased philosophy. This will be stated plainly in the README as a chosen tradeoff, not hidden.

### 0.3 Extending the PII taxonomy for this document

The assignment lists SSNs as a required type. This document is Indian and has no SSNs — its equivalents are **Aadhaar** (national ID) and **PAN** (tax ID), both of which appear in the images and possibly in body text. These will be added as two extra detected types, framed in the README as *"the SSN-equivalent categories for an Indian document, added because the source document contains them — not required by the assignment but necessary for the tool to be honest about this specific input."*

- **PAN**: `[A-Z]{5}[0-9]{4}[A-Z]` (e.g. `NBWPS1951N`) — validated by format only, no public checksum.
- **Aadhaar**: 12 digits, conventionally grouped `\d{4}\s?\d{4}\s?\d{4}`, first digit ∈ {2–9} — format + Verhoeff-checksum validation available and will be used to cut false positives (the same design pattern already used for Luhn on credit cards).

---

## Part 1 — Compliance Matrix (unchanged from initial audit, still accurate)

### Deliverables

| # | Requirement | Status |
|---|---|---|
| 1 | Source code for the redaction script | ✅ Done (needs the new image-handling modules) |
| 2 | The redacted output file in docx | ❌ Wrong document was ever run; and even against the right document, images pass through unredacted today |
| 3 | Short README (approach, tradeoffs, FP/FN) | ⚠️ Too long, and several claims don't match the code — see original §2.6 |
| 4 | Evaluation approach + report with accuracy, precision, recall | ⚠️ Present but computed on the wrong (self-generated) document |

### Required PII types — status unchanged from initial audit; see original findings:
Full names, emails, phones, companies, addresses, SSNs, credit cards, DOB, IPs are all implemented at the regex/NER level with the defects already catalogued in Part 2 of the original audit (label-redaction false positives, cross-paragraph span bleed, merged-cell offset corruption, IPv4 false positives — now empirically confirmed via `0.000.000.240` above).

---

## Part 2 — Step-Wise Completion Plan

> Phases 0–1 are prerequisites. Phase 2 (OCR/image redaction) is new and is the highest-risk, highest-value addition. Phases 3–6 are the original text-pipeline hardening work, still fully applicable. Phase 7 packages everything.

---

### ✅ Phase 0 — Locate and profile the input document — **DONE**

Completed above. `Red Herring Prospectus.docx` confirmed present at the project root, profiled via zip/XML inspection (no dependencies needed), 5 images extracted and visually inspected.

---

### Phase 1 — Make the project runnable *(~30 min)*

**Step 1.1** Create an isolated environment:
```bash
python -m venv .venv
```

**Step 1.2** Fix [requirements.txt](requirements.txt) for Python 3.13 (system Python here is 3.13.0; `spacy==3.7.5` has no cp313 wheel and will try to source-build). Relax pins:
```
python-docx>=1.1.2
spacy>=3.8.0
Faker>=26.0.0
phonenumbers>=8.13.43
pytest>=8.3.2
pytest-cov>=5.0.0
Pillow>=11.0.0
pytesseract>=0.3.13
```
Drop `pydantic`, `regex`, `colorlog`, `tqdm` — unused anywhere in `src/`.

**Step 1.3** Install and download the spaCy model:
```bash
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m spacy download en_core_web_lg
```
Fall back to `en_core_web_sm` only if `lg` fails to install; record which one was actually used, and make [config.py](src/config.py:64) match (currently defaults to `sm` while the README claims `lg` — pick one, document it).

**Step 1.4** Install the OCR engine (see Phase 2 for the tool decision) — done here so Phase 1's "project runs" checkpoint includes OCR.

**Step 1.5** Run the existing suite and record the true baseline before touching detection logic:
```bash
.venv\Scripts\python -m pytest tests/ -v
```
Fix failures first. Do not tune detectors on a red test suite.

**Exit criteria:** `pytest` green; `python -m src.main --input data/input/input.docx --dry-run` completes on the existing synthetic sample.

---

### Phase 2 — OCR pipeline for image-based PII *(NEW — ~2–2.5 hrs, the highest-value addition)*

#### 2.1 Tool decision

| Option | Pros | Cons |
|---|---|---|
| **Tesseract + `pytesseract`** (default) | Lightweight, standard, well-documented, `winget install --id UB-Mannheim.TesseractOCR --silent` can install the binary unattended on this machine | These ID images are **photographed cards** (glare, skew, background) rather than flatbed scans — Tesseract is weaker on natural-scene photos than on clean documents |
| **EasyOCR** (fallback) | Pure `pip install`, no system binary, notably more robust on angled/lit real-world photos, native multi-language (needed — cards mix Hindi and English) | Pulls PyTorch (large download), slower, adds real install risk on top of the spaCy pin issue already being fixed in Phase 1 |

**Decision:** try Tesseract first (`hin+eng` language packs, since the cards are bilingual) since it's fast to stand up; **spot-check OCR output against the two known images** (`image4.png`, `image5.png`) with expected strings (`NBWPS1951N`, `2943 6593 3461`, `VISHAL SINGH`, `MERAJ KHAN`). If Tesseract misses the ID-number strings on either card, fall back to EasyOCR for image PII detection specifically — the text pipeline (spaCy) is unaffected either way.

Note precisely what OCR needs to achieve here: because of the redaction strategy chosen in 2.4, OCR does **not** need pixel-perfect transcription — it only needs to reliably answer "does this image contain PII-shaped text," which is a much lower bar than full transcription accuracy.

#### 2.2 Extract and classify images

New module `src/image_extractor.py`:
- Walk the docx zip package, pull every `word/media/*` part with its internal path and bytes.
- For each image, run OCR (via `src/ocr_detector.py`, a thin wrapper returning text + word-level bounding boxes — `pytesseract.image_to_data(..., output_type=Output.DICT)`).
- **Classify** each image as `LOGO` (skip) vs `CONTAINS_PII` (redact) using:
  - OCR text length below a small threshold (e.g. <15 characters) → almost certainly a logo/wordmark → skip.
  - Presence of any PII-shaped token in the OCR text (run the *same* `RegexDetector` + new PAN/Aadhaar detectors against OCR output) → `CONTAINS_PII`.
  - This correctly routes `image1`–`image3` (logos, near-zero OCR text, no PII pattern) to skip, and `image4`/`image5` (dense text, PAN/Aadhaar/DOB patterns present) to redact.

#### 2.3 Detect PII within OCR'd text

Reuse the existing `RegexDetector` unchanged (it already handles DOB, and will handle PAN/Aadhaar once added in Phase 1.2/Part 0.3) plus a lightweight NER pass for the printed names (`VISHAL SINGH`, `MERAJ KHAN`) — OCR text is short and clean enough for spaCy to run on directly.

#### 2.4 Redaction strategy — whole-image blackout (default), box redaction (stretch)

**Default approach:** any image classified `CONTAINS_PII` is replaced **in its entirety** with a solid placeholder (black rectangle, or a neutral gray box with centered text `[REDACTED — CONTAINS PII]`), same pixel dimensions as the original so document layout doesn't shift.

**Why whole-image, not surgical box redaction over just the detected text spans:** these ID cards also contain a **face photograph** and a **handwritten signature** — both PII, neither detectable by OCR (OCR only finds text). Box-redacting only the OCR-detected regions would leave the photo and signature exposed, which is worse than doing nothing because it creates false confidence that the image was handled. Whole-image blackout is the safe default and matches this tool's already-documented recall-biased philosophy (§ tradeoffs in the original README).

**Stretch goal, time-permitting:** implement box-level redaction as an opt-in mode — draw black rectangles over the union of OCR word-boxes for each detected PII span (name, DOB, ID number) using Pillow's `ImageDraw`, **plus** a fixed rectangle over the top-left photo region and the "Signature" line (both are in consistent, describable positions on these two card layouts). Document this explicitly as best-effort/document-type-specific, not general.

#### 2.5 Re-embedding the redacted image into the docx

`python-docx` has no supported "replace this image's bytes in place" API. The reliable technique: after all **text** redaction is applied and the intermediate docx is saved via `python-docx` (Phase 3), do one final **zip-level post-process** pass:
1. Open the saved docx as a `zipfile.ZipFile`.
2. Create a new zip, copying every entry byte-for-byte **except** the media parts flagged `CONTAINS_PII`, whose bytes are swapped for the redacted placeholder image (same format/extension).
3. Write the new zip to the final output path.

This is the standard, safe way to touch OOXML media parts without fighting the `python-docx` object model. Implement as `src/docx_image_patcher.py` with one function: `patch_images(docx_path, image_replacements: dict[str, bytes], output_path)`.

#### 2.6 Tests

- `tests/test_image_classification.py` — feed `image1.png`…`image5.png` (copied into `tests/fixtures/`) through the classifier; assert logos → skip, ID cards → `CONTAINS_PII`.
- `tests/test_image_redaction.py` — assert the output docx's `image4`/`image5` parts differ from the originals (blacked out), and `image1`–`image3` parts are byte-identical to the originals (logos untouched).

**Exit criteria:** running the full pipeline on `Red Herring Prospectus.docx` produces an output docx where opening it in Word shows the PAN and Aadhaar card images as solid redacted placeholders, and the three logos are visually unchanged.

---

### Phase 3 — Ground truth for a 47,000-word document *(revised scope, ~90 min)*

The original plan assumed hand-annotating an entire document was feasible. At ~47,000 words / ~150–250 pages, full manual annotation is not realistic inside a 24-hour budget alongside everything else. **Scoping decision (stated explicitly in the README, not silently applied):** the *tool* runs redaction over the **entire** document (that's the actual deliverable), but **ground truth for evaluation** is built from a representative sample:

- The two embedded ID-card images (100% coverage — small, fixed set, highest severity).
- 3–4 representative *sections* selected for genuine PII density using the keyword scan already done in Part 0 (e.g. a KYC/personal-details section, the directors/promoters section, the contact-details/registrar section) — roughly 3,000–5,000 words of hand-reviewed text.
- A few dozen additional PII instances found via the same keyword-sampling technique used in Part 0 (search for `email`, `PAN`, `phone`-shaped, `address`-context) scattered across the rest of the document, spot-checked rather than exhaustively read.

Steps:
1. Extract text per-section (paragraph/run offsets) rather than one flat 325K-char blob — this also directly supports Phase 5's per-paragraph NER fix.
2. Hand-annotate the sampled sections + image OCR text into `data/evaluation/ground_truth_prospectus.json`, same schema as today (`text`, `entity_type`, `start`, `end`), plus an `image_ref` field for the two ID-card entries (offsets don't apply to images).
3. Write a small verifier: for every text entry, assert `full_text[start:end] == text`; fail loudly on mismatch (character offsets on a 325K-char string are easy to get wrong by hand).
4. Write the sampling methodology into the evaluation report explicitly — this is itself a defensible answer to "explain your evaluation approach."

**Exit criteria:** ground-truth file with verified offsets covering the sampled sections + both images, and one paragraph in the eval report explaining why full-document annotation wasn't attempted.

---

### Phase 4 — Fix precision: stop redacting labels and structural artifacts *(~45 min)*

Unchanged from the original audit (§2.3) — still the single highest-value text-pipeline fix, and now has a second confirmed real-world case (`0.000.000.240` as a false IP).

1. Stop-list gate on [ner_detector.py](src/ner_detector.py) for known non-PII terms observed as false positives (seed from the synthetic-sample run: `social security`, `credit card`, `financial information`, `dob`, `ip`, `aadhaar`, `pan`, `performance review`, etc.).
2. Structural gate: reject spans that are section headings or sit left of a `:` on their line (field labels).
3. Same gating extended to `FULL_NAME`.
4. Tighten [regex_detector.py:109](src/regex_detector.py:109)'s IPv4 pattern with a negative look-behind/ahead so version-like or page-artifact number groups (`0.000.000.240`) don't match — add this exact string as a regression-test negative case, since it's real evidence from the real document.
5. Re-measure precision/recall after each gate; record deltas — good material for the README's tradeoffs section.

**Exit criteria:** COMPANY precision > 0.85 on the synthetic sample (regression baseline); `0.000.000.240` no longer flagged as an IP.

---

### Phase 5 — Fix span-boundary and structural bugs *(~45 min)*

Unchanged from original audit (§2.4, §2.8) — even more important now given real scale and heavy table/merged-cell use typical of a prospectus:

1. Run NER per-paragraph via `nlp.pipe()` rather than on one flattened string (fixes `'Rashi Patil\nDate of Birth'`-style span bleed).
2. Defensive clamp: truncate any entity span at the first `\n`.
3. Regression test asserting no entity's `original_text` contains `\n`.
4. Fix merged-cell double-counting in [document_processor.py:190](src/document_processor.py:190).
5. Fix multi-section header/footer resolution in [document_processor.py:336](src/document_processor.py:336) — this document has **74 sections**, so the existing "return on first section" bug will actively misfire, not just theoretically.
6. Seed the RNG in `_generate_valid_luhn` ([replacement.py:96](src/replacement.py:96)).

**Exit criteria:** regression tests pass; replacement count equals detection count when run on the real document.

---

### Phase 6 — Produce the real deliverables *(~45 min)*

1. Run the full pipeline (text + image) end to end:
```bash
.venv\Scripts\python -m src.main --input "Red Herring Prospectus.docx" --output data/output/redacted_prospectus.docx --evaluate --ground-truth data/evaluation/ground_truth_prospectus.json
```
2. **Open the output in Word and read it** — check text redactions read naturally, and visually confirm the PAN/Aadhaar images are blacked out while the KSH/MUFG logos are untouched. This is what a reviewer will do first.
3. Delete the stale [reports/evaluation_report_computed.md](reports/evaluation_report_computed.md) — ship exactly one report.
4. Rewrite [reports/evaluation_report.md](reports/evaluation_report.md) against the real run: accuracy, precision, recall (as literally requested by the PDF), per-type table, the sampling methodology from Phase 3, error analysis with real examples from this run, and a short section specifically on the image/OCR results (2 images redacted, 3 logos correctly left alone, OCR tool used and its accuracy caveats).

**Exit criteria:** one redacted docx from the real document (text + images both handled), one evaluation report with all three requested metrics plus the image-redaction results.

---

### Phase 7 — README and packaging *(~30 min)*

1. Restructure [README.md](README.md): a 10-line summary up top (approach, libraries incl. OCR engine used, headline metrics, top tradeoff), full depth below a `## Details` fold.
2. Correct inaccurate claims (model default mismatch, entity-count example, ground-truth description).
3. Explicitly cover, each in a short paragraph: hybrid regex+NER+OCR approach and why; third-party libraries (spaCy, Faker, phonenumbers, python-docx, pytesseract/EasyOCR); the label-redaction bug found and fixed (strength — shows measurement-driven iteration); the statutory-disclosure policy call from §0.2; the whole-image-vs-box redaction tradeoff from §2.4; known false negatives (non-English names outside the two OCR'd cards, DOBs without keywords, addresses in unusual formats).
4. Fix [.gitignore](.gitignore): remove the `data/output/` / `data/input/*.docx` exclusions (or negate them) so the actual deliverable isn't accidentally excluded if this becomes a git repo.
5. `git init`, commit, verify the redacted docx and report are tracked.
6. Clean clone/install/run verification — confirm someone other than the author can reproduce the reported numbers.

**Exit criteria:** a reviewer can clone, install, run one command, and reproduce the reported metrics and the redacted document.

---

## Part 3 — Effort Summary

| Phase | Work | Est. | Priority |
|---|---|---|---|
| 0 | Locate & profile document | done | ✅ |
| 1 | Environment + dependency fixes | 30 min | 🔴 Blocking |
| 2 | **OCR pipeline for image PII** | 2–2.5 hrs | 🔴 Critical (new) |
| 3 | Ground truth (sampled, real document) | 90 min | 🔴 Critical |
| 4 | Precision gating | 45 min | 🔴 Critical |
| 5 | Span/structural bug fixes | 45 min | 🟠 High |
| 6 | Generate real deliverables | 45 min | 🔴 Critical |
| 7 | README + packaging | 30 min | 🟠 High |

**Total: ~7–7.5 hours** — still comfortably inside the 24-hour window, but no longer a small task; the OCR/image-redaction work roughly doubles the original estimate and is the single biggest addition.

---

## Part 4 — What Is Already Good (unchanged)

Layered architecture, `BaseDetector` ABC + registry, the validator layer (Luhn/phonenumbers/ipaddress), the consistency cache for repeated PII, deterministic seeding, reverse-order replacement, privacy-safe logging, and the entity-accuracy-over-raw-accuracy reasoning are all sound and should be kept as-is. The new image-handling modules (`image_extractor.py`, `ocr_detector.py`, `docx_image_patcher.py`) are designed to slot into this same architecture as additional pipeline stages, not a parallel system.

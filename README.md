# PII Redaction Tool

A hybrid regex + NER + OCR pipeline that detects and replaces personally identifiable information (PII) in `.docx` documents — including PII embedded in images — with realistic fake values, preserving document structure and formatting.

## Summary

- **Approach:** regex + validators (Luhn, `phonenumbers`, `ipaddress`, Verhoeff) for structured PII (email, phone, SSN, credit card, IP, DOB, PAN, Aadhaar); spaCy NER for unstructured PII (names, companies, addresses); Tesseract OCR for PII embedded in images (scanned ID cards). Third-party libraries: `python-docx`, `spaCy`, `Faker`, `phonenumbers`, `Pillow`, `pytesseract`.
- **Tested against the real assignment document** (`Red Herring Prospectus.docx`, a real ~47,000-word SEBI IPO prospectus containing two scanned Indian government ID cards), not just a synthetic sample. See [reports/evaluation_report.md](reports/evaluation_report.md) for full results.
- **Headline results:** synthetic-sample overall Precision 0.828 / Recall 0.800 / F1 0.814. Real-document region-restricted (see below) Precision 0.507 / Recall 0.795 / F1 0.619. Both ID-card images correctly detected and redacted; all 6 logo images correctly left untouched.
- **Biggest tradeoff:** the real document is too large to hand-annotate exhaustively (~47,000 words), so precision on it is only validly measured within three representative sections that were actually read and verified — not the whole document. This is explained in detail in the evaluation report, not glossed over.
- **Deliberate design choice:** a Red Herring Prospectus is a statutory disclosure document that legally must name real promoters/directors — this tool redacts them anyway, uniformly with every other PII category, rather than building a "public figure" exemption.

---

## ⚡ Live Demo & Performance Notice

> **Live demo:** [https://scaler-mocha.vercel.app](https://scaler-mocha.vercel.app) — Frontend on Vercel (free tier), API on Render (free tier).

**Please read this before testing the live URL:**

The live deployment runs on **Render's free tier** which provides a shared CPU with ~512 MB RAM. This means:

- **First request after idle:** Render free-tier instances spin down after 15 minutes of inactivity. The very first request will take **~50 seconds** to wake the server up. Subsequent requests are fast.
- **Large documents with NER + OCR enabled:** Running the spaCy NER model (names, companies, addresses) and Tesseract OCR (for images inside the document) on a large file like the ~2 MB Red Herring Prospectus can take **3–5 minutes** on the free cloud tier — the exact same job completes in **~20 seconds locally** on a modern laptop. This is a cloud infrastructure constraint, not a pipeline performance issue.

**For the best experience, please run locally** (instructions below). On a local machine, even the full NER + OCR pipeline on the largest test document finishes in under 30 seconds.

### Running Locally (Recommended)

**Backend (FastAPI):**
```bash
# Clone the repo
git clone https://github.com/Multi-meta/Scaler.git
cd Scaler

# Create virtualenv and install dependencies
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

pip install -r requirements.txt
python -m spacy download en_core_web_sm

# Start the API (runs on http://localhost:8000)
uvicorn api.main:app --reload
```

**Frontend (Next.js) — in a new terminal:**
```bash
cd web
cp .env.example .env.local
# Edit .env.local and set: NEXT_PUBLIC_API_URL=http://localhost:8000

npm install
npm run dev
# Open http://localhost:3000
```

Upload any `.docx` file, click **Redact document**, and the redacted copy downloads automatically. ✅

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Features](#features)
3. [Supported PII Types](#supported-pii-types)
4. [Architecture](#architecture)
5. [Detection Approach](#detection-approach)
6. [Image / OCR Redaction](#image--ocr-redaction)
7. [Replacement Strategy](#replacement-strategy)
8. [Installation](#installation)
9. [Usage](#usage)
10. [Project Structure](#project-structure)
11. [Testing](#testing)
12. [Evaluation](#evaluation)
13. [Tradeoffs & Limitations](#tradeoffs--limitations)
14. [Security & Privacy](#security--privacy)
15. [Future Improvements](#future-improvements)

---

## Problem Statement

Business documents (prospectuses, HR records, onboarding forms, contracts) routinely contain PII in both text and embedded images — names, phone numbers, emails, government ID numbers, scanned identity documents. Sharing these documents externally or using them for analysis/training creates privacy and regulatory risk. This tool detects PII across both text and images and replaces it with realistic-looking but entirely fake alternatives.

---

## Features

| Feature | Detail |
|---|---|
| 9 required PII types + 2 extensions | EMAIL, PHONE, FULL_NAME, COMPANY, ADDRESS, SSN, CREDIT_CARD, DOB, IP_ADDRESS, plus PAN and AADHAAR (India's SSN-equivalents, added because the real source document contains them) |
| Hybrid detection | Regex + NER (spaCy) + OCR (Tesseract) for PII embedded in images |
| Validated detection | Luhn (credit cards), `phonenumbers` (phones), `ipaddress` (IPs), Verhoeff checksum (Aadhaar) |
| Image redaction | Scanned ID cards / photos containing PII are detected via OCR and replaced with a redaction placeholder; non-PII images (logos) are left untouched |
| Consistent replacements | Same PII → same fake value throughout the document |
| Deterministic | Fixed seed → reproducible output |
| Format-preserving | Replacement values match original format (Indian phone → Indian phone) |
| DOCX structure preserved | Paragraphs, tables (including merged cells), headers/footers (including multi-section documents), bold/italic/underline |
| Precision-gated NER | Legal defined-term / generic-noun / regulator-acronym filters, built from evidence gathered by running against a real 47,000-word document — see [ner_detector.py](src/ner_detector.py) |
| Per-paragraph NER | Prevents entity spans from bleeding across paragraph breaks |
| Evaluation framework | Precision, Recall, F1, Entity Accuracy per type, with region-restricted evaluation support for large documents with partial ground truth |
| Privacy-safe logging | Never logs raw PII values |
| 214 unit/integration tests | Covering all PII types, image classification/redaction, and every bug found while testing against the real document |

---

## Supported PII Types

| Type | Detection Method | Validation |
|---|---|---|
| `EMAIL` | Regex | Structural check |
| `PHONE` | Regex | `phonenumbers` (Google libphonenumber) |
| `SSN` | Regex | Area/group/serial range rules |
| `CREDIT_CARD` | Regex | Luhn algorithm |
| `IP_ADDRESS` | Regex | Python `ipaddress` module |
| `DOB` | Regex (context-gated) | Requires DOB keyword |
| `FULL_NAME` | spaCy NER (`PERSON`) | Confidence threshold + precision gates |
| `COMPANY` | spaCy NER (`ORG`) | Confidence threshold + precision gates |
| `ADDRESS` | spaCy NER (`GPE`/`LOC`) + heuristic | Address context check + legal-citation gate |
| `PAN` *(extension)* | Regex | Structural format (5 letters + 4 digits + 1 letter) |
| `AADHAAR` *(extension)* | Regex | Verhoeff checksum (same role Luhn plays for credit cards) |

**Why PAN and Aadhaar?** The assignment requires SSN detection. The real source document is Indian and contains no SSNs — its actual equivalents are PAN (tax ID) and Aadhaar (national ID), both of which appear in the two embedded ID card images. Adding them keeps the tool honest about this specific input rather than silently missing India's most sensitive ID number formats.

---

## Architecture

```
Input DOCX
    │
    ▼
DocumentProcessor          ← python-docx: extract text + build offset map
    │                         (deduplicates merged table cells; tracks
    │                          section index for multi-section headers/footers)
    ├─► RegexDetector      ← EMAIL, PHONE, SSN, CREDIT_CARD, IP, DOB, PAN, AADHAAR
    │
    └─► NERDetector        ← FULL_NAME, COMPANY, ADDRESS (spaCy, per-paragraph,
    │                          precision-gated)
    ▼
EntityMerger               ← resolve overlaps, apply confidence thresholds
    │
    ▼
ReplacementEngine          ← generate deterministic fake values (Faker, seeded)
    │
    ▼
DocumentProcessor          ← apply text replacements to DOCX runs
    │
    ▼
[Image pipeline]           ← extract_images → OCRDetector (classify PII vs.
    │                          logo, reusing RegexDetector on OCR'd text) →
    │                          build_redacted_placeholder → docx_image_patcher
    │                          (zip-level swap of only the PII-bearing images)
    ▼
OutputValidator             ← verify output correctness
    │
    ▼
Redacted DOCX  +  predictions.json  +  EvaluationReport
```

### Why this architecture?

1. **Extract once**: the document string is built once; detectors operate on it without repeated DOCX traversal.
2. **Separate detection from replacement**: detectors return `PIIEntity` objects, the merger resolves conflicts, the replacement engine assigns fake values. Each step is independently testable.
3. **Reverse-order text replacement**: applying replacements end-to-start prevents offset drift when replacement lengths differ from originals.
4. **Image redaction as a separate post-pass over the saved file**: `python-docx` has no supported API to swap an embedded image's bytes in place, so the image pipeline operates at the zip-archive level, after text redaction is already saved — keeping the two concerns (text runs vs. binary media parts) cleanly separated.

---

## Detection Approach

### Why regex for structured PII, NER for unstructured PII?

Regex captures syntactically rigid formats precisely (an email must contain `@`+TLD; a credit card must be 13–19 digits and pass Luhn). It is not sufficient alone — a 16-digit sequence could be an invoice number — so every regex candidate is passed through a validator (Luhn, `phonenumbers`, `ipaddress`, SSN range rules, Verhoeff). Names and organizations have no reliable syntactic signature ("Rashi Patil" and "Annual Report" are structurally identical two-capitalized-word phrases), so NER uses contextual/learned features instead. NER alone is imprecise at span boundaries and can confuse names, organizations, and legal-drafting terminology — see the precision-gating section below for exactly how that showed up in practice.

### Precision gating — built from real evidence, not speculation

Running the *ungated* detector against the real 47,000-word document produced **2,281 COMPANY detections**, the large majority false positives. Direct inspection of those false positives (not guesswork) revealed three systematic failure modes, each now gated in [ner_detector.py](src/ner_detector.py):

1. **Legal defined-term back-references.** Prospectus drafting capitalizes defined terms and refers back to them as `"the X"` / `"our X"` (`"the SEBI ICDR Regulations"`, `"our Promoter Group"`). Real company names are essentially never referred to this way in prose — gated by checking both the text immediately preceding a span and whether the span itself starts with `the`/`our`/`such`/`this`.
2. **Generic nouns and regulator acronyms mistagged as ORG.** Section headings and field labels (`"Offer"`, `"Board"`, `"Company"`, `"DOB"`, `"Aadhaar"`) and public regulator/exchange acronyms (`SEBI`, `BSE`, `NSE`, `UPI`) — gated by an evidence-built stop-list (see the module docstring for the exact list and the frequency data behind each entry).
3. **Cross-paragraph span bleed.** Running NER on the whole flattened document let a single `\n` between paragraphs get treated as a weak-enough boundary that entity spans occasionally merged a heading with the sentence below it (`"Financial Information\nBank account details are linked..."` became one false ORG span, corrupting the sentence on redaction). Fixed by chunking NER per-paragraph via `nlp.pipe()` and offsetting spans back into global coordinates — this is a structural fix, not a band-aid, so it's impossible for a post-fix entity span to contain a newline.

After gating: COMPANY detections dropped to 795 (65% reduction) document-wide, while precision on the independent synthetic-sample fixture improved from 0.632 → 0.828 — evidence the gates generalize rather than overfit to the one document they were built against.

### DOB — context gating

A bare date is not PII (`"Company founded on 12/05/1999"` shouldn't be redacted). DOB is only detected when preceded by a keyword: `"Date of Birth"`, `"DOB"`, `"D.O.B."`, `"born on"`, `"Birth Date"`. This trades some recall (DOBs without an explicit keyword are missed) for precision.

### Address detection — heuristic + a real bug found and fixed

spaCy's GPE/LOC tags catch city/country names but not full postal addresses, so a supplementary regex heuristic catches patterns like `"123 Main Street, Brooklyn, NY 10001"`. Running this against the real document found a genuine bug: the heuristic used `re.IGNORECASE` with no word boundary around its street-type keyword alternation, so the short alternative `ct` (from `court|ct\.?`) matched as a **substring inside unrelated words** — `"...2023, respectively"` was truncated to `"2023, respect"` because `ct` matched inside "respe**ct**ively". Fixed by adding `\b` boundaries around the alternation. A second heuristic bug — legal citations like `"Section 32 of the Companies Act"` matching the same digit+words shape as a real address — is now rejected by an explicit statutory-citation pattern rather than by weakening the positive match (which would have also lost real addresses).

---

## Image / OCR Redaction

The real assignment document embeds 8 images: 3 are company logos, 2 are **real scanned Indian government ID cards** (a PAN card and an Aadhaar card) containing names, dates of birth, government ID numbers, photographs, signatures, and an address — genuinely high-severity PII invisible to a text-only pipeline.

### Pipeline

1. **`image_extractor.py`** reads every `word/media/*` part directly from the docx zip archive (python-docx doesn't expose raw image bytes keyed by internal path).
2. **`ocr_detector.py`** runs Tesseract OCR on each image, then feeds the extracted text through the *same* `RegexDetector` used for body text (no separate ruleset to maintain). Images with under ~15 characters of OCR'd text are treated as logos/decoration and skipped without running detection. Verified against the real document: all 6 logo image variants correctly skipped, both ID cards correctly flagged (PAN card → PAN + DOB detected; Aadhaar card → Aadhaar number detected twice).
3. **`image_redactor.py`** builds a solid placeholder image, same pixel dimensions as the original, for any image classified as PII-bearing.
4. **`docx_image_patcher.py`** rewrites the docx zip archive, swapping only the flagged image parts' bytes — verified byte-for-byte on the real 1.8 MB, 168-part document that non-PII images are untouched and the archive stays a valid, openable docx.

### Image redaction modes

Two modes are available via `--image-redaction`:

**`blackout` (default).** The whole image is replaced with a placeholder that *names the document type* — e.g. `REDACTED / PAN CARD`, `REDACTED / AADHAAR CARD` — derived from the PII types actually detected in it. The card's contents are guaranteed gone, while the reader still knows what kind of document was attached, so the record is not silently lost. Same pixel dimensions as the original, so page layout doesn't shift.

**`selective` (opt-in, best-effort, NOT leak-proof).** Keeps the card visible and covers only detected PII: every OCR'd word that isn't recognised template text (default-deny), plus the photograph (skin-tone segmentation), the QR code (module-transition density), and residual detail such as the signature (local colour variance). Requires `--ocr-languages hin+eng` on Indian cards.

**Why `blackout` is the default.** `selective` was built and tested against the two real cards in this document, and it does not reach a standard I'd trust unattended:

- **Bilingual duplication.** The holder's name, father's name and address are printed in *both* Devanagari and English. English-only OCR redacts one copy and leaves the other fully readable.
- **OCR mis-segmentation leaks text.** Tesseract read the Devanagari given name "मेराज" as the Latin word `'Ron'` inside a 595×399 box spanning most of the card. Redacting a box that size blacks out the document; discarding it leaves the name in the clear. Neither branch is safe.
- **Garbled reads defeat pattern matching.** The real Aadhaar number OCRs as `2943 6593 3464` (last digit wrong), so "find PII by pattern, then cover it" silently misses it. This is why the mode is default-deny rather than match-and-cover — but default-deny still depends on OCR *finding* the text at all.
- **Photo/QR localisation is fragile.** Generic "visually complex region" detection merged the photo, QR and text into one blob covering two-thirds of the Aadhaar card via the card's own border lines. Dedicated skin-tone and transition-density detectors work on both cards, but they are tuned heuristics, not guarantees.

`selective` therefore ships with a safety net — if the detectors between them cover more than 60% of the image, it abandons the selective result and falls back to the blackout placeholder — and its output should be reviewed by a human before the document is shared. For an unattended pipeline handling scanned government IDs, `blackout` is the correct default.

### Why plain English OCR, despite the cards mixing Hindi and English

Every field that matters for detection — name, DOB, PAN/Aadhaar number, address — is also printed in English on both cards. This was verified directly (not assumed) by spot-checking OCR output against the known card contents before relying on the design: Tesseract cleanly extracted `NBWPS1951N`, `06/05/2000`, `VISHAL SINGH`, `2943 6593 3461`, `12/12/1988`, `MERAJ KHAN`, and the Aadhaar address without any Hindi language pack installed.

---

## Replacement Strategy

### Consistency

A two-level cache (`{PIIType → {normalized_original → fake_value}}`) ensures `"Rashi Patil"` and `"RASHI PATIL"` both map to the same fake name, and `"+91 9876543210"` / `"+919876543210"` (both normalize to E.164) map to the same fake phone.

### Determinism

Faker is seeded (default 42); the internal RNG used for format-specific generation is also fully seeded — including PAN and Aadhaar generation (Aadhaar replacements are themselves Verhoeff-valid, matching the same-format-as-original principle used for credit cards).

### Format preservation

| Original format | Replacement format |
|---|---|
| `+91 9876543210` | `+91 XXXXX XXXXX` (Indian) |
| `(555) 123-4567` | `(NXX) NXX-XXXX` |
| `4111 1111 1111 1111` | Spaced 16-digit Luhn-valid test card |
| `123-45-6789` | `DDD-DD-DDDD` |
| `NBWPS1951N` | 5 letters + 4 digits + 1 letter |
| `2943 6593 3461` | 12-digit, Verhoeff-valid, grouped 4-4-4 |
| `12/05/1990` | `DD/MM/YYYY` |

---

## Installation

### Prerequisites

- Python 3.11+ (tested on 3.13)
- Tesseract OCR engine (for image redaction) — on Windows: `winget install --id UB-Mannheim.TesseractOCR -e --silent`

### Steps

```bash
python -m venv .venv
.venv\Scripts\activate   # Windows; source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
python -m spacy download en_core_web_lg
python scripts/create_sample_data.py   # generates data/input/input.docx + ground_truth.json
```

The tool auto-detects the Tesseract binary at its default Windows install path if it isn't on `PATH`; pass `--tesseract-cmd` to point at a custom location, or `--no-ocr` to skip image processing entirely (e.g. if Tesseract isn't installed).

---

## Usage

```bash
# Basic redaction
python -m src.main --input data/input/input.docx --output data/output/redacted_output.docx

# Dry run (detect PII, print summary, write nothing)
python -m src.main --input data/input/input.docx --dry-run

# Redact + evaluate against ground truth
python -m src.main --input data/input/input.docx --evaluate

# Region-restricted evaluation for a large, partially-annotated document
python scripts/evaluate_prospectus.py

# Regex only (no NER — useful if spaCy model is not installed)
python -m src.main --input data/input/input.docx --no-ner

# Full help
python -m src.main --help
```

---

## Project Structure

```
pii-redaction-tool/
├── README.md
├── plan.md                      ← Compliance audit + step-wise completion plan for this assignment
├── requirements.txt
├── .gitignore
│
├── scripts/
│   ├── create_sample_data.py    ← Generate synthetic input.docx + ground_truth.json
│   ├── run_evaluation.py        ← Run pipeline + evaluation on the synthetic sample
│   └── evaluate_prospectus.py   ← Region-restricted evaluation for the large real document
│
├── data/
│   ├── input/                   ← Synthetic sample document (regenerated by script)
│   ├── output/                  ← Redacted output documents (both real and synthetic)
│   └── evaluation/               ← Ground truth, predictions, and JSON reports (both runs)
│
├── src/
│   ├── main.py                  ← CLI entry point
│   ├── config.py                ← Immutable Config dataclass (incl. OCR settings)
│   ├── models.py                ← PIIEntity, PIIType, GroundTruthEntry
│   ├── document_processor.py    ← DOCX read/write, offset map, merged-cell + multi-section fixes
│   ├── detector.py               ← BaseDetector ABC
│   ├── regex_detector.py        ← EMAIL, PHONE, SSN, CC, IP, DOB, PAN, AADHAAR
│   ├── ner_detector.py          ← FULL_NAME, COMPANY, ADDRESS (spaCy, per-paragraph, gated)
│   ├── entity_merger.py         ← Overlap resolution
│   ├── validators.py             ← Luhn, phonenumbers, ipaddress, SSN rules, Verhoeff
│   ├── replacement.py           ← ReplacementEngine (Faker, fully seeded)
│   ├── redactor.py               ← Pipeline orchestrator (text + image stages)
│   ├── image_extractor.py       ← Read image parts from the docx zip package
│   ├── ocr_detector.py          ← OCR + PII classification for embedded images
│   ├── image_redactor.py        ← Build the redacted placeholder image
│   ├── docx_image_patcher.py    ← Zip-level swap of redacted image bytes
│   ├── output_validator.py      ← Post-redaction sanity checks
│   ├── evaluator.py              ← Precision/Recall/F1/Entity Accuracy
│   └── utils.py                  ← Logging, helpers
│
├── tests/                        ← 214 tests across 17 files
│
└── reports/
    └── evaluation_report.md      ← Full evaluation: real document + synthetic sample
```

### How to add a new PII detector

1. Create a detector module subclassing `BaseDetector` (see `src/regex_detector.py` or `src/ner_detector.py` for the pattern), implementing `detect(text) -> list[PIIEntity]`.
2. Add the type to `PIIType` in `models.py`.
3. Register the detector in `redactor.py._build_detectors()`.
4. Add a fake-value generator in `replacement.py._generate()`'s dispatch dict.

No other files need to change — this pattern was exercised directly when adding PAN and Aadhaar support.

---

## Testing

```bash
pytest tests/ -v                              # all 214 tests
pytest tests/ --cov=src --cov-report=term-missing
pytest tests/test_precision_gates.py -v       # regressions for real-document false positives found
pytest tests/test_document_structure.py -v    # regressions for merged-cell / multi-section bugs found
pytest tests/test_image_classification.py tests/test_image_redaction.py -v   # OCR/image pipeline
```

Image tests use synthetically rendered fixtures (PIL-drawn text), never copies of the real scanned ID cards — real PII is never persisted as test data, even for testing purposes.

---

## Evaluation

Full methodology and results: [reports/evaluation_report.md](reports/evaluation_report.md). Summary:

| Run | Precision | Recall | F1 | Entity Accuracy |
|---|---:|---:|---:|---:|
| Synthetic sample (exhaustive ground truth) | 0.828 | 0.800 | 0.814 | 0.686 |
| Real document (region-restricted, see report §1.3) | 0.507 | 0.795 | 0.619 | 0.449 |

Both images with real PII were correctly detected and redacted; all 6 non-PII images were correctly left untouched.

Standard accuracy — (TP+TN)/all — is not reported as a headline number: true negatives (characters correctly left alone) vastly outnumber everything else in real documents, making it trivially >99% regardless of detector quality. Entity Accuracy (Jaccard: TP/(TP+FP+FN)) is reported instead because it penalizes both false positives and false negatives.

Ground truth is always hand-annotated by reading the actual source text — never generated from the tool's own output, which would make evaluation circular — and every offset-based entry is programmatically verified to round-trip against the extracted document text before being trusted.

---

## Tradeoffs & Limitations

### Recall-biased by design

Missing real PII is a privacy failure; over-redaction is corrected by a human glancing at the output. Every design choice that trades precision for recall (or vice versa) is stated explicitly rather than left implicit:

| Choice | Effect on Precision | Effect on Recall |
|---|---|---|
| Luhn / Verhoeff / `phonenumbers` validation | ↑ (eliminates the large majority of false positives) | Neutral to slightly ↓ |
| DOB context-keyword requirement | ↑ | ↓ (misses DOBs without an explicit keyword) |
| Whole-image redaction (not box-level) | Wastes some non-PII pixels | ↑ (never misses the photo/signature) |
| Address heuristic | ↓ (documented fragmentation issue below) | ↑ |

### Address fragmentation — a real, diagnosed limitation

On the real document, multi-part addresses (e.g. a registered-office address spanning `"Village Birdewadi, ... Pune, Maharashtra, India"`) are detected as several separate, individually-correct location fragments rather than one merged span. This is a genuine precision cost under strict per-span evaluation, not a hallucination problem — confirmed by direct inspection of every flagged false positive in the evaluation report, not assumed.

### Statutory-disclosure policy call (stated explicitly, not hidden)

A Red Herring Prospectus is legally required to name real promoters, directors, and their addresses — public-record disclosure, not incidental leakage. This tool redacts them anyway, uniformly with every other PII category. Rationale: building a "public figure" exemption is itself a hard, error-prone classification problem out of scope for this project, and it matches the tool's recall-biased philosophy. A production deployment for this specific document type might reasonably choose differently — that would be a explicit policy configuration, not a silent detection failure.

### Other known false negatives

- Non-English/Indian place and person names are harder for the English spaCy model (e.g. "Ahmednagar" occasionally mistagged as a person name).
- ORG/PERSON boundary confusion on unusual punctuation (`"Lokesh Shah/ Soumavo Sarkar"` tagged as one COMPANY span).
- Recall is not 100% on repeated mentions of the same name — confirmed directly: "Sarthak Malvadkar" was correctly detected and redacted at 4 of 5 occurrences in the real document, missed at 1 (standard NER limitation, not a pipeline bug).
- PII embedded in text boxes, tracked changes, comments, or SmartArt is not processed (only body paragraphs, tables, headers/footers, and raster images in `word/media/`).

### DOCX structure support

| Structure | Supported |
|---|---|
| Body paragraphs, tables (incl. merged cells) | ✓ |
| Headers/footers (incl. multi-section documents) | ✓ |
| Bold/italic/underline formatting | ✓ |
| Embedded raster images (via OCR) | ✓ |
| Text boxes / drawing frames / SmartArt / tracked changes / comments | ✗ |

---

## Security & Privacy

- **Local processing only**: no data is sent to external APIs (OCR runs against a local Tesseract binary).
- **No PII in logs**: logs record position (`[start:end]`) and counts, never raw values.
- **Real source document excluded from version control**: `Red Herring Prospectus.docx` contains real third-party PII (an actual person's scanned government ID cards) and is excluded via `.gitignore` — it is not a required deliverable. Only the *redacted* output is committed.

---

## Future Improvements

- Box-level image redaction (rectangles over OCR'd text spans + a fixed photo/signature region) as an opt-in alternative to whole-image blackout.
- Exhaustive ground truth for the full real document via a semi-automated annotation tool, rather than the current representative-sample approach.
- A transformer-based NER model for better recall on non-English names and place names.
- PDF input support (the assignment's own attachment arrived as `.docx`, but a Red Herring Prospectus is frequently distributed as PDF).
- Batch processing across a directory of documents.

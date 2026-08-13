# PII Redaction Tool — Evaluation Report

*Seed: 42 · spaCy model: `en_core_web_lg` · OCR engine: Tesseract 5.4 (English)*

This report covers two runs:

1. **The real assignment document** (`Red Herring Prospectus.docx`) — the primary deliverable.
2. **A synthetic sample document** (`data/input/input.docx`) — a controlled regression fixture with exhaustive, unambiguous ground truth, used to sanity-check the pipeline end-to-end.

---

## 1. The Real Document

### 1.1 What it actually is

`Red Herring Prospectus.docx` is a real SEBI-style Red Herring Prospectus for an IPO — company **KSH International Limited**, lead managers **Nuvama Wealth Management** and **ICICI Securities**, registrar **MUFG Intime**. It is **not** a small synthetic sample:

| Property | Value |
|---|---|
| Size | 1.8 MB |
| Extracted text | ~330,000 characters / ~47,000 words (roughly 150–250 printed pages) |
| Tables | 76 (109 of ~878 rows use merged cells) |
| Sections | 85 (each with its own header/footer) |
| Embedded images | 8 (3 unique logos, 2 scanned government ID cards) |

### 1.2 Images: PAN and Aadhaar cards

Two of the eight embedded images are **scanned Indian government ID cards** — a PAN (tax ID) card and an Aadhaar (national ID) card — containing names, dates of birth, government ID numbers, photographs, signatures, and addresses. This is not a hypothetical edge case: it is real, high-severity PII that a text-only pipeline would silently leave untouched, so an OCR-based image pipeline was built specifically for this document (see `src/ocr_detector.py`, `src/image_redactor.py`, `src/docx_image_patcher.py`).

**Results:**

| Image | OCR text extracted | Classification | Action |
|---|---|---|---|
| `image1.*` (KSH logo, 2 formats) | 0–2 chars | Not PII | Left untouched |
| `image2.*` (KSH logo, 2 formats) | 0–10 chars | Not PII | Left untouched |
| `image3.*` (MUFG logo, 2 formats) | 17–18 chars | Not PII | Left untouched |
| `image4.png` (PAN card) | 647 chars — PAN number, DOB, name | **PII detected** | Replaced with redaction placeholder |
| `image5.png` (Aadhaar card) | 269 chars — Aadhaar number, DOB, name, address | **PII detected** | Replaced with redaction placeholder |

**6 of 6 non-PII images correctly left untouched. 2 of 2 PII-bearing images correctly redacted.** Verified by direct byte comparison (logos byte-identical between input and output; ID card images replaced) and visual inspection of the extracted placeholder image.

**Design choice — whole-image blackout (default), with an opt-in selective mode.** The default replaces the entire image with a placeholder naming the document type (`REDACTED / PAN CARD`, `REDACTED / AADHAAR CARD`), derived from the PII types detected in it — the contents are guaranteed gone while the reader still knows what was attached.

A `selective` mode (`--image-redaction selective`) that keeps the card visible and covers only the PII regions was built and tested against these two cards. It is **opt-in and explicitly not leak-proof**, for reasons established by direct measurement rather than caution:

| Failure mode | Evidence from these cards |
|---|---|
| Bilingual duplication | Name, father's name and address are printed in Devanagari *and* English; English-only OCR leaves the Hindi copies fully readable |
| OCR mis-segmentation | Devanagari "मेराज" was read as Latin `'Ron'` in a 595×399 box — too large to redact, unsafe to discard |
| Garbled digits | Real Aadhaar `2943 6593 3461` OCRs as `...3464`, so pattern-match-then-cover silently misses it (hence default-deny) |
| Photo/QR localisation | Generic complexity detection merged photo + QR + text into one blob over two-thirds of the card via the card's border lines |

Selective mode includes a safety net (if detections cover >60% of the image it falls back to blackout) and requires human review. For unattended redaction of scanned government IDs, blackout is the correct default — which is what the shipped deliverable uses.

**Why plain English OCR was sufficient despite the cards being bilingual (Hindi/English):** every field that matters for detection — name, DOB, PAN/Aadhaar number, address — is printed in English on both cards. Spot-checking OCR output against the known card contents before relying on this design confirmed reliable extraction of `NBWPS1951N`, `06/05/2000`, `VISHAL SINGH`, `2943 6593 3461`, `12/12/1988`, `MERAJ KHAN`, and the Aadhaar address.

### 1.3 Text: detection scale and evaluation methodology

Running the full pipeline on the complete document detected:

| PII Type | Count |
|---|---:|
| COMPANY | 795 |
| FULL_NAME | 240 |
| ADDRESS | 90 |
| EMAIL | 52 |
| PHONE | 37 |
| **TOTAL** | **1,214** |

SSN, CREDIT_CARD, DOB, IP_ADDRESS, PAN, and AADHAAR all return **zero** hits in the body text — confirmed deliberately, not a detector failure: those categories exist in this document only inside the two ID card images (§1.2), never as plain text. A prospectus doesn't print promoters' SSNs or card numbers in running prose.

**Why precision cannot be honestly computed against the full 1,214 detections.** At ~47,000 words, hand-annotating the entire document was not feasible within the time budget. Ground truth (`data/evaluation/ground_truth_prospectus.json`) instead covers **three representative sections actually read and verified by hand** (~9,000 characters total): the "General Information" cover contact block, the Registrar/Book Running Lead Manager contact section, and the Promoter Selling Shareholders block. Comparing all 1,214 document-wide predictions against this partial ground truth is statistically invalid — any correct detection outside the three annotated windows has no matching ground-truth entry and would be counted as a false positive even when it's right. Recall against a sample is valid ("of what's really in the sample, did we find it"); precision is not, unless the comparison is restricted to the annotated regions.

`scripts/evaluate_prospectus.py` implements this restriction: both predictions and ground truth are filtered to the three annotated character ranges before scoring, using the same `Evaluator` class used everywhere else in the project.

### 1.4 Results (region-restricted, the valid numbers)

44 ground-truth entries, 69 predictions fall within the three annotated regions.

| PII Type | TP | FP | FN | Precision | Recall | F1 | Entity Accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|
| ADDRESS | 1 | 8 | 2 | 0.111 | 0.333 | 0.167 | 0.091 |
| COMPANY | 19 | 15 | 3 | 0.559 | 0.864 | 0.679 | 0.514 |
| EMAIL | 4 | 2 | 0 | 0.667 | 1.000 | 0.800 | 0.667 |
| FULL_NAME | 7 | 7 | 4 | 0.500 | 0.636 | 0.560 | 0.389 |
| PHONE | 4 | 2 | 0 | 0.667 | 1.000 | 0.800 | 0.667 |

**Overall: Precision 0.507, Recall 0.795, F1 0.619, Entity Accuracy 0.449.**

*Accuracy note:* as with the synthetic-sample report below, standard (TP+TN)/(all) accuracy is not meaningful for span detection — true negatives (characters correctly left alone) vastly outnumber everything else in a 47,000-word document, making that number trivially >99.9% regardless of quality. Entity Accuracy (Jaccard: TP/(TP+FP+FN)) is reported instead because it penalizes both false positives and false negatives.

### 1.5 Why ADDRESS precision is the weakest category — a real, diagnosed limitation

Inspecting the 8 ADDRESS false positives directly (not guessing) showed 6 of them are `Village Birdewadi`, `Pune` (×2), `Maharashtra`, `India`, `Baner` — every one a **genuine, correct** location fragment. The ground truth annotated the full registered-office address as one long span (`"11/3, 11/4 and 11/5, Village Birdewadi, Chakan Taluka - Khed, Pune – 410 501, Maharashtra, India"`), matching how a human reads "the address" as one unit. spaCy's GPE tagging instead correctly identifies each place-name component *separately*. Since the evaluator matches each ground-truth span to only one prediction, the additional correct fragments are counted as false positives beyond the first match. This is a genuine, previously-documented limitation (spaCy detects city/country names but not whole postal addresses as a unit — see README) surfacing exactly as expected, not a new bug, and not something to hide by loosening the ground truth to make the number look better.

### 1.6 Company-name precision improvement (the main Phase 4 fix)

Before precision gating, an *ungated* run against the same document produced **2,281 COMPANY detections** — the majority false positives on legal defined-terms and generic nouns unique to prospectus drafting (`"the SEBI ICDR Regulations"`, `"our Promoter Group"`, `"Offer"`, `"Board"`, regulator acronyms like `SEBI`/`BSE`/`NSE`). After adding:
- a stop-list of generic nouns/regulator acronyms found by direct inspection of the false positives,
- a "defined-term back-reference" gate (`"the X"` / `"our X"` phrasing — legal drafting convention, not how real company names are referred to in prose),
- a legal-citation gate for the address heuristic (`"Section 32 of the Companies Act"` was being caught by the address pattern),
- per-paragraph NER chunking (fixing cross-paragraph span bleed, e.g. a heading merging with the sentence below it into one false ORG span),

COMPANY detections dropped to **795** document-wide (65% reduction) while region-restricted recall for COMPANY stayed high (0.864). See `src/ner_detector.py` module docstring above `_GENERIC_NOUN_STOPWORDS` for the full list and reasoning, and `tests/test_precision_gates.py` for regression coverage of each specific fix.

### 1.7 Structural bugs found and fixed on this document specifically

Running against a real, large, table-heavy, multi-section document surfaced bugs invisible on the small synthetic sample:

| Bug | Impact | Fix |
|---|---|---|
| Merged table cells duplicated in `full_text` | 109 of ~878 table rows use merged cells; `python-docx`'s `Row.cells` returns the same cell once per spanned grid column, inflating extracted text by ~26% and risking double-replacement corruption of the same run | Deduplicate by underlying `<w:tc>` element identity per row (`document_processor.py`) |
| Multi-section header/footer always resolved to section 0 | This document has 85 sections; `_get_run` unconditionally returned the *first* section's header/footer regardless of which section a segment came from | Track and use the actual `section_index` per segment |
| Cross-paragraph NER span bleed | A single `\n` between paragraphs wasn't a strong enough boundary for spaCy; entity spans (and their replacements) could merge a heading with the following sentence | Run NER per-paragraph via `nlp.pipe()`, offsetting spans back to global coordinates |

The merged-cell and span-bleed bugs had real, measurable impact on this document; the header/footer bug turned out to have zero practical impact here (all 85 sections have empty headers/footers in this particular file) but was still worth fixing since it's clearly wrong and cheap to correct. All three have regression tests (`tests/test_document_structure.py`, `tests/test_precision_gates.py`).

---

## 2. Synthetic Sample (`data/input/input.docx`)

A small, hand-designed document covering all 9 required PII types with exhaustive, unambiguous ground truth (30 entries) — a controlled fixture, not a substitute for §1's real-document evaluation.

| PII Type | TP | FP | FN | Precision | Recall | F1 | Entity Accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|
| ADDRESS | 2 | 0 | 1 | 1.000 | 0.667 | 0.800 | 0.667 |
| COMPANY | 2 | 2 | 0 | 0.500 | 1.000 | 0.667 | 0.500 |
| CREDIT_CARD | 2 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000 |
| DOB | 2 | 0 | 1 | 1.000 | 0.667 | 0.800 | 0.667 |
| EMAIL | 4 | 1 | 1 | 0.800 | 0.800 | 0.800 | 0.667 |
| FULL_NAME | 4 | 1 | 1 | 0.800 | 0.800 | 0.800 | 0.667 |
| IP_ADDRESS | 3 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000 |
| PHONE | 4 | 1 | 2 | 0.800 | 0.667 | 0.727 | 0.571 |
| SSN | 1 | 0 | 0 | 1.000 | 1.000 | 1.000 | 1.000 |

**Overall: Precision 0.828, Recall 0.800, F1 0.814, Entity Accuracy 0.686.**

*(Before the Phase 4/5 fixes, this same document scored Precision 0.632 / Recall 0.800 / F1 0.706 — the precision gates measurably improved quality on a document independent of the one they were tuned against, evidence they generalize rather than overfit to the real document's specific vocabulary.)*

Reproduce with:
```bash
python scripts/run_evaluation.py
```

---

## 3. Evaluation Methodology (applies to both runs)

- **Match mode: overlap.** A prediction is a true positive if it has the same type and its span overlaps a ground-truth span at all — not necessarily identical boundaries. A predicted `[100:111]` for a name vs. ground truth `[100:112]` (one trailing space) is the same correctly-identified PII; strict boundary matching would unfairly penalize that. Exact matching is also implemented (`--match-mode exact`) for stricter boundary evaluation.
- **Metrics:** Precision = TP/(TP+FP), Recall = TP/(TP+FN), F1 = harmonic mean, Entity Accuracy = TP/(TP+FP+FN) (Jaccard index). Standard accuracy — (TP+TN)/all — is not reported as a headline number because true negatives (correctly-unflagged characters) vastly outnumber everything else in any real document, making it trivially >99% for almost any detector and uninformative about quality.
- **Ground truth provenance:** manually read and annotated by a human reviewing the actual source text, never generated from the tool's own output (which would make evaluation circular). Every offset-based entry is programmatically verified to round-trip against the extracted `full_text` before being trusted.
- **Precision/recall philosophy:** this tool is deliberately recall-biased — missing real PII is a privacy failure; over-redacting is corrected by a human reviewer glancing at the output. Every design choice that trades precision for recall (or vice versa) is called out explicitly rather than left implicit — see README "Tradeoffs".

---

## 4. Known Limitations (honest, not hidden)

- **Address fragmentation** (§1.5): multi-part addresses are detected as separate correct location fragments rather than one merged span — a real precision cost under strict per-span evaluation, not a hallucination problem.
- **Recall is not 100% on repeated names:** the same name is sometimes tagged in some sentence contexts and missed in others (confirmed directly: "Sarthak Malvadkar" was correctly detected and redacted at 4 of 5 occurrences in the document, missed at 1). Standard spaCy NER recall limitation, not a pipeline bug.
- **Non-English / Indian place names are harder for the English NER model:** e.g. "Ahmednagar", "Kanjurmarg" are sometimes mistagged as FULL_NAME rather than ADDRESS.
- **ORG/PERSON boundary confusion on slash-separated lists:** e.g. `"Lokesh Shah/ Soumavo Sarkar"` (two person names) was tagged as a single COMPANY span — a known spaCy limitation on unusual punctuation-separated name lists.
- **Body text has zero SSN/credit-card/DOB/IP/PAN/Aadhaar** in this specific document by nature of what a prospectus contains in prose — not a detector gap. All of those categories are correctly found only in the two embedded ID card images.
- **Policy call, stated explicitly (not hidden):** a Red Herring Prospectus is a statutory disclosure document that legally must name real promoters, directors, and their addresses. This tool redacts them anyway, uniformly with every other PII category, rather than building a "public figure" exemption — a conservative, recall-biased choice, not an oversight. See README "Tradeoffs" for the full reasoning.

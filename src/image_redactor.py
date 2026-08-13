"""
image_redactor.py
------------------
Build a redacted replacement for an image classified as containing PII.

Design choice: whole-image blackout, not surgical box redaction
------------------------------------------------------------------
The ID-card images found in the real source document carry PII in at least
three forms: printed text (OCR-detectable), a face photograph, and a
handwritten signature. OCR can only ever find the first. Redacting just the
OCR-detected text regions would leave the photo and signature exposed —
worse than doing nothing, because it creates false confidence that the
image was "handled" when it wasn't.

The default here is to replace the ENTIRE image with a solid placeholder,
matching the original's pixel dimensions so the document layout does not
shift. This is documented as a deliberate, conservative tradeoff (same
recall-biased philosophy already used for the text pipeline), not an
oversight. A box-level redaction mode (drawing rectangles only over
detected OCR word spans) is a documented stretch goal — see README — but
is not the default because it cannot address the photo/signature risk.
"""

from __future__ import annotations

import io
import re
from typing import List, Sequence, Tuple

# --------------------------------------------------------------------------- #
# Selective ("box") redaction                                                   #
# --------------------------------------------------------------------------- #
#
# Whole-image blackout (below) is the safe default, but it destroys the
# document: a reviewer can no longer see that the attachment *was* a PAN or
# Aadhaar card. Selective redaction keeps the card's identity — government
# headers, field labels, layout — while covering every value that identifies
# the holder.
#
# The strategy is DEFAULT-DENY, not match-and-cover. Matching detected PII
# patterns and covering just those spans is unsafe here: OCR on a
# phone-photographed card garbles characters (the real Aadhaar number
# "2943 6593 3461" OCRs as "2943 6593 3464"), so a pattern match can silently
# fail and leak the value. Instead every OCR'd word is redacted UNLESS it is
# recognised template text (a government header, a printed field label, or an
# institutional address that belongs to the issuing authority rather than the
# cardholder). An OCR error therefore fails safe: an unrecognised garbled word
# is redacted, not kept.
#
# These cards are bilingual — the holder's name, father's name and address are
# printed in Devanagari as well as English — so OCR must run with `hin+eng` and
# the template vocabulary covers both scripts. Redacting only the English text
# would leave the Hindi duplicates of the same PII fully readable.

_TEMPLATE_VOCAB = frozenset({
    # --- PAN card template (English) ---
    "income", "tax", "department", "govt", "govt.", "of", "india",
    "permanent", "account", "number", "card", "name", "father", "father's",
    "date", "birth", "signature", "the",
    # PAN back: instructions + NSDL's own (institutional) address
    "if", "this", "is", "lost", "someone", "someone's", "found", "found,",
    "please", "inform", "return", "to", "to:", "unit", "unit,", "services",
    "pan", "nsdl", "nsdl.", "floor", "floor,", "mantri", "sterling",
    "sterling,", "plot", "no", "no,", "no.", "survey", "model", "colony",
    "coleay", "colony,", "near", "deep", "bungalow", "chowk", "chowk,",
    "pune", "pune-", "tel", "tel:", "fax", "fax:", "e-mail", "email",
    "tininfo@nsdl.co.in", "4th",
    # --- Aadhaar template (English) ---
    "government", "unique", "identification", "authority", "dob", "dob:",
    "male", "female", "gender", "address", "address:", "year", "aadhaar",
    "help@uidai.gov.in", "www.uidai.gov.in", "uidai.gov.in", "1947",
    "1800", "300", "www", "help",
    # --- Devanagari template: headers, labels, slogans ---
    "आयकर", "विभाग", "भारत", "सरकार", "स्थायी", "लेखा", "संख्या", "कार्ड",
    "नाम", "पिता", "का", "जन्म", "की", "तारीख", "तिथि", "हस्ताक्षर",
    "भारतीय", "विशिष्ट", "पहचान", "प्राधिकरण", "आधार", "आम", "आदमी",
    "अधिकार", "पुरुष", "महिला", "पता", "इस", "के", "पर", "कृपया", "सूचित",
    "करें", "लौटाएं", "लॉटाएं", "पैन", "सेवा", "इकाई", "एन", "एस", "डी",
    "एल", "चौथी", "मंजिल", "मंत्री", "स्टर्लिंग", "मॉडल", "कालोनी", "दीप",
    "बंगला", "चौक", "पास", "प्लॉट", "सर्वे", "नं.", "खोने", "पाने",
})

# Pure punctuation / separators carry no PII and are left alone so the card
# doesn't get peppered with tiny boxes.
_PUNCT_ONLY_RE = re.compile(r"^[\W_|/:.,\-–—()\[\]]+$", re.UNICODE)


def _is_template_word(word: str) -> bool:
    """True if *word* is recognised template text that may safely be kept."""
    w = word.strip().lower()
    if not w:
        return True
    if _PUNCT_ONLY_RE.match(w):
        return True
    if w in _TEMPLATE_VOCAB:
        return True
    # Strip trailing/leading punctuation and retry (OCR attaches commas/colons).
    stripped = w.strip(".,:;|/()[]-–—")
    return bool(stripped) and stripped in _TEMPLATE_VOCAB


def _detect_photo_regions(img) -> List[Tuple[int, int, int, int]]:
    """
    Locate the holder's photograph via skin-tone segmentation in YCrCb.

    A generic "visually complex region" heuristic was tried first and proved
    unreliable: the card border and printed separator lines are themselves
    high-variance and bridged the photo, QR and text into a single blob
    covering two-thirds of the Aadhaar card, which then failed the size
    filter and left the face fully visible. Skin-tone segmentation keys on a
    property only a portrait has, so it does not merge with card furniture.
    """
    import cv2
    import numpy as np

    H, W = img.shape[:2]
    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycrcb, (0, 133, 77), (255, 180, 127))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8), iterations=2)

    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 0.004 * W * H:
            continue
        if w * h > 0.35 * W * H:
            continue
        out.append((int(x), int(y), int(w), int(h)))
    return out


def _detect_code_regions(img) -> List[Tuple[int, int, int, int]]:
    """
    Locate QR / barcode blocks by module-transition density.

    The QR on both card types encodes the holder's full identity record, so
    redacting the printed number while leaving a scannable code would defeat
    the whole exercise. OpenCV's QRCodeDetector fails on these phone-shot,
    glare-affected cards, but QR modules have a transition density far above
    text or photographs, which is a robust signal even when the code itself
    is not decodable.
    """
    import cv2
    import numpy as np

    H, W = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    binar = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 25, 10
    )
    th = (np.abs(np.diff(binar.astype(np.int16), axis=1)) > 0).astype(np.uint8)
    tv = (np.abs(np.diff(binar.astype(np.int16), axis=0)) > 0).astype(np.uint8)
    trans = np.zeros_like(binar, np.float32)
    trans[:, :-1] += th
    trans[:-1, :] += tv

    dens = cv2.blur(trans, (25, 25))
    mask = (dens > 0.30).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8), iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8), iterations=1)

    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 0.003 * W * H:
            continue
        aspect = w / float(h) if h else 0
        if not (0.5 < aspect < 2.0):  # QR/2D codes are roughly square
            continue
        out.append((int(x), int(y), int(w), int(h)))
    return out


def _detect_residual_detail(
    img, text_boxes: Sequence[Tuple[int, int, int, int]]
) -> List[Tuple[int, int, int, int]]:
    """
    Catch remaining non-text detail — most importantly the handwritten
    signature, which is biometric but has neither skin tone nor code
    structure.

    Local colour variance separates printed card stock (~1) from real content
    (>=10 on the measured cards). Morphological opening first breaks the
    one-cell-wide bridges formed by card borders and separator lines, which
    otherwise merge every region into a single unusable blob.
    """
    import cv2
    import numpy as np

    h, w = img.shape[:2]
    f = img.astype(np.float32)
    k = max(9, (min(w, h) // 60) | 1)
    mean = cv2.blur(f, (k, k))
    sq = cv2.blur(f * f, (k, k))
    std = np.sqrt(np.clip(sq - mean * mean, 0, None)).mean(axis=2)

    cell = max(8, min(w, h) // 60)
    gh, gw = max(1, h // cell), max(1, w // cell)
    dens = cv2.resize(std, (gw, gh), interpolation=cv2.INTER_AREA)

    textmask = np.zeros((gh, gw), bool)
    for (x, y, bw, bh) in text_boxes:
        pad = cell
        r0, r1 = max(0, (y - pad) // cell), min(gh, (y + bh + pad) // cell + 1)
        c0, c1 = max(0, (x - pad) // cell), min(gw, (x + bw + pad) // cell + 1)
        textmask[r0:r1, c0:c1] = True

    cand = (((dens > 10.0) & (~textmask)).astype(np.uint8)) * 255
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=1)

    n, _, stats, _ = cv2.connectedComponentsWithStats(cand, 8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < 8:
            continue
        X, Y, W, H = x * cell, y * cell, bw * cell, bh * cell
        frac = (W * H) / float(w * h)
        # Large merged blobs are card-furniture artefacts, not discrete
        # content; photo and QR are handled by the dedicated detectors above.
        if frac < 0.003 or frac > 0.25:
            continue
        out.append((int(X), int(Y), int(W), int(H)))
    return out


def detect_ink_in_regions(
    image_bytes: bytes,
    regions: Sequence[Tuple[int, int, int, int]],
    keep_boxes: Sequence[Tuple[int, int, int, int]],
) -> List[Tuple[int, int, int, int]]:
    """
    Within *regions* that OCR could not read reliably, cover anything that
    has ink on it, except areas occupied by recognised template text.

    This closes a real leak. Tesseract read the Devanagari given name
    "मेराज" on the Aadhaar card as the Latin word 'Ron' inside a 595x399
    box spanning most of the card. That box is far too large to redact
    wholesale, but silently discarding it left the holder's first name
    printed in the clear. Where the OCR reading cannot be trusted, the safe
    fallback is not "assume it is nothing" but "assume any mark there is
    sensitive" — flat card stock is left alone, ink is covered.
    """
    import cv2
    import numpy as np

    if not regions:
        return []
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return []
    h, w = img.shape[:2]

    f = img.astype(np.float32)
    k = max(5, (min(w, h) // 150) | 1)
    mean = cv2.blur(f, (k, k))
    sq = cv2.blur(f * f, (k, k))
    std = np.sqrt(np.clip(sq - mean * mean, 0, None)).mean(axis=2)

    ink = (std > 10.0).astype(np.uint8) * 255
    # Blank out template text so recognised labels/headers survive.
    for (x, y, bw, bh) in keep_boxes:
        pad = max(2, bh // 6)
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(w, x + bw + pad), min(h, y + bh + pad)
        ink[y0:y1, x0:x1] = 0

    # Restrict to the unresolved regions only.
    region_mask = np.zeros((h, w), np.uint8)
    for (x, y, bw, bh) in regions:
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(w, x + bw), min(h, y + bh)
        region_mask[y0:y1, x0:x1] = 255
    ink = cv2.bitwise_and(ink, region_mask)

    # Gentle morphology only: a large closing kernel bridges adjacent text
    # lines into one blob covering the whole card, which is how an earlier
    # version blacked out the entire Aadhaar front.
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8), iterations=1)
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8), iterations=1)

    n, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    out = []
    min_area = max(40, (w * h) // 20000)
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < min_area:
            continue
        # Anything this large is a photograph or a graphic panel, which the
        # dedicated photo/code detectors already handle; covering it here as
        # a single blob would swallow the whole card.
        if (bw * bh) > 0.08 * w * h:
            continue
        out.append((int(x), int(y), int(bw), int(bh)))
    return out


def _pad_and_merge(
    regions: Sequence[Tuple[int, int, int, int]],
    img_w: int,
    img_h: int,
    pad_frac: float = 0.18,
) -> List[Tuple[int, int, int, int]]:
    """Grow each region (detectors tend to under-cover) and merge overlaps."""
    boxes = []
    for (x, y, w, h) in regions:
        px, py = int(w * pad_frac), int(h * pad_frac)
        x0, y0 = max(0, x - px), max(0, y - py)
        x1, y1 = min(img_w, x + w + px), min(img_h, y + h + py)
        if x1 > x0 and y1 > y0:
            boxes.append([x0, y0, x1, y1])

    merged = True
    while merged:
        merged = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]),
                                max(a[2], b[2]), max(a[3], b[3])]
                    boxes.pop(j)
                    merged = True
                    break
            if merged:
                break
    return [(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in boxes]


def detect_nontext_regions(
    image_bytes: bytes,
    text_boxes: Sequence[Tuple[int, int, int, int]],
) -> List[Tuple[int, int, int, int]]:
    """
    Locate PII that OCR can never reach: the holder's photograph, the
    handwritten signature, and the QR/barcode.

    All three are PII — the photo and signature are biometric, and the QR
    encodes the identity record digitally. Each is found by a detector keyed
    to its own distinctive property rather than one generic heuristic, then
    padded and merged.
    """
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return []
    h, w = img.shape[:2]

    regions: List[Tuple[int, int, int, int]] = []
    regions += _detect_photo_regions(img)
    regions += _detect_code_regions(img)
    regions += _detect_residual_detail(img, text_boxes)
    return _pad_and_merge(regions, w, h)


def build_selectively_redacted(
    original_bytes: bytes,
    ocr_words: Sequence[dict],
    include_nontext: bool = True,
) -> bytes:
    """
    Return PNG bytes of *original_bytes* with holder-identifying content
    covered, but the card itself left intact and recognisable.

    Parameters
    ----------
    ocr_words:
        Word records from ``pytesseract.image_to_data``, each with keys
        ``text``, ``left``, ``top``, ``width``, ``height``, ``conf``.
    include_nontext:
        Also cover photo / signature / QR regions (see
        ``detect_nontext_regions``). Strongly recommended; exposed only so the
        behaviour is testable in isolation.
    """
    from PIL import Image, ImageDraw

    image = Image.open(io.BytesIO(original_bytes)).convert("RGB")
    draw = ImageDraw.Draw(image)
    img_w, img_h = image.size

    def _is_plausible_word(box: Tuple[int, int, int, int]) -> bool:
        """
        Reject OCR "words" far too large to be text.

        Tesseract sometimes reports a single word spanning a photograph or
        half the card (on the real Aadhaar card it emitted 'Ron' as a
        595x399 box over the portrait). Redacting those blacks out the whole
        document, and — more subtly — they also poison the text mask used by
        detect_nontext_regions, hiding the very photo that needs covering.
        Such boxes are dropped from both roles; the genuinely complex content
        inside them (photo, QR) is then picked up by variance detection.
        """
        _, _, bw, bh = box
        return (
            bh <= 0.10 * img_h
            and bw <= 0.60 * img_w
            and (bw * bh) <= 0.06 * img_w * img_h
        )

    text_boxes: List[Tuple[int, int, int, int]] = []
    template_boxes: List[Tuple[int, int, int, int]] = []
    unresolved_boxes: List[Tuple[int, int, int, int]] = []
    redacted_any = False

    for word in ocr_words:
        text = (word.get("text") or "").strip()
        if not text:
            continue
        box = (
            int(word["left"]), int(word["top"]),
            int(word["width"]), int(word["height"]),
        )
        if not _is_plausible_word(box):
            # Not discarded: recorded so detect_ink_in_regions can cover any
            # marks inside it that OCR mis-segmented (see that function).
            unresolved_boxes.append(box)
            continue
        text_boxes.append(box)

        # NOTE: confidence is deliberately NOT used to skip words. An earlier
        # version skipped conf < 25 as "unreadable smudges" and that leaked the
        # real PAN number: Tesseract read "NBWPS1951N" as "NBWPS95iN" with
        # conf=0, so the skip rule left the holder's tax ID fully legible on
        # the card. Under default-deny a low-confidence read is *more* reason
        # to cover a word, not less — it means we do not know what it says.
        # The cost is a few extra boxes over illegible marks; the alternative
        # cost is a leaked government ID number.
        if _is_template_word(text):
            template_boxes.append(box)
            continue

        x, y, bw, bh = box
        pad = max(2, bh // 8)
        draw.rectangle(
            [(x - pad, y - pad), (x + bw + pad, y + bh + pad)],
            fill=(0, 0, 0),
        )
        redacted_any = True

    covered_area = 0
    if include_nontext:
        for (x, y, bw, bh) in detect_nontext_regions(original_bytes, text_boxes):
            draw.rectangle([(x, y), (x + bw, y + bh)], fill=(0, 0, 0))
            covered_area += bw * bh
            redacted_any = True

        # Cover ink inside regions OCR could not read reliably.
        for (x, y, bw, bh) in detect_ink_in_regions(
            original_bytes, unresolved_boxes, template_boxes
        ):
            draw.rectangle([(x, y), (x + bw, y + bh)], fill=(0, 0, 0))
            covered_area += bw * bh
            redacted_any = True

    # Safety net. If the detectors between them blanket most of the image,
    # something has gone wrong (merged blobs, a scan we can't segment) and the
    # "selective" result is neither useful nor trustworthy. Fall back to the
    # deterministic whole-image placeholder rather than shipping a mess that
    # might still have a gap in it.
    if covered_area > 0.60 * img_w * img_h:
        return build_redacted_placeholder(original_bytes)

    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()



def build_redacted_placeholder(
    original_bytes: bytes,
    label: str = "REDACTED\nCONTAINS PII",
) -> bytes:
    """
    Return PNG bytes for a solid placeholder image, sized to match the
    original image so document layout is preserved.
    """
    from PIL import Image, ImageDraw, ImageFont

    try:
        with Image.open(io.BytesIO(original_bytes)) as original:
            size = original.size
    except Exception:
        size = (400, 300)

    placeholder = Image.new("RGB", size, color=(24, 24, 24))
    draw = ImageDraw.Draw(placeholder)

    try:
        font_size = max(min(size) // 12, 10)
        font = ImageFont.load_default(size=font_size)
    except TypeError:
        # Older Pillow: load_default() has no size parameter.
        font = ImageFont.load_default()
    except Exception:
        font = None

    lines = label.split("\n")
    line_heights = []
    line_widths = []
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font) if font else (0, 0, len(line) * 6, 11)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])

    total_h = sum(line_heights) + 4 * (len(lines) - 1)
    y = max((size[1] - total_h) // 2, 0)
    for line, w, h in zip(lines, line_widths, line_heights):
        x = max((size[0] - w) // 2, 0)
        draw.text((x, y), line, fill=(225, 225, 225), font=font)
        y += h + 4

    # Thin border so the placeholder reads clearly as an intentional redaction.
    draw.rectangle(
        [(2, 2), (size[0] - 3, size[1] - 3)],
        outline=(90, 90, 90),
        width=2,
    )

    out = io.BytesIO()
    placeholder.save(out, format="PNG")
    return out.getvalue()

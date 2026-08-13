"""
ner_detector.py
---------------
NER-based PII detector for unstructured PII types.

Handles: FULL_NAME (spaCy PERSON), COMPANY (spaCy ORG), ADDRESS (spaCy
GPE + LOC + custom rule heuristics).

Why NER for these types?
------------------------
Person names and company names have no reliable syntactic pattern that a
regex can exploit.  "Rashi Patil" and "Annual Report" are both two
capitalised words, but only the former is a name.  spaCy's NER model uses
learned contextual features (part-of-speech tags, dependency relations,
surrounding words) to distinguish them.

Why isn't NER alone sufficient?
--------------------------------
NER models are trained on general-domain text and can:
* Miss names that appear in unusual positions.
* Misclassify organisation names as person names (and vice versa).
* Fail on non-English names or rare entities.

We therefore combine NER with regex (see ``RegexDetector``) and allow the
``EntityMerger`` to resolve conflicts using confidence scores.

Address detection limitation
-----------------------------
spaCy's ``en_core_web_lg`` model detects ``GPE`` (geo-political entities,
e.g. "New York", "India") and ``LOC`` (locations) but NOT full postal
addresses.  We complement GPE/LOC with a rule-based heuristic that looks
for patterns like "123 Main Street, City, State ZIP".  This heuristic has
lower precision than the NER tags — it may flag some non-PII location
references — but this is documented and configurable.

spaCy model requirement
------------------------
This module requires ``en_core_web_lg`` (or ``en_core_web_sm`` as fallback).
Install with:

    python -m spacy download en_core_web_lg

If the model is not installed the detector raises ``RuntimeError`` with a
clear installation message.
"""

from __future__ import annotations

import re
from typing import List, Optional

from src.detector import BaseDetector
from src.models import PIIEntity, PIIType
from src.utils import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------- #
# Address heuristic patterns                                                    #
# --------------------------------------------------------------------------- #

# Street-type keywords (abbreviated and full)
_STREET_TYPES = (
    r"street|st\.?|road|rd\.?|avenue|ave\.?|boulevard|blvd\.?|lane|ln\.?|"
    r"drive|dr\.?|court|ct\.?|place|pl\.?|square|sq\.?|terrace|terr\.?|"
    r"way|circle|cir\.?|highway|hwy\.?|expressway|parkway|pkwy\.?|"
    r"nagar|marg|chowk|colony|sector|block|phase|main|cross"
)

# A full-address pattern: number + street name + street type + optional city/state/ZIP
#
# Word boundaries (\b) around the street-type alternation are required: without
# them, IGNORECASE + substring matching lets short alternatives like "ct" match
# inside unrelated words (e.g. "...2023, respectively" gets truncated to
# "2023, respect" because "ct" matches inside "respeCTively"). This was found
# empirically running against a real 47k-word document — see plan.md Part 4.
_ADDRESS_HEURISTIC_RE = re.compile(
    rf"""
    \b
    \d{{1,5}}[\s,]+                                   # house/plot number
    [A-Z][a-zA-Z\s]{{2,40}}                           # street name
    \b(?:{_STREET_TYPES})\b\.?                         # street type (word-bounded)
    (?:
        [,\s]+[A-Z][a-zA-Z\s]{{2,30}}                 # city
        (?:[,\s]+[A-Z]{{2,3}})?                        # state abbreviation
        (?:[,\s]+\d{{5,6}})?                           # ZIP / PIN
    )?
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Legal/statutory citation pattern: "Section 32 of the Companies Act", "31 of
# the SEBI ICDR Regulations" etc. These are number + "of the ... Act/Rules/
# Regulations" and get caught by the address heuristic's digit+words shape.
# Reject them explicitly rather than trying to make the positive pattern
# stricter (which would also cut real addresses like "12 of the Estate Road").
_LEGAL_CITATION_RE = re.compile(
    r"\bof\s+the\b.{0,60}\b(Act|Rules|Regulations|Regulation)\b",
    re.IGNORECASE,
)

# Context keywords that increase confidence an address span is a mailing address
_ADDRESS_CONTEXT_KEYWORDS = re.compile(
    r"address|residence|resident|located\s+at|mailing|postal|office\s+at|"
    r"flat\s+no\.?|apartment|apt\.?|suite|building|floor|wing",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# Precision gates for COMPANY / FULL_NAME                                      #
# --------------------------------------------------------------------------- #
#
# These gates were built empirically, not speculatively: running the
# ungated detector against the real assignment document (a 47k-word Red
# Herring Prospectus) produced 2,281 COMPANY hits, the overwhelming
# majority false positives. The three failure modes below account for
# nearly all of them (see plan.md Part 4 for the frequency breakdown):
#
#  1. Legal defined-terms: prospectus drafting capitalises defined terms
#     and refers back to them as "the X" / "our X" ("the SEBI ICDR
#     Regulations", "our Promoter Group", "the Book Running Lead
#     Managers"). Real company names are essentially never referred to
#     this way in running prose.
#  2. Generic nouns spaCy mistags as ORG/PERSON because they're
#     capitalised as defined terms or section headings ("Offer", "Board",
#     "Company", "Registrar", field labels like "DOB", "Aadhaar").
#  3. Public regulators/exchanges/mechanisms named by acronym (SEBI, BSE,
#     NSE, UPI, ASBA...) — these are institutional/public facts, not the
#     kind of company PII the assignment is about; redacting "SEBI" as if
#     it were a private company name is simply wrong, not a conservative
#     precision/recall tradeoff.
#
# Real entity names (promoter/director names, actual registered company
# names) are NOT filtered here — the policy question of whether statutory-
# disclosure names should be redacted at all is handled separately (see
# README "Tradeoffs" section), not by this gate.

_GENERIC_NOUN_STOPWORDS = frozenset({
    # Observed on the real document (legal/financial boilerplate mistagged as ORG)
    "offer", "board", "company", "prospectus", "registrar", "syndicate",
    "issuer", "working day", "fiscals", "cap price", "net proceeds",
    "price band", "book building process", "upi mechanism", "n.a.", "n.a",
    "senior management", "chartered accountants", "sm", "upi id", "ifrs",
    "split of equity shares", "bonus issue", "national daily newspaper",
    "pune edition", "marathi", "documents for inspection",
    "bid/ offer period", "bid/offer period", "allotment", "ind as",
    "book running lead managers", "allotted equity shares", "first bidder",
    "bidder", "dp id", "client id", "asba account", "qualified institutional buyers",
    "non-institutional investors", "closes on", "technical and industry related terms",
    "key financial and operating metrics", "anchor investors",
    # Observed on the synthetic sample (field labels mistagged as ORG/PERSON)
    "social security", "credit card", "financial information", "dob",
    "ip", "aadhaar", "pan", "performance review", "emergency contacts",
    "primary", "date of birth", "personal information", "employment details",
    "system access", "email", "confidentiality notice",
})

_REGULATOR_ACRONYMS = frozenset({
    "sebi", "bse", "nse", "rbi", "roc", "cdsl", "nsdl", "asba", "upi",
    "scsbs", "icdr", "scrr", "mca", "rta", "isin",
    "securities and exchange board of india", "exchange board of india",
})

# "the X" / "our X" / "such X" immediately before the entity span: a strong
# signal of a legal defined-term back-reference rather than a proper name.
_DEFINED_TERM_PREFIX_RE = re.compile(r"\b(?:the|our|such|this)\s*$", re.IGNORECASE)

# spaCy frequently includes the leading article *inside* the ORG span itself
# (ent.text == "the SEBI ICDR Regulations", not just preceded by "the") —
# catch that case too, not just the preceding-context case above.
_DEFINED_TERM_LEADING_RE = re.compile(r"^(?:the|our|such|this)\s+", re.IGNORECASE)


_CURRENCY_AMOUNT_RE = re.compile(r"^[₹$€£]\s*[\d,.]+\s*(million|billion|thousand|crore|lakh)?$", re.IGNORECASE)


def _is_generic_or_regulator(text: str) -> bool:
    normalized = text.strip().lower()
    if normalized in _GENERIC_NOUN_STOPWORDS:
        return True
    if normalized in _REGULATOR_ACRONYMS:
        return True
    # Symbol-only or too short to plausibly be a name (e.g. currency signs
    # picked up as ORG by spaCy tokenisation quirks).
    if len(re.sub(r"[^A-Za-z]", "", text)) < 2:
        return True
    # Currency amounts ("₹475.00 MILLION") mistagged as ORG.
    if _CURRENCY_AMOUNT_RE.match(text.strip()):
        return True
    return False


def _is_defined_term_reference(text: str, full_text: str, start_char: int) -> bool:
    """
    True if *text* is a legal defined-term back-reference: preceded by, or
    itself starting with, 'the'/'our'/'such'/'this'.
    """
    if _DEFINED_TERM_LEADING_RE.match(text):
        return True
    window_start = max(0, start_char - 6)
    preceding = full_text[window_start:start_char]
    return bool(_DEFINED_TERM_PREFIX_RE.search(preceding))


def _is_field_label(text: str, full_text: str, end_char: int) -> bool:
    """True if *text* is immediately followed by ':' — a field label, not a value."""
    trailing = full_text[end_char:end_char + 2]
    return trailing.lstrip().startswith(":")


class NERDetector(BaseDetector):
    """
    Detect FULL_NAME, COMPANY, and ADDRESS using spaCy NER.

    Parameters
    ----------
    model_name:
        spaCy model to load.  ``"en_core_web_lg"`` is preferred.
    confidence_floor:
        Minimum confidence threshold; entities below this are dropped.
    """

    _TYPES = frozenset({"FULL_NAME", "COMPANY", "ADDRESS"})

    # spaCy label → PIIType mapping
    _LABEL_MAP = {
        "PERSON": PIIType.FULL_NAME,
        "ORG": PIIType.COMPANY,
        "GPE": PIIType.ADDRESS,   # Geo-political entity (city, country)
        "LOC": PIIType.ADDRESS,   # Non-GPE location
    }

    def __init__(
        self,
        model_name: str = "en_core_web_lg",
        confidence_floor: float = 0.50,
    ) -> None:
        super().__init__(name="NERDetector", pii_types=self._TYPES)
        self.model_name = model_name
        self.confidence_floor = confidence_floor
        self._nlp = self._load_model(model_name)

    # ----------------------------------------------------------------------- #
    # Model loading                                                             #
    # ----------------------------------------------------------------------- #

    @staticmethod
    def _load_model(model_name: str):
        """Load spaCy model with a helpful error if not installed."""
        try:
            import spacy  # type: ignore

            nlp = spacy.load(model_name)
            logger.info("spaCy model '%s' loaded successfully.", model_name)
            return nlp
        except OSError:
            # Try fallback to small model before raising
            fallback = "en_core_web_sm"
            if model_name != fallback:
                logger.warning(
                    "Model '%s' not found, trying fallback '%s'. "
                    "For better accuracy install: python -m spacy download %s",
                    model_name, fallback, model_name,
                )
                try:
                    import spacy  # type: ignore
                    return spacy.load(fallback)
                except OSError:
                    pass
            raise RuntimeError(
                f"spaCy model '{model_name}' is not installed.\n"
                f"Install it with:  python -m spacy download {model_name}\n"
                f"Or the smaller model:  python -m spacy download en_core_web_sm"
            )
        except ImportError:
            raise RuntimeError(
                "spaCy is not installed.  Run:  pip install spacy"
            )

    # ----------------------------------------------------------------------- #
    # Public interface                                                          #
    # ----------------------------------------------------------------------- #

    def detect(self, text: str) -> List[PIIEntity]:
        """
        Run NER on *text* and return PIIEntity objects.

        Runs spaCy per-paragraph rather than on the whole flattened document
        string. ``DocumentProcessor`` separates paragraphs with a single
        ``\\n`` (see its docstring), which is not a strong enough boundary
        for spaCy's sentence/entity segmentation on its own — on a real
        document this let entity spans bleed across paragraph breaks, e.g.
        a heading merging with the sentence below it into one ORG span
        ("Financial Information\\nBank account details are linked...").
        Chunking by paragraph and offsetting spans back into the global
        string eliminates this at the source, and is also considerably
        faster than running one NER pass over hundreds of thousands of
        characters via ``nlp.pipe``'s batching.
        """
        if not text.strip():
            return []

        entities: List[PIIEntity] = []
        for ent, chunk_offset in self._iter_paragraph_entities(text):
            entities.extend(self._entity_from_span(ent, text, chunk_offset))

        # Supplement with rule-based address detection (operates on the full
        # text directly; regex matches don't have the cross-paragraph
        # boundary problem NER spans do).
        entities.extend(self._detect_addresses_heuristic(text))

        return entities

    def _iter_paragraph_entities(self, text: str):
        """Yield (spacy_ent, chunk_start_offset) for every entity, chunked by paragraph."""
        chunks: List[str] = []
        offsets: List[int] = []
        pos = 0
        for line in text.split("\n"):
            chunks.append(line)
            offsets.append(pos)
            pos += len(line) + 1  # +1 for the '\n' consumed by split

        # batch_size caps how many Doc objects spaCy buffers at once. The default
        # (1000) peaks ~937MB on a large prospectus and OOM-kills the 512MB Render
        # instance; 25 peaks ~382MB for identical entities and no slowdown.
        for doc, offset in zip(self._nlp.pipe(chunks, batch_size=25), offsets):
            for ent in doc.ents:
                yield ent, offset

    def _entity_from_span(self, ent, full_text: str, chunk_offset: int) -> List[PIIEntity]:
        """Convert one spaCy entity (in chunk-local coordinates) to PIIEntity list."""
        pii_type = self._LABEL_MAP.get(ent.label_)
        if pii_type is None:
            return []

        confidence = self._default_confidence(pii_type)
        if confidence < self.confidence_floor:
            return []

        start_char = chunk_offset + ent.start_char
        end_char = chunk_offset + ent.end_char
        text = ent.text

        # Skip single-word GPE/LOC that are very common non-PII locations
        # (e.g. "America", "India" in generic sentences).
        if pii_type == PIIType.ADDRESS and len(text.split()) == 1:
            if not self._has_address_context(full_text, start_char, end_char):
                return []

        # Precision gates for COMPANY/FULL_NAME — see module docstring above
        # _GENERIC_NOUN_STOPWORDS for why these exist and what evidence
        # they're based on.
        if pii_type in (PIIType.COMPANY, PIIType.FULL_NAME):
            if _is_generic_or_regulator(text):
                return []
            if _is_field_label(text, full_text, end_char):
                return []
        if pii_type == PIIType.COMPANY:
            if _is_defined_term_reference(text, full_text, start_char):
                return []

        entity = PIIEntity(
            entity_type=pii_type,
            original_text=text,
            start=start_char,
            end=end_char,
            confidence=confidence,
            source="ner",
        )
        object.__setattr__(entity, "normalized_value", text.strip().lower())
        logger.debug(
            "NER found %s ('%s') at [%d:%d].",
            pii_type.value, ent.label_, start_char, end_char,
        )
        return [entity]

    # ----------------------------------------------------------------------- #
    # Address heuristic supplement                                              #
    # ----------------------------------------------------------------------- #

    def _detect_addresses_heuristic(self, text: str) -> List[PIIEntity]:
        """
        Detect full postal address patterns not caught by NER.

        spaCy GPE/LOC only flags city/country names; it misses full street
        addresses.  This heuristic regex catches patterns like:
          "123 Main Street, Brooklyn, NY 11201"
          "12 MG Road, Bengaluru 560001"

        Limitation: may produce false positives on non-address number + word
        sequences.  This is an acknowledged trade-off (documented in README).
        """
        entities = []
        for m in _ADDRESS_HEURISTIC_RE.finditer(text):
            raw = m.group(0).strip().rstrip(",")
            if len(raw) < 10:  # Too short to be a real address
                continue
            if _LEGAL_CITATION_RE.search(raw):
                continue
            entity = PIIEntity(
                entity_type=PIIType.ADDRESS,
                original_text=raw,
                start=m.start(),
                end=m.start() + len(raw),
                confidence=0.70,
                source="ner",
            )
            object.__setattr__(entity, "normalized_value", raw.strip().lower())
            entities.append(entity)
        return entities

    # ----------------------------------------------------------------------- #
    # Helpers                                                                   #
    # ----------------------------------------------------------------------- #

    @staticmethod
    def _default_confidence(pii_type: PIIType) -> float:
        """
        Return a sensible default confidence for NER-detected entities.

        These are calibrated from typical spaCy en_core_web_lg performance:
        PERSON ~85 %, ORG ~80 %, GPE/LOC ~75 %.
        """
        return {
            PIIType.FULL_NAME: 0.82,
            PIIType.COMPANY: 0.78,
            PIIType.ADDRESS: 0.72,
        }.get(pii_type, 0.70)

    @staticmethod
    def _has_address_context(text: str, start: int, end: int, window: int = 80) -> bool:
        """
        Return True if there is an address-context keyword near the span.

        Used to gate single-word GPE/LOC entities (e.g. "India") — we only
        flag them if they appear near words like "address", "residence", etc.
        """
        ctx_start = max(0, start - window)
        ctx_end = min(len(text), end + window)
        snippet = text[ctx_start:ctx_end]
        return bool(_ADDRESS_CONTEXT_KEYWORDS.search(snippet))

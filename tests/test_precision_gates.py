"""
test_precision_gates.py
-------------------------
Regression tests for false-positive fixes found by running the pipeline
against the real assignment document (a 47k-word Red Herring Prospectus).
See ner_detector.py module docstring above _GENERIC_NOUN_STOPWORDS and
plan.md Part 4 for the evidence behind each of these.
"""

import pytest

try:
    from src.ner_detector import NERDetector
    _NER_AVAILABLE = True
except RuntimeError:
    _NER_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not _NER_AVAILABLE, reason="spaCy model not installed"
)


@pytest.fixture(scope="module")
def ner():
    return NERDetector()


class TestAddressHeuristicWordBoundaryBug:
    """
    Regression for: IGNORECASE + no \\b around the street-type alternation
    let "ct" (from "court|ct\\.?") match as a substring inside unrelated
    words, e.g. "2023, respectively" got truncated to "2023, respect".
    """

    def test_does_not_truncate_inside_respectively(self, ner):
        text = "for Fiscals 2025, 2024 and 2023, respectively. Revenue grew."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "ADDRESS"]
        assert not any("respect" in e.original_text.lower() for e in entities)

    def test_still_detects_real_street_address(self, ner):
        # Make sure tightening the regex with \b didn't break real matches.
        text = "Registered office at 123 Main Street, Brooklyn, NY 11201."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "ADDRESS"]
        assert len(entities) >= 1


class TestLegalCitationNotAddress:
    def test_section_of_companies_act_not_flagged(self, ner):
        text = "As required under Section 32 of the Companies Act, disclosures are made."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "ADDRESS"]
        assert not any("Companies Act" in e.original_text for e in entities)

    def test_regulation_citation_not_flagged(self, ner):
        text = "In accordance with Regulation 31 of the SEBI ICDR Regulations."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "ADDRESS"]
        assert not any("ICDR Regulations" in e.original_text for e in entities)


class TestDefinedTermGate:
    """Legal defined-term back-references ('the X', 'our X') mistagged as ORG."""

    def test_the_prefixed_defined_term_not_company(self, ner):
        text = "This offering complies with the SEBI ICDR Regulations in all respects."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert not any("SEBI ICDR Regulations" in e.original_text for e in entities)

    def test_our_prefixed_defined_term_not_company(self, ner):
        text = "Members of our Promoter Group have provided undertakings."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert not any("Promoter Group" in e.original_text for e in entities)

    def test_real_company_name_still_detected(self, ner):
        # Real company names (not preceded by the/our) must still be found.
        text = "Shares were allotted to Microsoft Corporation last quarter."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert any("Microsoft" in e.original_text for e in entities)


class TestGenericNounAndRegulatorGate:
    @pytest.mark.parametrize("term", ["Offer", "Board", "Company", "Registrar"])
    def test_generic_noun_not_flagged_as_company(self, ner, term):
        text = f"The {term} was discussed at length in the meeting minutes today."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert not any(e.original_text.strip() == term for e in entities)

    def test_sebi_acronym_not_flagged_as_company(self, ner):
        text = "SEBI issued new guidelines for public offerings this year."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert not any(e.original_text.strip() == "SEBI" for e in entities)

    def test_currency_amount_not_flagged_as_company(self, ner):
        text = "The company raised ₹475.00 MILLION in the latest funding round."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert not any("475" in e.original_text for e in entities)


class TestNoCrossParagraphSpanBleed:
    """
    Regression for: running NER on the whole flattened document let entity
    spans bleed across paragraph breaks (a heading merging with the next
    line). Fixed by chunking NER per-paragraph in NERDetector.detect().
    """

    def test_no_entity_span_contains_newline(self, ner):
        text = (
            "3. Financial Information\n"
            "Bank account details are linked to the payroll system.\n"
            "Contact: Rashi Patil\n"
            "Date of Birth: 12/05/1990\n"
        )
        entities = ner.detect(text)
        assert all("\n" not in e.original_text for e in entities)

    def test_heading_does_not_merge_with_following_sentence(self, ner):
        text = "Financial Information\nBank account details are linked to payroll."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert not any(
            "Bank account details" in e.original_text for e in entities
        )

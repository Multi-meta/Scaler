"""
test_companies.py
-----------------
Unit tests for COMPANY detection via NER.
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


class TestCompanyDetector:
    def test_detects_tech_company(self, ner):
        text = "She works at Microsoft Corporation as a developer."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert any("Microsoft" in e.original_text for e in entities)

    def test_detects_pvt_ltd(self, ner):
        text = "ABC Technologies Pvt Ltd is headquartered in Pune."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        assert any("ABC" in e.original_text or "Technologies" in e.original_text
                   for e in entities)

    def test_source_is_ner(self, ner):
        text = "Google LLC announced new features."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        if entities:
            assert all(e.source == "ner" for e in entities)

    def test_does_not_confuse_person_as_company(self, ner):
        text = "John Smith joined the firm."
        company_entities = [e for e in ner.detect(text) if e.entity_type.value == "COMPANY"]
        # "John Smith" should not be labelled as a company
        assert not any("John Smith" in e.original_text for e in company_entities)

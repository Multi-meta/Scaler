"""
test_names.py
-------------
Unit tests for FULL_NAME detection via NER.

NER tests require the spaCy model to be installed.
Tests are marked with ``pytest.mark.ner`` and are skipped when spaCy
is unavailable.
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
    """Shared NERDetector instance (expensive to load)."""
    return NERDetector()


class TestFullNameDetector:
    def test_detects_simple_name(self, ner):
        text = "Rashi Patil submitted the application."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "FULL_NAME"]
        assert any("Rashi" in e.original_text for e in entities)

    def test_detects_western_name(self, ner):
        text = "John Smith is the account manager."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "FULL_NAME"]
        assert any("John" in e.original_text or "Smith" in e.original_text for e in entities)

    def test_does_not_flag_common_word_pair(self, ner):
        """'Annual Report' should NOT be a FULL_NAME."""
        text = "Please refer to the Annual Report for details."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "FULL_NAME"]
        assert not any("Annual Report" in e.original_text for e in entities)

    def test_does_not_flag_red_herring(self, ner):
        """'Red Herring' is not a real person name in a business context."""
        text = "This is a red herring argument."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "FULL_NAME"]
        assert not any("Red Herring" in e.original_text for e in entities)

    def test_multiple_names(self, ner):
        text = "Rashi Patil and Rohan Dey attended the meeting."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "FULL_NAME"]
        assert len(entities) >= 2

    def test_source_is_ner(self, ner):
        text = "Alice Johnson submitted the form."
        entities = [e for e in ner.detect(text) if e.entity_type.value == "FULL_NAME"]
        if entities:
            assert all(e.source == "ner" for e in entities)

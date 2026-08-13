"""
test_email.py
-------------
Unit tests for email detection and validation.
"""

import pytest
from src.regex_detector import RegexDetector
from src.validators import is_valid_email


DETECTOR = RegexDetector(enable_validation=True)


# --------------------------------------------------------------------------- #
# Validator unit tests                                                          #
# --------------------------------------------------------------------------- #

class TestEmailValidator:
    def test_simple_email(self):
        assert is_valid_email("john@example.com") is True

    def test_dotted_name(self):
        assert is_valid_email("john.doe@gmail.com") is True

    def test_plus_tag(self):
        assert is_valid_email("user+test@company.co.in") is True

    def test_subdomain(self):
        assert is_valid_email("admin@mail.internal.corp.org") is True

    def test_invalid_no_at(self):
        assert is_valid_email("notanemail") is False

    def test_invalid_no_tld(self):
        assert is_valid_email("user@domain") is False

    def test_invalid_double_at(self):
        assert is_valid_email("user@@domain.com") is False

    def test_invalid_empty(self):
        assert is_valid_email("") is False

    def test_uppercase_preserved(self):
        # Structural validation is case-insensitive
        assert is_valid_email("John.DOE@GMAIL.COM") is True


# --------------------------------------------------------------------------- #
# Detector integration tests                                                    #
# --------------------------------------------------------------------------- #

class TestEmailDetector:
    def test_detects_single_email(self):
        text = "Contact us at support@example.com for help."
        entities = DETECTOR._detect_email(text)
        assert len(entities) == 1
        assert entities[0].original_text == "support@example.com"
        assert entities[0].entity_type.value == "EMAIL"

    def test_detects_multiple_emails(self):
        text = "Send to alice@test.com and bob@demo.org please."
        entities = DETECTOR._detect_email(text)
        assert len(entities) == 2
        found = {e.original_text for e in entities}
        assert "alice@test.com" in found
        assert "bob@demo.org" in found

    def test_normalised_form_is_lowercase(self):
        text = "Email: John.DOE@Gmail.COM"
        entities = DETECTOR._detect_email(text)
        assert len(entities) == 1
        assert entities[0].normalized_value == "john.doe@gmail.com"

    def test_confidence_is_high(self):
        text = "reach@example.com"
        entities = DETECTOR._detect_email(text)
        assert entities[0].confidence >= 0.95

    def test_no_false_positive_plain_text(self):
        text = "The report was submitted on time."
        entities = DETECTOR._detect_email(text)
        assert len(entities) == 0

    def test_email_in_sentence(self):
        text = "Please cc john@corp.io on the reply."
        entities = DETECTOR._detect_email(text)
        assert any(e.original_text == "john@corp.io" for e in entities)

    def test_positions_are_correct(self):
        text = "Email: hello@world.com is here."
        entities = DETECTOR._detect_email(text)
        assert len(entities) == 1
        e = entities[0]
        assert text[e.start:e.end] == e.original_text

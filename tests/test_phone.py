"""
test_phone.py
-------------
Unit tests for phone number detection and validation.
"""

import pytest
from src.regex_detector import RegexDetector
from src.validators import is_valid_phone, normalize_phone


DETECTOR = RegexDetector(enable_validation=True)
DETECTOR_NOVALIDATE = RegexDetector(enable_validation=False)


class TestPhoneValidator:
    def test_us_with_country_code(self):
        # 555 numbers are fictitious (rejected by phonenumbers library).
        # Use a real US format number instead.
        assert is_valid_phone("+1 415 555 2671") is True  # valid NANP format

    def test_us_parens(self):
        assert is_valid_phone("(555) 123-4567") is True

    def test_indian_with_country_code(self):
        assert is_valid_phone("+91 9876543210") is True

    def test_indian_no_country_code(self):
        # 10-digit Indian mobile — validate as IN
        assert is_valid_phone("9876543210", default_region="IN") is True

    def test_indian_concatenated(self):
        assert is_valid_phone("+919876543210") is True

    def test_uk_number(self):
        assert is_valid_phone("+44 20 7946 0958") is True

    def test_invalid_too_short(self):
        assert is_valid_phone("123") is False

    def test_invalid_all_zeros(self):
        assert is_valid_phone("0000000000") is False

    def test_invalid_random_digits(self):
        # 15-digit random sequence — very unlikely to be a valid phone
        assert is_valid_phone("999999999999999") is False

    def test_normalize_returns_e164(self):
        result = normalize_phone("+91 9876543210")
        assert result == "+919876543210"


class TestPhoneDetector:
    def test_detects_us_phone(self):
        # Use a real NANP-valid number (not the fictitious 555 block)
        text = "Call us at +1 415 555 2671 today."
        entities = DETECTOR._detect_phone(text)
        assert any("+1" in e.original_text for e in entities)

    def test_detects_indian_phone(self):
        text = "Contact Rashi at +91 9876543210 for details."
        entities = DETECTOR._detect_phone(text)
        assert len(entities) >= 1

    def test_does_not_flag_short_numbers(self):
        text = "Order ID: 123456 was processed."
        entities = DETECTOR._detect_phone(text)
        # Short 6-digit numbers should not be flagged as phones
        assert all(len(e.original_text.replace(" ", "").replace("-", "")) >= 7
                   for e in entities)

    def test_normalised_e164(self):
        text = "Phone: +91 9876543210"
        entities = DETECTOR._detect_phone(text)
        assert len(entities) >= 1
        # normalized_value should be E.164
        assert any("+" in e.normalized_value for e in entities)

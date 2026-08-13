"""
test_ssn.py
-----------
Unit tests for Social Security Number detection and validation.
"""

import pytest
from src.regex_detector import RegexDetector
from src.validators import is_valid_ssn, normalize_ssn


DETECTOR = RegexDetector(enable_validation=True)
DETECTOR_NOVALIDATE = RegexDetector(enable_validation=False)


class TestSSNValidator:
    def test_valid_standard_format(self):
        assert is_valid_ssn("123-45-6789") is True

    def test_valid_space_format(self):
        assert is_valid_ssn("123 45 6789") is True

    def test_valid_no_separator(self):
        assert is_valid_ssn("123456789") is True

    def test_invalid_area_000(self):
        assert is_valid_ssn("000-45-6789") is False

    def test_invalid_area_666(self):
        assert is_valid_ssn("666-45-6789") is False

    def test_invalid_area_900s(self):
        assert is_valid_ssn("900-45-6789") is False

    def test_invalid_group_00(self):
        assert is_valid_ssn("123-00-6789") is False

    def test_invalid_serial_0000(self):
        assert is_valid_ssn("123-45-0000") is False

    def test_invalid_too_short(self):
        assert is_valid_ssn("12-34-567") is False

    def test_normalize_dashes(self):
        assert normalize_ssn("123456789") == "123-45-6789"

    def test_normalize_spaces(self):
        assert normalize_ssn("123 45 6789") == "123-45-6789"


class TestSSNDetector:
    def test_detects_strict_format(self):
        text = "My SSN is 321-54-9876 and is confidential."
        entities = DETECTOR._detect_ssn(text)
        assert len(entities) >= 1
        assert any("321-54-9876" in e.original_text for e in entities)

    def test_detects_with_context_keyword(self):
        text = "Social Security Number: 456 78 9012"
        entities = DETECTOR._detect_ssn(text)
        assert len(entities) >= 1

    def test_does_not_flag_invalid_area(self):
        text = "Reference: 000-12-3456"
        entities = DETECTOR._detect_ssn(text)
        assert len(entities) == 0

    def test_does_not_flag_arbitrary_9_digits(self):
        text = "Transaction ID: 987654321"
        entities = DETECTOR._detect_ssn(text)
        # Without context keyword, bare 9 digits should NOT be detected
        # (strict format without keyword requires 3-2-4 grouping)
        assert len(entities) == 0

    def test_context_ssn_keyword(self):
        text = "SSN: 234-56-7890"
        entities = DETECTOR._detect_ssn(text)
        assert len(entities) >= 1

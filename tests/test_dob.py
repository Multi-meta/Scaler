"""
test_dob.py
-----------
Unit tests for Date-of-Birth detection.

Key requirement: DOB detection is context-gated.
A plain date like "12/05/1999" should NOT be flagged unless a DOB
keyword precedes it.
"""

import pytest
from src.regex_detector import RegexDetector


DETECTOR = RegexDetector(enable_validation=True)


class TestDOBDetector:
    def test_dob_slash_format(self):
        text = "Date of Birth: 12/05/1999"
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 1
        assert "12/05/1999" in entities[0].original_text

    def test_dob_abbreviated_keyword(self):
        text = "DOB: 12 May 1999"
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 1

    def test_dob_long_month_name(self):
        text = "Born on: May 12, 1999"
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 1

    def test_dob_dot_separated(self):
        text = "D.O.B: 01/01/1990"
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 1

    def test_birth_date_keyword(self):
        text = "Birth Date: 15 August 1985"
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 1

    def test_plain_date_not_flagged(self):
        """A date without a DOB keyword must NOT be flagged."""
        text = "The company was founded on 12/05/1999."
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 0

    def test_meeting_date_not_flagged(self):
        text = "The board meeting is scheduled for 10 June 2024."
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 0

    def test_multiple_dob_in_document(self):
        text = (
            "Employee 1 DOB: 01/01/1990. "
            "Employee 2 date of birth: 15 March 1985."
        )
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 2

    def test_dob_case_insensitive(self):
        text = "DATE OF BIRTH: 25/12/1980"
        entities = DETECTOR._detect_dob(text)
        assert len(entities) == 1

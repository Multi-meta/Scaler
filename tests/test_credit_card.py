"""
test_credit_card.py
-------------------
Unit tests for credit card detection and Luhn validation.
"""

import pytest
from src.regex_detector import RegexDetector
from src.validators import luhn_check, normalize_card


DETECTOR = RegexDetector(enable_validation=True)


class TestLuhnAlgorithm:
    """Test the Luhn checksum algorithm directly."""

    def test_visa_test_card(self):
        # 4111 1111 1111 1111 — canonical Visa test card, must pass Luhn
        assert luhn_check("4111111111111111") is True

    def test_mastercard_test_card(self):
        assert luhn_check("5500005555555559") is True

    def test_amex_test_card(self):
        assert luhn_check("371449635398431") is True

    def test_discover_test_card(self):
        assert luhn_check("6011111111111117") is True

    def test_valid_with_spaces(self):
        assert luhn_check("4111 1111 1111 1111") is True

    def test_valid_with_hyphens(self):
        assert luhn_check("4111-1111-1111-1111") is True

    def test_invalid_random_digits(self):
        assert luhn_check("1234567890123456") is False

    def test_invalid_all_zeros(self):
        # Mathematically: 0*2=0, sum=0, 0%10=0 => Luhn PASSES for all-zeros.
        # Real card networks reject 0000... by network-prefix rules, not Luhn.
        # This test documents the known behaviour of the Luhn algorithm itself.
        assert luhn_check("0000000000000000") is True  # Luhn passes; network rules reject

    def test_invalid_too_short(self):
        assert luhn_check("123456789012") is False

    def test_invalid_too_long(self):
        assert luhn_check("12345678901234567890") is False

    def test_off_by_one_fails(self):
        # Change last digit of valid card — should fail Luhn
        assert luhn_check("4111111111111112") is False

    def test_normalize_removes_separators(self):
        assert normalize_card("4111-1111-1111-1111") == "4111111111111111"
        assert normalize_card("4111 1111 1111 1111") == "4111111111111111"


class TestCreditCardDetector:
    def test_detects_spaced_visa(self):
        text = "Card: 4111 1111 1111 1111 expires 12/26."
        entities = DETECTOR._detect_credit_card(text)
        assert len(entities) == 1
        assert "4111" in entities[0].original_text

    def test_detects_hyphenated_card(self):
        text = "Payment with 4111-1111-1111-1111 was approved."
        entities = DETECTOR._detect_credit_card(text)
        assert len(entities) == 1

    def test_detects_unformatted_card(self):
        text = "CC: 4111111111111111"
        entities = DETECTOR._detect_credit_card(text)
        assert len(entities) == 1

    def test_does_not_flag_order_id(self):
        # A 16-digit order ID that fails Luhn
        text = "Order #1234567890123456 placed."
        entities = DETECTOR._detect_credit_card(text)
        assert len(entities) == 0

    def test_does_not_flag_random_digits(self):
        text = "Reference 9999888877776666"
        entities = DETECTOR._detect_credit_card(text)
        # 9999888877776666 does not pass Luhn
        assert len(entities) == 0

    def test_mastercard_detected(self):
        text = "Paid via 5500 0055 5555 5559."
        entities = DETECTOR._detect_credit_card(text)
        assert len(entities) == 1

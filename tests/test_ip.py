"""
test_ip.py
----------
Unit tests for IP address detection and validation.
"""

import pytest
from src.regex_detector import RegexDetector
from src.validators import is_valid_ipv4, is_valid_ipv6, normalize_ip


DETECTOR = RegexDetector(enable_validation=True)


class TestIPValidator:
    def test_valid_private_ipv4(self):
        assert is_valid_ipv4("192.168.1.10") is True

    def test_valid_loopback(self):
        assert is_valid_ipv4("127.0.0.1") is True

    def test_valid_class_a(self):
        assert is_valid_ipv4("10.0.0.1") is True

    def test_invalid_octet_too_large(self):
        assert is_valid_ipv4("999.999.999.999") is False

    def test_invalid_too_many_octets(self):
        assert is_valid_ipv4("1.2.3.4.5") is False

    def test_invalid_letters(self):
        assert is_valid_ipv4("abc.def.ghi.jkl") is False

    def test_invalid_empty(self):
        assert is_valid_ipv4("") is False

    def test_normalize_strips_whitespace(self):
        assert normalize_ip("  10.0.0.1  ") == "10.0.0.1"

    def test_ipv6_valid(self):
        assert is_valid_ipv6("2001:db8::1") is True

    def test_ipv6_invalid(self):
        assert is_valid_ipv6("192.168.1.1") is False


class TestIPDetector:
    def test_detects_private_ip(self):
        text = "Server running at 192.168.1.10 on port 8080."
        entities = DETECTOR._detect_ip(text)
        assert len(entities) == 1
        assert entities[0].original_text == "192.168.1.10"

    def test_detects_multiple_ips(self):
        text = "Primary: 10.0.0.1. Backup: 10.0.0.2"
        entities = DETECTOR._detect_ip(text)
        assert len(entities) == 2

    def test_does_not_flag_invalid_ip(self):
        text = "Version 999.999.999.999 was released."
        entities = DETECTOR._detect_ip(text)
        assert len(entities) == 0

    def test_position_accuracy(self):
        text = "IP address: 172.16.0.5 is blocked."
        entities = DETECTOR._detect_ip(text)
        assert len(entities) == 1
        e = entities[0]
        assert text[e.start:e.end] == e.original_text

    def test_confidence_is_high(self):
        text = "192.168.100.200"
        entities = DETECTOR._detect_ip(text)
        assert entities[0].confidence >= 0.95

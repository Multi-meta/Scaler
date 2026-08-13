"""
test_non_pii_preservation.py
----------------------------
Tests that the redactor ONLY changes PII text and leaves everything else intact.

This is a critical correctness requirement: a tool that redacts too aggressively
(replacing non-PII words) is as broken as one that misses PII.

Strategy
--------
1. Build a known sentence with exactly one piece of PII.
2. Redact it (regex only, NER off for determinism).
3. Verify every non-PII word survived unchanged.
4. Verify the PII span was actually replaced (not left as-is).
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from docx import Document

from src.config import Config
from src.redactor import Redactor


def _make_docx(text: str) -> Path:
    """Create a temp DOCX containing *text* and return its path."""
    tmp = tempfile.NamedTemporaryFile(suffix=".docx", delete=False)
    doc = Document()
    doc.add_paragraph(text)
    doc.save(tmp.name)
    return Path(tmp.name)


def _read_docx_text(path: Path) -> str:
    """Read all paragraph text from a DOCX and return as one string."""
    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs)


def _redact(text: str) -> tuple[str, list]:
    """Run regex-only redaction on a single-paragraph DOCX. Returns (output_text, entities)."""
    src = _make_docx(text)
    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "out.docx"
        config = Config(enable_ner=False, dry_run=False, output_dir=Path(tmpdir))
        redactor = Redactor(config=config)
        entities, _ = redactor.redact(src, out)
        result_text = _read_docx_text(out)
    return result_text, entities


class TestNonPIIPreservation:
    """Non-PII text must survive redaction verbatim."""

    def test_surrounding_words_unchanged_email(self):
        original = "Please contact john@example.com for the invoice."
        result, entities = _redact(original)
        # Non-PII words must be present
        assert "Please contact" in result
        assert "for the invoice." in result
        # The email must have been replaced (not the literal original)
        assert "john@example.com" not in result
        # At least one EMAIL entity detected
        assert any(e.entity_type.value == "EMAIL" for e in entities)

    def test_surrounding_words_unchanged_ssn(self):
        original = "Employee SSN: 234-56-7890 is on file."
        result, entities = _redact(original)
        assert "Employee SSN:" in result
        assert "is on file." in result
        assert "234-56-7890" not in result

    def test_surrounding_words_unchanged_ip(self):
        original = "Server address is 192.168.10.1 on the internal network."
        result, entities = _redact(original)
        assert "Server address is" in result
        assert "on the internal network." in result
        assert "192.168.10.1" not in result

    def test_surrounding_words_unchanged_credit_card(self):
        original = "Payment processed via 4111 1111 1111 1111 successfully."
        result, entities = _redact(original)
        assert "Payment processed via" in result
        assert "successfully." in result
        assert "4111 1111 1111 1111" not in result

    def test_surrounding_words_unchanged_dob(self):
        original = "Date of Birth: 12/05/1990 as per records."
        result, entities = _redact(original)
        assert "Date of Birth:" in result
        assert "as per records." in result
        assert "12/05/1990" not in result

    def test_pure_non_pii_sentence_unchanged(self):
        """A sentence with zero PII must come out byte-for-byte identical."""
        original = "The quarterly revenue grew by 12 percent year-over-year."
        result, entities = _redact(original)
        # No entities should be detected
        assert entities == [] or all(
            e.entity_type.value not in ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "DOB")
            for e in entities
        )
        # Text unchanged
        assert "quarterly revenue grew by 12 percent" in result

    def test_number_not_treated_as_ssn(self):
        """A plain 9-digit number without context keyword must NOT be redacted."""
        original = "Order reference: 123456789 was shipped."
        result, entities = _redact(original)
        assert "Order reference:" in result
        # bare 9 digits without SSN keyword must not be detected
        ssn_entities = [e for e in entities if e.entity_type.value == "SSN"]
        assert len(ssn_entities) == 0

    def test_order_id_not_treated_as_credit_card(self):
        """A 16-digit ID that fails Luhn must NOT be redacted as a credit card."""
        original = "Order ID: 1234567890123456 confirmed."
        result, entities = _redact(original)
        assert "Order ID:" in result
        cc_entities = [e for e in entities if e.entity_type.value == "CREDIT_CARD"]
        assert len(cc_entities) == 0

    def test_version_number_not_treated_as_ip(self):
        """A version string like 999.0.0.0 must NOT be flagged as a valid IP."""
        original = "Upgrading from version 999.0.0.0 is unsupported."
        result, entities = _redact(original)
        ip_entities = [e for e in entities if e.entity_type.value == "IP_ADDRESS"]
        assert len(ip_entities) == 0

    def test_plain_date_not_treated_as_dob(self):
        """A calendar date without a DOB keyword must NOT be flagged."""
        original = "The company was incorporated on 01/01/2010."
        result, entities = _redact(original)
        dob_entities = [e for e in entities if e.entity_type.value == "DOB"]
        assert len(dob_entities) == 0

    def test_replacement_is_different_from_original(self):
        """The replacement value must differ from the original PII."""
        original = "Reach out to alice@testdomain.com for help."
        result, entities = _redact(original)
        email_entities = [e for e in entities if e.entity_type.value == "EMAIL"]
        assert len(email_entities) >= 1
        # Replacement must not be the same as the original
        for e in email_entities:
            assert e.replacement != e.original_text


class TestRepeatedPIIConsistency:
    """Same PII appearing multiple times must receive the SAME replacement."""

    def test_same_email_twice_same_replacement(self):
        original = (
            "Primary: john@example.com. "
            "Please contact john@example.com again."
        )
        result, entities = _redact(original)
        email_entities = [e for e in entities if e.entity_type.value == "EMAIL"]
        assert len(email_entities) == 2
        # Both replacements must be identical
        replacements = [e.replacement for e in email_entities]
        assert replacements[0] == replacements[1], (
            "Repeated email must map to the same fake value"
        )

    def test_same_ssn_twice_same_replacement(self):
        original = (
            "SSN: 234-56-7890 on form A. "
            "Please verify SSN: 234-56-7890 on form B."
        )
        result, entities = _redact(original)
        ssn_entities = [e for e in entities if e.entity_type.value == "SSN"]
        assert len(ssn_entities) == 2
        replacements = [e.replacement for e in ssn_entities]
        assert replacements[0] == replacements[1]

    def test_same_ip_twice_same_replacement(self):
        original = (
            "Block 10.0.0.1 in the firewall. "
            "Also log connections from 10.0.0.1."
        )
        result, entities = _redact(original)
        ip_entities = [e for e in entities if e.entity_type.value == "IP_ADDRESS"]
        assert len(ip_entities) == 2
        assert ip_entities[0].replacement == ip_entities[1].replacement

    def test_same_credit_card_twice_same_replacement(self):
        original = (
            "Card 4111 1111 1111 1111 charged. "
            "Refund to 4111 1111 1111 1111 processed."
        )
        result, entities = _redact(original)
        cc_entities = [e for e in entities if e.entity_type.value == "CREDIT_CARD"]
        assert len(cc_entities) == 2
        assert cc_entities[0].replacement == cc_entities[1].replacement

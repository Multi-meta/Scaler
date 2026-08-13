"""
test_pipeline_integration.py
-----------------------------
End-to-end integration tests using the REAL sample document at
``data/input/input.docx``.

These tests call the actual redaction pipeline (not mocks) and verify:
1. The redacted DOCX is produced and is a valid file.
2. Known PII from the input document is NOT present in the output.
3. Known safe phrases (non-PII) ARE still present in the output.
4. All 9 PII types are detected at least once.
5. The evaluation engine produces sensible metrics against ground truth.

Requirements
------------
- ``data/input/input.docx`` must exist (run ``python scripts/create_sample_data.py``).
- ``data/evaluation/ground_truth.json`` must exist.
- spaCy ``en_core_web_sm`` (or ``lg``) must be installed.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from docx import Document

ROOT = Path(__file__).parent.parent
INPUT_DOCX = ROOT / "data" / "input" / "input.docx"
GROUND_TRUTH_JSON = ROOT / "data" / "evaluation" / "ground_truth.json"


# Skip all tests if sample data does not exist yet
pytestmark = pytest.mark.skipif(
    not INPUT_DOCX.exists(),
    reason="data/input/input.docx not found — run: python scripts/create_sample_data.py"
)


@pytest.fixture(scope="module")
def redaction_result():
    """
    Run the full pipeline once (regex + NER) on input.docx.
    Returns (output_text: str, entities: list[PIIEntity]).
    Module-scoped so the heavy spaCy load runs only once.
    """
    from src.config import Config
    from src.redactor import Redactor

    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "redacted_output.docx"
        config = Config(faker_seed=42, enable_ner=True, output_dir=Path(tmpdir))
        redactor = Redactor(config=config)
        entities, summary = redactor.redact(INPUT_DOCX, out)
        doc = Document(str(out))
        output_text = "\n".join(p.text for p in doc.paragraphs)

    return output_text, entities


# --------------------------------------------------------------------------- #
# 1. Output file health                                                         #
# --------------------------------------------------------------------------- #

class TestOutputHealth:
    def test_output_text_is_non_empty(self, redaction_result):
        output_text, _ = redaction_result
        assert len(output_text.strip()) > 0

        assert "Employment Details" in output_text
        assert "System Access" in output_text


# --------------------------------------------------------------------------- #
# 2. Known PII is redacted                                                      #
# --------------------------------------------------------------------------- #

class TestKnownPIIRedacted:
    """
    Specific PII strings from the sample document must NOT appear in output.
    These values are manually verified from data/input/input.docx.
    """

    def test_primary_email_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "rashi.patil@example.com" not in output_text

    def test_secondary_email_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "rohan.dey@abctech.com" not in output_text

    def test_ssn_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "234-56-7890" not in output_text

    def test_primary_credit_card_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "4111 1111 1111 1111" not in output_text

    def test_secondary_credit_card_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "5500 0055 5555 5559" not in output_text

    def test_ip_address_1_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "192.168.1.100" not in output_text

    def test_ip_address_2_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "10.0.0.1" not in output_text

    def test_ip_address_3_redacted(self, redaction_result):
        output_text, _ = redaction_result
        assert "172.16.0.50" not in output_text


# --------------------------------------------------------------------------- #
# 3. Non-PII context is preserved                                               #
# --------------------------------------------------------------------------- #

class TestNonPIIPreservedInRealDoc:
    """
    Structural / non-PII phrases must survive redaction unchanged.
    """

    def test_confidentiality_keyword_present(self, redaction_result):
        output_text, _ = redaction_result
        assert "Confidentiality Notice" in output_text

    def test_bank_account_label_present(self, redaction_result):
        output_text, _ = redaction_result
        assert "Bank Account details" in output_text


    def test_relationship_label_present(self, redaction_result):
        output_text, _ = redaction_result
        assert "Relationship:" in output_text


# --------------------------------------------------------------------------- #
# 4. All 9 PII types detected at least once                                    #
# --------------------------------------------------------------------------- #

class TestAllPIITypesDetected:
    """
    The sample document is designed to contain all 9 required PII types.
    Each must be detected at least once by the full pipeline.
    """

    REQUIRED_TYPES = {
        "EMAIL", "PHONE", "SSN", "CREDIT_CARD",
        "IP_ADDRESS", "DOB", "FULL_NAME", "COMPANY", "ADDRESS",
    }

    def test_all_nine_types_found(self, redaction_result):
        _, entities = redaction_result
        detected_types = {e.entity_type.value for e in entities}
        missing = self.REQUIRED_TYPES - detected_types
        assert missing == set(), (
            f"Missing PII types in detection: {missing}\n"
            f"Detected: {detected_types}"
        )

    def test_email_count_at_least_two(self, redaction_result):
        _, entities = redaction_result
        emails = [e for e in entities if e.entity_type.value == "EMAIL"]
        assert len(emails) >= 2

    def test_phone_count_at_least_two(self, redaction_result):
        _, entities = redaction_result
        phones = [e for e in entities if e.entity_type.value == "PHONE"]
        assert len(phones) >= 2

    def test_ip_count_exactly_three(self, redaction_result):
        _, entities = redaction_result
        ips = [e for e in entities if e.entity_type.value == "IP_ADDRESS"]
        assert len(ips) == 3

    def test_credit_card_count_exactly_two(self, redaction_result):
        _, entities = redaction_result
        ccs = [e for e in entities if e.entity_type.value == "CREDIT_CARD"]
        assert len(ccs) == 2

    def test_ssn_count_exactly_one(self, redaction_result):
        _, entities = redaction_result
        ssns = [e for e in entities if e.entity_type.value == "SSN"]
        assert len(ssns) == 1


# --------------------------------------------------------------------------- #
# 5. Replacement consistency across the real document                          #
# --------------------------------------------------------------------------- #

class TestConsistencyInRealDoc:
    """Repeated PII in the real document must get identical fake values."""

    def test_repeated_email_same_replacement(self, redaction_result):
        """rashi.patil@example.com appears twice; both must get same replacement."""
        _, entities = redaction_result
        target = "rashi.patil@example.com"
        occurrences = [
            e for e in entities
            if e.entity_type.value == "EMAIL" and e.original_text == target
        ]
        if len(occurrences) >= 2:
            replacements = {e.replacement for e in occurrences}
            assert len(replacements) == 1, (
                f"Same email got different replacements: {replacements}"
            )

    def test_repeated_phone_same_replacement(self, redaction_result):
        """The primary phone +91 9876543210 appears twice; must get same replacement."""
        _, entities = redaction_result
        target = "+91 9876543210"
        occurrences = [
            e for e in entities
            if e.entity_type.value == "PHONE" and e.original_text.strip() == target
        ]
        if len(occurrences) >= 2:
            replacements = {e.replacement for e in occurrences}
            assert len(replacements) == 1


# --------------------------------------------------------------------------- #
# 6. Evaluation against ground truth                                            #
# --------------------------------------------------------------------------- #

class TestEvaluationAgainstGroundTruth:
    """
    Run evaluation against the manually verified ground_truth.json.
    Verify that metrics are computed and are within expected ranges.
    """

    @pytest.fixture(scope="class")
    def eval_report(self, redaction_result):
        if not GROUND_TRUTH_JSON.exists():
            pytest.skip("ground_truth.json not found")
        from src.evaluator import Evaluator
        _, entities = redaction_result
        evaluator = Evaluator(match_mode="overlap")
        gt = evaluator.load_ground_truth(GROUND_TRUTH_JSON)
        return evaluator.evaluate(gt, entities)

    def test_overall_recall_above_threshold(self, eval_report):
        """Overall recall must be >= 0.60 (we prioritise catching PII)."""
        assert eval_report.overall_recall >= 0.60, (
            f"Recall {eval_report.overall_recall:.3f} is below 0.60 threshold"
        )

    def test_overall_precision_above_threshold(self, eval_report):
        """Overall precision must be >= 0.40."""
        assert eval_report.overall_precision >= 0.40

    def test_structured_types_perfect_or_near_perfect(self, eval_report):
        """Regex-detected types (SSN, CREDIT_CARD, IP_ADDRESS) should have F1=1.0."""
        for ptype in ("SSN", "CREDIT_CARD", "IP_ADDRESS"):
            if ptype in eval_report.per_type:
                m = eval_report.per_type[ptype]
                assert m.f1 >= 0.80, (
                    f"{ptype}: F1={m.f1:.3f} is unexpectedly low "
                    f"(TP={m.tp}, FP={m.fp}, FN={m.fn})"
                )

    def test_no_type_has_zero_recall_with_gt(self, eval_report):
        """Every type that has ground truth entries must have recall > 0."""
        for entity_type, m in eval_report.per_type.items():
            total_gt = m.tp + m.fn
            if total_gt > 0:
                assert m.recall > 0.0, (
                    f"{entity_type}: recall=0 with {total_gt} ground truth entries"
                )

    def test_report_serialisable_to_dict(self, eval_report):
        import json
        d = eval_report.to_dict()
        serialised = json.dumps(d)
        assert len(serialised) > 0
        assert "overall" in d

"""
test_evaluation.py
------------------
Unit tests for the Evaluator module itself.

These tests verify that TP, FP, FN, Precision, Recall, F1, and
Entity Accuracy are computed correctly for known inputs — ensuring
that when we run a real evaluation, we trust the numbers it produces.

Test philosophy
---------------
- Use hand-crafted ground truth and prediction lists with KNOWN correct answers.
- Never let the detector generate the predictions used in these tests.
- Assert exact arithmetic results, not approximate floats.
"""

from __future__ import annotations

import pytest

from src.evaluator import Evaluator, EvaluationReport, TypeMetrics
from src.models import GroundTruthEntry, PIIEntity, PIIType


# --------------------------------------------------------------------------- #
# Helpers                                                                       #
# --------------------------------------------------------------------------- #

def _gt(text: str, entity_type: str, start: int, end: int) -> GroundTruthEntry:
    return GroundTruthEntry(text=text, entity_type=entity_type, start=start, end=end)


def _pred(entity_type: PIIType, start: int, end: int, text: str = "x") -> PIIEntity:
    e = PIIEntity(
        entity_type=entity_type,
        original_text=text * (end - start),
        start=start,
        end=end,
        confidence=0.99,
        source="regex",
    )
    e.replacement = "REPLACED"
    return e


# --------------------------------------------------------------------------- #
# TypeMetrics arithmetic                                                        #
# --------------------------------------------------------------------------- #

class TestTypeMetricsArithmetic:
    """Verify that the metric formulas are implemented correctly."""

    def test_perfect_precision_recall(self):
        m = TypeMetrics(entity_type="EMAIL", tp=5, fp=0, fn=0)
        assert m.precision == 1.0
        assert m.recall == 1.0
        assert m.f1 == 1.0
        assert m.entity_accuracy == 1.0

    def test_zero_tp_zero_fp(self):
        """No predictions at all: precision undefined -> 0.0."""
        m = TypeMetrics(entity_type="EMAIL", tp=0, fp=0, fn=3)
        assert m.precision == 0.0
        assert m.recall == 0.0
        assert m.f1 == 0.0

    def test_precision_formula(self):
        # TP=3, FP=1 -> P = 3/4 = 0.75
        m = TypeMetrics(entity_type="EMAIL", tp=3, fp=1, fn=0)
        assert abs(m.precision - 0.75) < 1e-9

    def test_recall_formula(self):
        # TP=2, FN=2 -> R = 2/4 = 0.5
        m = TypeMetrics(entity_type="EMAIL", tp=2, fp=0, fn=2)
        assert abs(m.recall - 0.5) < 1e-9

    def test_f1_formula(self):
        # P=0.75, R=0.5 -> F1 = 2*0.75*0.5/(0.75+0.5) = 0.6
        m = TypeMetrics(entity_type="EMAIL", tp=3, fp=1, fn=3)
        # P = 3/4 = 0.75, R = 3/6 = 0.5
        assert abs(m.f1 - 0.6) < 1e-9

    def test_entity_accuracy_formula(self):
        # Jaccard: TP/(TP+FP+FN) = 2/(2+1+1) = 0.5
        m = TypeMetrics(entity_type="EMAIL", tp=2, fp=1, fn=1)
        assert abs(m.entity_accuracy - 0.5) < 1e-9

    def test_all_false_positives(self):
        # Zero TP, some FP -> precision = 0
        m = TypeMetrics(entity_type="SSN", tp=0, fp=5, fn=3)
        assert m.precision == 0.0
        assert m.recall == 0.0


# --------------------------------------------------------------------------- #
# Evaluator exact-match mode                                                    #
# --------------------------------------------------------------------------- #

class TestEvaluatorExactMatch:
    def setup_method(self):
        self.evaluator = Evaluator(match_mode="exact")

    def test_perfect_match(self):
        gt = [_gt("test@example.com", "EMAIL", 10, 26)]
        pred = [_pred(PIIType.EMAIL, 10, 26, "test@example.com")]
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 1
        assert m.fp == 0
        assert m.fn == 0

    def test_missed_entity_is_fn(self):
        gt = [_gt("test@example.com", "EMAIL", 10, 26)]
        pred = []  # Detector missed it
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 0
        assert m.fp == 0
        assert m.fn == 1

    def test_extra_prediction_is_fp(self):
        gt = []  # No ground truth PII
        pred = [_pred(PIIType.EMAIL, 10, 26)]  # False positive
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 0
        assert m.fp == 1
        assert m.fn == 0

    def test_wrong_type_is_fp_and_fn(self):
        """Detector finds EMAIL where ground truth says PHONE -> FP for EMAIL, FN for PHONE."""
        gt = [_gt("555-1234", "PHONE", 0, 8)]
        pred = [_pred(PIIType.EMAIL, 0, 8)]
        report = self.evaluator.evaluate(gt, pred)
        assert report.per_type["EMAIL"].fp == 1
        assert report.per_type["EMAIL"].tp == 0
        assert report.per_type["PHONE"].fn == 1

    def test_offset_mismatch_is_not_tp_in_exact_mode(self):
        """Exact mode: off-by-one offsets count as FP + FN, not TP."""
        gt = [_gt("test@example.com", "EMAIL", 10, 26)]
        pred = [_pred(PIIType.EMAIL, 10, 27)]  # end off by 1
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 0
        assert m.fp == 1
        assert m.fn == 1

    def test_multiple_types(self):
        gt = [
            _gt("john@test.com", "EMAIL", 0, 13),
            _gt("123-45-6789", "SSN", 20, 31),
        ]
        pred = [
            _pred(PIIType.EMAIL, 0, 13),
            _pred(PIIType.SSN, 20, 31),
        ]
        report = self.evaluator.evaluate(gt, pred)
        assert report.per_type["EMAIL"].tp == 1
        assert report.per_type["SSN"].tp == 1
        assert report.overall_tp == 2
        assert report.overall_fp == 0
        assert report.overall_fn == 0

    def test_overall_precision_recall_f1(self):
        """3 GT, 2 correct predictions, 1 FP -> overall P=0.667, R=0.667."""
        gt = [
            _gt("a@b.com", "EMAIL", 0, 7),
            _gt("c@d.com", "EMAIL", 10, 17),
            _gt("192.168.1.1", "IP_ADDRESS", 20, 31),
        ]
        pred = [
            _pred(PIIType.EMAIL, 0, 7),
            _pred(PIIType.EMAIL, 10, 17),
            _pred(PIIType.EMAIL, 40, 47),  # FP
        ]
        report = self.evaluator.evaluate(gt, pred)
        assert report.overall_tp == 2
        assert report.overall_fp == 1
        assert report.overall_fn == 1
        assert abs(report.overall_precision - 2/3) < 1e-9
        assert abs(report.overall_recall - 2/3) < 1e-9


# --------------------------------------------------------------------------- #
# Evaluator overlap-match mode                                                  #
# --------------------------------------------------------------------------- #

class TestEvaluatorOverlapMatch:
    def setup_method(self):
        self.evaluator = Evaluator(match_mode="overlap")

    def test_partial_overlap_counts_as_tp(self):
        """In overlap mode, a partial span still counts as TP."""
        gt = [_gt("john@example.com", "EMAIL", 10, 26)]
        pred = [_pred(PIIType.EMAIL, 10, 27)]  # 1 char longer
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 1
        assert m.fp == 0
        assert m.fn == 0

    def test_no_overlap_is_fp_and_fn(self):
        gt = [_gt("a@b.com", "EMAIL", 0, 7)]
        pred = [_pred(PIIType.EMAIL, 50, 57)]  # completely different span
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 0
        assert m.fp == 1
        assert m.fn == 1

    def test_adjacent_spans_not_overlapping(self):
        """end1 == start2 means adjacent, not overlapping."""
        gt = [_gt("a@b.com", "EMAIL", 0, 7)]
        pred = [_pred(PIIType.EMAIL, 7, 14)]  # adjacent, no overlap
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        assert m.tp == 0

    def test_one_gt_matched_only_once(self):
        """Multiple predictions overlapping the same GT entity: only 1 TP."""
        gt = [_gt("a@b.com", "EMAIL", 0, 7)]
        pred = [
            _pred(PIIType.EMAIL, 0, 7),
            _pred(PIIType.EMAIL, 1, 6),  # also overlaps same GT
        ]
        report = self.evaluator.evaluate(gt, pred)
        m = report.per_type["EMAIL"]
        # 1 TP, 1 FP (second prediction has no unmatched GT)
        assert m.tp == 1
        assert m.fp == 1


# --------------------------------------------------------------------------- #
# EvaluationReport overall aggregation                                          #
# --------------------------------------------------------------------------- #

class TestEvaluationReportAggregation:
    def test_overall_tp_is_sum(self):
        report = EvaluationReport(match_mode="overlap")
        report.per_type["EMAIL"] = TypeMetrics("EMAIL", tp=3, fp=1, fn=0)
        report.per_type["SSN"] = TypeMetrics("SSN", tp=2, fp=0, fn=1)
        assert report.overall_tp == 5
        assert report.overall_fp == 1
        assert report.overall_fn == 1

    def test_overall_precision(self):
        report = EvaluationReport(match_mode="overlap")
        report.per_type["EMAIL"] = TypeMetrics("EMAIL", tp=4, fp=1, fn=0)
        # P = 4/5 = 0.8
        assert abs(report.overall_precision - 0.8) < 1e-9

    def test_to_dict_structure(self):
        report = EvaluationReport(match_mode="overlap")
        report.per_type["IP_ADDRESS"] = TypeMetrics("IP_ADDRESS", tp=3, fp=0, fn=0)
        d = report.to_dict()
        assert "match_mode" in d
        assert "per_type" in d
        assert "overall" in d
        assert d["overall"]["TP"] == 3
        assert d["overall"]["Precision"] == 1.0

    def test_markdown_table_renders(self):
        from src.evaluator import Evaluator
        report = EvaluationReport(match_mode="overlap")
        report.per_type["EMAIL"] = TypeMetrics("EMAIL", tp=2, fp=1, fn=1)
        evaluator = Evaluator(match_mode="overlap")
        table = evaluator.render_markdown_table(report)
        assert "EMAIL" in table
        assert "Precision" in table
        assert "Recall" in table
        assert "F1" in table

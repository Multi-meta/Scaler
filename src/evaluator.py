"""
evaluator.py
------------
Precision, Recall, F1, and Accuracy evaluation for PII detection.

Ground truth format
-------------------
``data/evaluation/ground_truth.json`` must be a JSON array of objects:

    [
      {"text": "Rashi Patil", "entity_type": "FULL_NAME", "start": 100, "end": 111},
      ...
    ]

Prediction format
-----------------
``data/evaluation/predictions.json`` is produced automatically by the
pipeline and has the same schema (plus ``replacement``, ``confidence``, etc.).

Matching strategy
-----------------
Entity matching for span detection tasks is non-trivial.  We use **exact
span matching** as the primary metric and also report **partial overlap
matching** as a secondary metric.

Exact match: a prediction is a True Positive (TP) iff there exists a
ground-truth entry with the SAME entity_type, SAME start, AND SAME end.

Overlap match: a prediction is a TP iff it overlaps with a ground-truth
entry of the SAME entity_type (at least one character shared).

We report both because:
* Exact match is strict and penalises boundary errors (useful for strict
  evaluation).
* Overlap match is more lenient and better reflects practical utility
  (a near-miss that captures the core PII is still useful).

Accuracy definition
-------------------
Standard classification accuracy (TP + TN) / (TP + TN + FP + FN) is
ill-defined for span detection because:
* TN (correctly not flagging something) is enormous and not enumerable.
* Reporting (TP + TN) / total would artificially inflate accuracy.

We instead report:
  Entity-level accuracy = TP / (TP + FP + FN)
  (also called Jaccard index / IoU at entity level)

This is honest and appropriate for NER-style tasks.  We also report
Precision, Recall, and F1 which are more standard.

See the evaluation_report.md for actual numbers from a real run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from src.models import GroundTruthEntry, PIIEntity, PIIType
from src.utils import get_logger

logger = get_logger(__name__)


# --------------------------------------------------------------------------- #
# Data structures                                                               #
# --------------------------------------------------------------------------- #

@dataclass
class TypeMetrics:
    entity_type: str
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) > 0 else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) > 0 else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0

    @property
    def entity_accuracy(self) -> float:
        """Jaccard / IoU at entity level."""
        denom = self.tp + self.fp + self.fn
        return self.tp / denom if denom > 0 else 0.0

    def to_dict(self) -> dict:
        return {
            "entity_type": self.entity_type,
            "TP": self.tp,
            "FP": self.fp,
            "FN": self.fn,
            "Precision": round(self.precision, 4),
            "Recall": round(self.recall, 4),
            "F1": round(self.f1, 4),
            "EntityAccuracy": round(self.entity_accuracy, 4),
        }


@dataclass
class EvaluationReport:
    per_type: Dict[str, TypeMetrics] = field(default_factory=dict)
    match_mode: str = "exact"  # "exact" or "overlap"

    @property
    def overall_tp(self) -> int:
        return sum(m.tp for m in self.per_type.values())

    @property
    def overall_fp(self) -> int:
        return sum(m.fp for m in self.per_type.values())

    @property
    def overall_fn(self) -> int:
        return sum(m.fn for m in self.per_type.values())

    @property
    def overall_precision(self) -> float:
        d = self.overall_tp + self.overall_fp
        return self.overall_tp / d if d > 0 else 0.0

    @property
    def overall_recall(self) -> float:
        d = self.overall_tp + self.overall_fn
        return self.overall_tp / d if d > 0 else 0.0

    @property
    def overall_f1(self) -> float:
        p, r = self.overall_precision, self.overall_recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0

    @property
    def overall_entity_accuracy(self) -> float:
        denom = self.overall_tp + self.overall_fp + self.overall_fn
        return self.overall_tp / denom if denom > 0 else 0.0

    def to_dict(self) -> dict:
        return {
            "match_mode": self.match_mode,
            "per_type": {k: v.to_dict() for k, v in self.per_type.items()},
            "overall": {
                "TP": self.overall_tp,
                "FP": self.overall_fp,
                "FN": self.overall_fn,
                "Precision": round(self.overall_precision, 4),
                "Recall": round(self.overall_recall, 4),
                "F1": round(self.overall_f1, 4),
                "EntityAccuracy": round(self.overall_entity_accuracy, 4),
            },
        }


# --------------------------------------------------------------------------- #
# Evaluator                                                                     #
# --------------------------------------------------------------------------- #

class Evaluator:
    """
    Evaluate PII detection against ground truth annotations.

    Parameters
    ----------
    match_mode:
        ``"exact"`` — TP requires identical (type, start, end).
        ``"overlap"`` — TP requires same type and at least one overlapping
                        character.
    """

    def __init__(self, match_mode: str = "exact") -> None:
        assert match_mode in ("exact", "overlap"), \
            "match_mode must be 'exact' or 'overlap'"
        self.match_mode = match_mode

    def evaluate(
        self,
        ground_truth: List[GroundTruthEntry],
        predictions: List[PIIEntity],
    ) -> EvaluationReport:
        """
        Compute precision, recall, F1, and entity-accuracy for each PII type
        and overall.

        Parameters
        ----------
        ground_truth:
            Manually annotated ground truth entries.
        predictions:
            System-generated PIIEntity detections.

        Returns
        -------
        EvaluationReport
        """
        # Collect all PII types present in either set
        all_types: Set[str] = set()
        for gt in ground_truth:
            all_types.add(gt.entity_type)
        for pred in predictions:
            all_types.add(pred.entity_type.value)

        report = EvaluationReport(match_mode=self.match_mode)
        for entity_type in all_types:
            gt_for_type = [g for g in ground_truth if g.entity_type == entity_type]
            pred_for_type = [p for p in predictions if p.entity_type.value == entity_type]
            metrics = self._compute_metrics(entity_type, gt_for_type, pred_for_type)
            report.per_type[entity_type] = metrics

        logger.info(
            "Evaluation (%s match): P=%.3f R=%.3f F1=%.3f Acc=%.3f",
            self.match_mode,
            report.overall_precision,
            report.overall_recall,
            report.overall_f1,
            report.overall_entity_accuracy,
        )
        return report

    def _compute_metrics(
        self,
        entity_type: str,
        gt_list: List[GroundTruthEntry],
        pred_list: List[PIIEntity],
    ) -> TypeMetrics:
        metrics = TypeMetrics(entity_type=entity_type)

        matched_gt: Set[int] = set()    # indices into gt_list
        matched_pred: Set[int] = set()  # indices into pred_list

        for gi, gt in enumerate(gt_list):
            for pi, pred in enumerate(pred_list):
                if pi in matched_pred:
                    continue
                if self._is_match(gt, pred):
                    metrics.tp += 1
                    matched_gt.add(gi)
                    matched_pred.add(pi)
                    break

        # FN: ground truth not matched by any prediction
        metrics.fn = len(gt_list) - len(matched_gt)
        # FP: predictions not matched by any ground truth
        metrics.fp = len(pred_list) - len(matched_pred)

        return metrics

    def _is_match(self, gt: GroundTruthEntry, pred: PIIEntity) -> bool:
        """Return True if *pred* matches *gt* under the configured match mode."""
        if gt.entity_type != pred.entity_type.value:
            return False
        if self.match_mode == "exact":
            return gt.start == pred.start and gt.end == pred.end
        else:  # overlap
            return gt.start < pred.end and pred.start < gt.end

    # ----------------------------------------------------------------------- #
    # I/O helpers                                                               #
    # ----------------------------------------------------------------------- #

    @staticmethod
    def load_ground_truth(path: Path) -> List[GroundTruthEntry]:
        """Load ground truth from a JSON file."""
        if not path.exists():
            raise FileNotFoundError(
                f"Ground truth file not found: {path}\n"
                "Create it with manually reviewed annotations."
            )
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        entries = [GroundTruthEntry.from_dict(d) for d in data]
        logger.info("Loaded %d ground truth entries from '%s'.", len(entries), path)
        return entries

    @staticmethod
    def load_predictions(path: Path) -> List[PIIEntity]:
        """Load system predictions from a JSON file."""
        if not path.exists():
            raise FileNotFoundError(f"Predictions file not found: {path}")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        entities = [PIIEntity.from_dict(d) for d in data]
        logger.info("Loaded %d predictions from '%s'.", len(entities), path)
        return entities

    def save_report_json(self, report: EvaluationReport, path: Path) -> None:
        """Write evaluation report to JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(report.to_dict(), fh, indent=2)
        logger.info("Evaluation report saved to '%s'.", path)

    def render_markdown_table(self, report: EvaluationReport) -> str:
        """Render the per-type metrics as a Markdown table."""
        lines = [
            "| PII Type | TP | FP | FN | Precision | Recall | F1 | Entity Accuracy |",
            "|----------|----|----|----|-----------:|-------:|---:|----------------:|",
        ]
        for entity_type, m in sorted(report.per_type.items()):
            lines.append(
                f"| {entity_type:<20} | {m.tp:>4} | {m.fp:>4} | {m.fn:>4} "
                f"| {m.precision:>9.3f} | {m.recall:>6.3f} | {m.f1:>4.3f} "
                f"| {m.entity_accuracy:>15.3f} |"
            )
        lines.append("")
        lines.append(
            f"**Overall** — "
            f"TP={report.overall_tp}, FP={report.overall_fp}, FN={report.overall_fn}, "
            f"Precision={report.overall_precision:.3f}, "
            f"Recall={report.overall_recall:.3f}, "
            f"F1={report.overall_f1:.3f}, "
            f"EntityAccuracy={report.overall_entity_accuracy:.3f}"
        )
        return "\n".join(lines)

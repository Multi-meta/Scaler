"""
evaluate_prospectus.py
------------------------
Region-restricted evaluation for the real assignment document.

Why this script exists (rather than reusing `run_evaluation.py` as-is)
------------------------------------------------------------------------
The Red Herring Prospectus is ~47,000 words. Hand-annotating the entire
document was not feasible in the assignment's time budget (see plan.md
Part 2, Phase 3), so `ground_truth_prospectus.json` only covers three
sections that were actually read and verified by hand (~9,000 characters
total, listed in ANNOTATED_REGIONS below).

Naively computing precision by comparing ALL ~1,261 predictions against
this small ground truth set is statistically invalid: any correct
detection outside the three annotated regions has no matching ground-truth
entry and gets counted as a false positive, even though it's very likely
correct. Recall is fine to compute against a sample (it answers "of what's
really in the sample, how much did we catch"), but precision requires
either exhaustive ground truth or restricting the comparison to the
regions that were actually annotated.

This script restricts BOTH predictions and ground truth to the annotated
regions before calling the same Evaluator used elsewhere in the project,
so the reported precision/recall are valid. The full, unrestricted
detection counts (how much PII the tool found across the whole document)
are reported separately as a scale statistic, not a validated accuracy
number.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.evaluator import Evaluator
from src.models import GroundTruthEntry, PIIEntity

# Character ranges in full_text that were actually read and hand-annotated.
# See plan.md Part 2, Phase 3 for how these were selected.
ANNOTATED_REGIONS = [
    (2700, 6500),      # "General Information" cover contact block
    (185400, 188000),  # Registrar / Book Running Lead Manager contact section
    (211547, 220600),  # Promoter Selling Shareholders table + cover page promoter/registrar block
]


def _in_regions(start: int, end: int) -> bool:
    return any(r_start <= start and end <= r_end for r_start, r_end in ANNOTATED_REGIONS)


def main() -> None:
    predictions_path = Path("data/evaluation/predictions_prospectus.json")
    ground_truth_path = Path("data/evaluation/ground_truth_prospectus.json")
    report_path = Path("data/evaluation/evaluation_report_prospectus.json")

    with open(predictions_path, encoding="utf-8") as f:
        all_predictions = [PIIEntity.from_dict(d) for d in json.load(f)]

    with open(ground_truth_path, encoding="utf-8") as f:
        ground_truth = [GroundTruthEntry.from_dict(d) for d in json.load(f)]

    predictions_in_regions = [
        p for p in all_predictions if _in_regions(p.start, p.end)
    ]

    print(f"Full-document predictions: {len(all_predictions)}")
    print(f"Predictions within annotated regions: {len(predictions_in_regions)}")
    print(f"Ground truth entries: {len(ground_truth)}")
    print()

    evaluator = Evaluator(match_mode="overlap")
    report = evaluator.evaluate(ground_truth, predictions_in_regions)

    print(evaluator.render_markdown_table(report))
    evaluator.save_report_json(report, report_path)
    print(f"\nRegion-restricted evaluation report saved to: {report_path}")


if __name__ == "__main__":
    main()

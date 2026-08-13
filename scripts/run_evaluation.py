"""
run_evaluation.py
-----------------
Convenience script to run the full pipeline and evaluation in one step.

Usage:
    python scripts/run_evaluation.py

This will:
1. Run the redaction pipeline on data/input/input.docx
2. Save predictions to data/evaluation/predictions.json
3. Load data/evaluation/ground_truth.json
4. Print evaluation metrics
5. Save evaluation report
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import Config
from src.evaluator import Evaluator
from src.redactor import Redactor


def main():
    root = Path(__file__).parent.parent

    input_path = root / "data" / "input" / "input.docx"
    output_path = root / "data" / "output" / "redacted_output.docx"
    gt_path = root / "data" / "evaluation" / "ground_truth.json"
    pred_path = root / "data" / "evaluation" / "predictions.json"

    # Run pipeline
    print("Running PII redaction pipeline...")
    config = Config(faker_seed=42)
    redactor = Redactor(config=config)
    entities, summary = redactor.redact(input_path, output_path)

    # Export predictions
    redactor.export_entities_json(entities, pred_path)
    print(f"Predictions saved to: {pred_path}")

    # Evaluate
    print("\nRunning evaluation...")
    evaluator = Evaluator(match_mode="overlap")
    ground_truth = evaluator.load_ground_truth(gt_path)
    report = evaluator.evaluate(ground_truth, entities)

    # Print results
    print()
    print(evaluator.render_markdown_table(report))

    # Save JSON report
    report_json = root / "data" / "evaluation" / "evaluation_report.json"
    evaluator.save_report_json(report, report_json)
    print(f"\nJSON report saved to: {report_json}")

    # Write markdown evaluation report
    md_report_path = root / "reports" / "evaluation_report_computed.md"
    md_report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(md_report_path, "w", encoding="utf-8") as fh:
        fh.write("# PII Redaction — Computed Evaluation Results\n\n")
        fh.write(f"*Match mode: {report.match_mode}*\n\n")
        fh.write(evaluator.render_markdown_table(report))
        fh.write("\n")
    print(f"Markdown report saved to: {md_report_path}")

    print("\nDone.")


if __name__ == "__main__":
    main()

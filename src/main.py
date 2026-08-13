"""
main.py
-------
CLI entry point for the PII Redaction Tool.

Usage examples
--------------
# Full redaction
python -m src.main --input data/input/input.docx --output data/output/redacted_output.docx

# Dry run (detect only, no output written)
python -m src.main --input data/input/input.docx --dry-run

# Redact + evaluate
python -m src.main --input data/input/input.docx --evaluate --verbose

# Custom seed and log level
python -m src.main --input data/input/input.docx --seed 123 --log-level DEBUG

# Regex-only (no NER — useful when spaCy model is not installed)
python -m src.main --input data/input/input.docx --no-ner
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.config import Config
from src.evaluator import Evaluator
from src.models import PIIEntity
from src.redactor import Redactor
from src.utils import get_logger, set_global_log_level, ensure_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description="PII Redaction Tool — detect and replace PII in DOCX files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.main --input data/input/input.docx
  python -m src.main --input data/input/input.docx --dry-run
  python -m src.main --input data/input/input.docx --evaluate
  python -m src.main --input data/input/input.docx --seed 99 --no-ner
        """,
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        type=Path,
        help="Path to the input .docx file.",
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=None,
        help="Path for the redacted output .docx. Default: data/output/redacted_output.docx",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic fake-value generation (default: 42).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Detect PII and print counts but do NOT write the redacted document.",
    )
    parser.add_argument(
        "--evaluate",
        action="store_true",
        help=(
            "Run evaluation against data/evaluation/ground_truth.json "
            "and save predictions + report."
        ),
    )
    parser.add_argument(
        "--ground-truth",
        type=Path,
        default=Path("data/evaluation/ground_truth.json"),
        help="Path to ground truth annotations JSON (default: data/evaluation/ground_truth.json).",
    )
    parser.add_argument(
        "--predictions-out",
        type=Path,
        default=Path("data/evaluation/predictions.json"),
        help="Where to write system predictions JSON (default: data/evaluation/predictions.json).",
    )
    parser.add_argument(
        "--no-ner",
        action="store_true",
        help="Disable NER detection (regex only). Useful if spaCy model is not installed.",
    )
    parser.add_argument(
        "--no-validation",
        action="store_true",
        help="Disable post-regex validators (Luhn, phonenumbers, ipaddress). Increases recall.",
    )
    parser.add_argument(
        "--no-ocr",
        action="store_true",
        help="Disable OCR-based image scanning. Useful if Tesseract is not installed.",
    )
    parser.add_argument(
        "--tesseract-cmd",
        type=str,
        default=None,
        help="Explicit path to the Tesseract binary, if not auto-detected.",
    )
    parser.add_argument(
        "--ocr-languages",
        default="eng",
        help=(
            "Tesseract language codes for image OCR (default: eng). Use e.g. "
            "'hin+eng' for bilingual Indian ID documents — required for "
            "--image-redaction selective on such cards."
        ),
    )
    parser.add_argument(
        "--image-redaction",
        default="blackout",
        choices=["blackout", "selective"],
        help=(
            "How to redact images containing PII. 'blackout' (default) "
            "replaces the whole image with a labelled placeholder and cannot "
            "leak. 'selective' keeps the document visible and covers only "
            "detected PII regions — best-effort, NOT leak-proof, and requires "
            "human review of the output."
        ),
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity (default: INFO).",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Shorthand for --log-level DEBUG.",
    )
    parser.add_argument(
        "--match-mode",
        default="overlap",
        choices=["exact", "overlap"],
        help="Evaluation matching strategy: 'exact' or 'overlap' (default: overlap).",
    )
    return parser


def print_summary(entities: list, dry_run: bool = False) -> None:
    """Print a user-friendly, PII-safe summary to stdout."""
    from src.utils import count_by_type

    counts = count_by_type(entities)
    total = sum(counts.values())

    print()
    print("=" * 50)
    print("  PII Redaction", "Detection Summary" if dry_run else "Completed")
    print("=" * 50)

    if not counts:
        print("  No PII entities detected.")
    else:
        print(f"  {'PII Type':<20} {'Count':>7}")
        print(f"  {'-'*20} {'-'*7}")
        for ptype, cnt in sorted(counts.items()):
            print(f"  {ptype:<20} {cnt:>7}")
        print(f"  {'-'*20} {'-'*7}")
        print(f"  {'TOTAL':<20} {total:>7}")

    print("=" * 50)
    if dry_run:
        print("  [DRY RUN] No output file was written.")
    print()


def run_evaluation(
    entities: list,
    ground_truth_path: Path,
    predictions_out: Path,
    match_mode: str,
    redactor: "Redactor",
) -> None:
    """Run evaluation and print results."""
    print("\n--- Running Evaluation ---")

    # Export predictions
    redactor.export_entities_json(entities, predictions_out)
    print(f"Predictions written to: {predictions_out}")

    # Load ground truth
    evaluator = Evaluator(match_mode=match_mode)
    try:
        ground_truth = evaluator.load_ground_truth(ground_truth_path)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}")
        print("Skipping evaluation.")
        return

    # Evaluate
    report = evaluator.evaluate(ground_truth, entities)

    # Print table
    print()
    print(evaluator.render_markdown_table(report))

    # Save JSON report
    report_path = Path("data/evaluation/evaluation_report.json")
    evaluator.save_report_json(report, report_path)
    print(f"\nEvaluation report JSON saved to: {report_path}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Configure logging
    log_level = "DEBUG" if args.verbose else args.log_level
    set_global_log_level(log_level)
    logger = get_logger(__name__, level=log_level)

    print()
    print("=" * 46)
    print("   PII Redaction Tool  v1.0.0")
    print("=" * 46)
    print(f"  Input  : {args.input}")
    if not args.dry_run:
        out = args.output or Path("data/output/redacted_output.docx")
        print(f"  Output : {out}")
    print(f"  Seed   : {args.seed}")
    print(f"  NER    : {'disabled' if args.no_ner else 'enabled'}")
    print(f"  Mode   : {'DRY RUN' if args.dry_run else 'REDACT'}")
    print()

    # Build config
    output_dir = (args.output.parent if args.output else Path("data/output"))
    config = Config(
        faker_seed=args.seed,
        enable_ner=not args.no_ner,
        enable_regex=True,
        enable_validation=not args.no_validation,
        enable_ocr=not args.no_ocr,
        tesseract_cmd=args.tesseract_cmd,
        ocr_languages=args.ocr_languages,
        image_redaction_mode=args.image_redaction,
        dry_run=args.dry_run,
        verbose=args.verbose,
        log_level=log_level,
        output_dir=output_dir,
    )

    # Run pipeline
    redactor = Redactor(config=config)
    try:
        entities, summary = redactor.redact(
            input_path=args.input,
            output_path=args.output,
        )
    except FileNotFoundError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        return 1

    # Print summary
    print_summary(entities, dry_run=args.dry_run)

    if not args.dry_run and args.output:
        print(f"  Redacted document: {args.output}")
    elif not args.dry_run:
        print(f"  Redacted document: {output_dir / 'redacted_output.docx'}")

    # Optional evaluation
    if args.evaluate:
        run_evaluation(
            entities=entities,
            ground_truth_path=args.ground_truth,
            predictions_out=args.predictions_out,
            match_mode=args.match_mode,
            redactor=redactor,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())

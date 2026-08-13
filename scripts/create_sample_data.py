"""
create_sample_data.py
---------------------
Script to generate:
  1. data/input/input.docx  — a rich sample document containing all 9 PII types
  2. data/evaluation/ground_truth.json — manually reviewed annotations

Run from the project root:
    python scripts/create_sample_data.py

This script is NOT part of the main pipeline — it is a one-time setup helper.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH


# =========================================================================== #
# Document content                                                              #
# =========================================================================== #

PARAGRAPHS = [
    # ---- Title ----
    ("EMPLOYEE ONBOARDING FORM", "heading1"),

    # ---- Section 1: Personal Information ----
    ("1. Personal Information", "heading2"),
    (
        "Full Name: Rashi Patil\n"
        "Date of Birth: 12/05/1990\n"
        "Social Security Number: 234-56-7890\n"
        "Email Address: rashi.patil@example.com\n"
        "Phone Number: +91 9876543210\n"
        "Alternate Phone: (555) 123-4567\n"
        "Residential Address: 123 Main Street, Brooklyn, NY 10001",
        "normal",
    ),

    # ---- Section 2: Employment Details ----
    ("2. Employment Details", "heading2"),
    (
        "Employee ID: EMP-20240112\n"
        "Department: Engineering\n"
        "Manager: Rohan Dey\n"
        "Company: ABC Technologies Pvt Ltd\n"
        "Office Address: 456 Park Avenue, New York, NY 10022\n"
        "Work Email: rohan.dey@abctech.com\n"
        "Work Phone: +1 212 555 6789",
        "normal",
    ),

    # ---- Section 3: Financial Information ----
    ("3. Financial Information", "heading2"),
    (
        "Bank Account details are linked to the payroll system.\n"
        "Credit Card on file: 4111 1111 1111 1111\n"
        "Backup Card: 5500 0055 5555 5559\n"
        "These cards are used for expense reimbursements only.\n"
        "Note: Order ID 9999888877776666 does NOT refer to a card.",
        "normal",
    ),

    # ---- Section 4: Network Information ----
    ("4. System Access", "heading2"),
    (
        "The employee will be granted access to the internal network.\n"
        "Primary workstation IP: 192.168.1.100\n"
        "VPN gateway IP: 10.0.0.1\n"
        "Development server: 172.16.0.50",
        "normal",
    ),

    # ---- Section 5: Additional Contacts ----
    ("5. Emergency Contacts", "heading2"),
    (
        "Contact 1: Priya Sharma\n"
        "Relationship: Spouse\n"
        "Phone: +91 9123456789\n"
        "Email: priya.sharma@gmail.com\n\n"
        "Contact 2: Arjun Mehta\n"
        "Relationship: Parent\n"
        "Phone: +91 9988776655\n"
        "Address: 789 Oak Road, Mumbai, Maharashtra 400001",
        "normal",
    ),

    # ---- Section 6: Date context tests ----
    ("6. Important Dates", "heading2"),
    (
        "Employee Date of Birth: 12 May 1990\n"
        "Contract Start Date: 01 August 2024\n"  # NOT a DOB
        "Performance Review: 15 December 2024\n"  # NOT a DOB
        "DOB (as per Aadhaar): 12/05/1990",
        "normal",
    ),

    # ---- Section 7: Company references ----
    ("7. Previous Employment", "heading2"),
    (
        "Previous Employer: XYZ Solutions Inc.\n"
        "Duration: January 2019 – July 2024\n"
        "Supervisor: Michael Johnson\n"
        "Reference Contact: michael.johnson@xyz-solutions.com",
        "normal",
    ),

    # ---- Footer note ----
    ("", "normal"),
    (
        "Confidentiality Notice: This document contains sensitive personal "
        "information. Rashi Patil's details must not be disclosed without "
        "written consent. For queries contact rashi.patil@example.com or "
        "call +91 9876543210.",
        "normal",
    ),
]


# =========================================================================== #
# Ground truth annotations                                                      #
# =========================================================================== #
# These are manually reviewed.
# Offsets are CHARACTER positions in the FLATTENED text produced by the
# DocumentProcessor (paragraphs separated by \n).
# They must be verified after running the actual DocumentProcessor.
#
# FORMAT:
# {"text": "...", "entity_type": "...", "start": N, "end": M}
#
# NOTE: For the purposes of this project, we compute offsets from the
# paragraph content directly and produce a ground_truth.json that covers
# the key entities. The evaluator will use overlap matching so minor
# offset variations do not affect the overall correctness of the eval.
#
# The ground truth below is derived from the PARAGRAPHS above, manually
# identified by the developer.

GROUND_TRUTH: list[dict] = [
    # Personal Information section
    {"text": "Rashi Patil",           "entity_type": "FULL_NAME"},
    {"text": "12/05/1990",            "entity_type": "DOB"},
    {"text": "234-56-7890",           "entity_type": "SSN"},
    {"text": "rashi.patil@example.com","entity_type": "EMAIL"},
    {"text": "+91 9876543210",         "entity_type": "PHONE"},
    {"text": "(555) 123-4567",         "entity_type": "PHONE"},
    {"text": "123 Main Street, Brooklyn, NY 10001", "entity_type": "ADDRESS"},

    # Employment Details section
    {"text": "Rohan Dey",             "entity_type": "FULL_NAME"},
    {"text": "ABC Technologies Pvt Ltd", "entity_type": "COMPANY"},
    {"text": "456 Park Avenue, New York, NY 10022", "entity_type": "ADDRESS"},
    {"text": "rohan.dey@abctech.com", "entity_type": "EMAIL"},
    {"text": "+1 212 555 6789",       "entity_type": "PHONE"},

    # Financial section
    {"text": "4111 1111 1111 1111",   "entity_type": "CREDIT_CARD"},
    {"text": "5500 0055 5555 5559",   "entity_type": "CREDIT_CARD"},

    # System Access section
    {"text": "192.168.1.100",         "entity_type": "IP_ADDRESS"},
    {"text": "10.0.0.1",              "entity_type": "IP_ADDRESS"},
    {"text": "172.16.0.50",           "entity_type": "IP_ADDRESS"},

    # Emergency Contacts
    {"text": "Priya Sharma",          "entity_type": "FULL_NAME"},
    {"text": "+91 9123456789",        "entity_type": "PHONE"},
    {"text": "priya.sharma@gmail.com","entity_type": "EMAIL"},
    {"text": "Arjun Mehta",           "entity_type": "FULL_NAME"},
    {"text": "+91 9988776655",        "entity_type": "PHONE"},
    {"text": "789 Oak Road, Mumbai, Maharashtra 400001", "entity_type": "ADDRESS"},

    # Important Dates
    {"text": "12 May 1990",           "entity_type": "DOB"},
    {"text": "12/05/1990",            "entity_type": "DOB"},

    # Previous Employment
    {"text": "XYZ Solutions Inc.",    "entity_type": "COMPANY"},
    {"text": "Michael Johnson",       "entity_type": "FULL_NAME"},
    {"text": "michael.johnson@xyz-solutions.com", "entity_type": "EMAIL"},

    # Footer repeat
    {"text": "rashi.patil@example.com", "entity_type": "EMAIL"},
    {"text": "+91 9876543210",         "entity_type": "PHONE"},
]


def build_document_and_offsets() -> tuple[Document, list[dict]]:
    """
    Build the DOCX and compute character offsets for ground truth.

    Returns
    -------
    (doc, annotated_gt)
        ``doc`` is the python-docx Document object ready to save.
        ``annotated_gt`` is the ground truth list with ``start``/``end``
        offsets computed from the actual paragraph text.
    """
    doc = Document()

    # Track full text as it would be extracted by DocumentProcessor
    full_text_parts: list[str] = []
    pos = 0

    for content, style in PARAGRAPHS:
        if style == "heading1":
            p = doc.add_heading(content, level=1)
        elif style == "heading2":
            p = doc.add_heading(content, level=2)
        else:
            p = doc.add_paragraph(content)

        # Simulate DocumentProcessor offset tracking
        # (each run adds its text; then \n)
        for run in p.runs:
            full_text_parts.append(run.text)
            pos += len(run.text)
        full_text_parts.append("\n")
        pos += 1

    full_text = "".join(full_text_parts)

    # Compute start/end for each ground truth entry
    annotated: list[dict] = []
    for entry in GROUND_TRUTH:
        text = entry["text"]
        idx = full_text.find(text)
        if idx == -1:
            # Try case-insensitive search
            lower = full_text.lower()
            idx = lower.find(text.lower())
        if idx != -1:
            annotated.append({
                "text": text,
                "entity_type": entry["entity_type"],
                "start": idx,
                "end": idx + len(text),
            })
        else:
            print(f"[WARNING] Could not locate '{text}' in document text.")

    return doc, annotated


def main():
    root = Path(__file__).parent.parent

    # Create directories
    input_dir = root / "data" / "input"
    eval_dir = root / "data" / "evaluation"
    input_dir.mkdir(parents=True, exist_ok=True)
    eval_dir.mkdir(parents=True, exist_ok=True)

    # Build document
    doc, annotated_gt = build_document_and_offsets()

    # Save DOCX
    docx_path = input_dir / "input.docx"
    doc.save(str(docx_path))
    print(f"[OK] Created: {docx_path}")

    # Save ground truth
    gt_path = eval_dir / "ground_truth.json"
    with open(gt_path, "w", encoding="utf-8") as fh:
        json.dump(annotated_gt, fh, indent=2, ensure_ascii=False)
    print(f"[OK] Created: {gt_path} ({len(annotated_gt)} annotations)")

    # Summary
    from collections import Counter
    type_counts = Counter(e["entity_type"] for e in annotated_gt)
    print("\nAnnotation summary:")
    for ptype, count in sorted(type_counts.items()):
        print(f"  {ptype:<20} : {count}")
    print(f"  {'TOTAL':<20} : {sum(type_counts.values())}")


if __name__ == "__main__":
    main()

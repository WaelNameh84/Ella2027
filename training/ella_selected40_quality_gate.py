#!/usr/bin/env python3
"""ELLA Selected-40 dataset quality gate.

Merges the committed draft captions into the Kaggle annotation CSV and adds
conservative review labels. It never deletes clips, approves rights, or starts
training. Contact-sheet captions are drafts; motion must be verified by video.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

TEXT_TERMS = (
    "book page", "printed text", "printed story", "illustrated page",
    "page filled with", "title card", "story page", "paragraphs of text",
)
STATIC_OR_SCENIC_TERMS = (
    "mountain range", "mountain landscape", "mountain valley",
    "snow-covered mountain", "icy mountain", "waterfall", "fruit hangs",
    "forest canopy", "stone alley", "historic european buildings",
)

def classify(caption: str) -> tuple[str, str, str]:
    text = caption.lower()
    if any(term in text for term in TEXT_TERMS):
        return (
            "text_or_title",
            "exclude_pending_manual_review",
            "Likely text/page/title imagery; do not use for motion training until reviewed.",
        )
    if any(term in text for term in STATIC_OR_SCENIC_TERMS):
        return (
            "scenic_or_static_possible",
            "visual_motion_review_required",
            "Inspect the full clip for meaningful subject or camera motion.",
        )
    return (
        "character_or_action_candidate",
        "visual_motion_review_required",
        "Candidate only; verify actual motion, temporal consistency, and caption accuracy.",
    )

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", default="/kaggle/working/approved-media/ella_dataset_v1")
    parser.add_argument("--repo-dir", default="/kaggle/working/ella-engine-source")
    args = parser.parse_args()

    dataset = Path(args.dataset_dir)
    repo = Path(args.repo_dir)
    annotation = dataset / "annotations/ella_selected40_annotation_template.csv"
    captions_file = repo / "training/data/ella_selected40_captions.csv"

    if not annotation.is_file():
        raise FileNotFoundError(f"Annotation CSV not found: {annotation}")
    if not captions_file.is_file():
        raise FileNotFoundError(
            f"Committed captions not found: {captions_file}. "
            "Update the repository checkout on the existing Kaggle session; no media download is needed."
        )

    with captions_file.open(encoding="utf-8-sig", newline="") as f:
        caption_rows = list(csv.DictReader(f))
    captions = {row["clip_id"]: row["caption_en"] for row in caption_rows}
    if len(captions) != 40 or any(not value.strip() for value in captions.values()):
        raise ValueError(f"Expected 40 non-empty draft captions; got {len(captions)}")

    with annotation.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        fields = list(rows[0].keys()) if rows else []

    if len(rows) != 40:
        raise ValueError(f"Expected 40 annotation rows; got {len(rows)}")

    for field in ("caption_en", "content_class", "motion_review_status", "quality_gate_note"):
        if field not in fields:
            fields.append(field)

    missing = []
    summary = {}
    for row in rows:
        clip_id = row.get("clip_id", "")
        caption = captions.get(clip_id)
        if not caption:
            missing.append(clip_id)
            continue
        row["caption_en"] = caption
        category, status, note = classify(caption)
        row["content_class"] = category
        row["motion_review_status"] = status
        row["quality_gate_note"] = note
        summary[status] = summary.get(status, 0) + 1

    if missing:
        raise ValueError(f"Missing captions for clips: {missing}")

    out = dataset / "annotations/ella_selected40_quality_review.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    report = {
        "dataset": "ELLA_SELECTED40",
        "clips": len(rows),
        "captions_source": "GitHub committed draft captions",
        "classification_is_heuristic": True,
        "motion_verified_from_full_video": False,
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "status_counts": summary,
        "review_csv": str(out),
        "next_step": "Review full clips and verify source attribution and training permissions before building a training manifest."
    }
    report_path = dataset / "annotations/ella_selected40_quality_gate_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nReview CSV: {out}")
    print(f"Report: {report_path}")

if __name__ == "__main__":
    main()

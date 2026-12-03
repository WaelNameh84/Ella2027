#!/usr/bin/env python3
"""Build a rights/attribution audit for the 12 highest-priority ELLA_SELECTED40 clips.

This is an audit-preparation tool only. It never grants permission, changes licenses,
or approves training. Missing source URLs and license evidence remain explicitly pending.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

DEFAULT_ROOT = Path("/kaggle/working/approved-media/ella_dataset_v1")
TOP_N = 12

def read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset-dir", type=Path, default=DEFAULT_ROOT)
    args = ap.parse_args()
    root = args.dataset_dir
    ann_dir = root / "annotations"
    manifest_path = root / "manifest.json"
    triage_path = ann_dir / "ella_selected40_auto_triage.csv"
    annotation_path = ann_dir / "ella_selected40_annotation_template.csv"
    for p in (manifest_path, triage_path, annotation_path):
        if not p.is_file():
            raise FileNotFoundError(f"Required input missing: {p}")

    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_rows = manifest_data.get("manifest", [])
    by_id = {}
    for item in manifest_rows:
        clip_id = item.get("clip_id") or Path(item.get("file", "")).name
        by_id[clip_id] = item

    triage = read_csv(triage_path)
    annotations = {r["clip_id"]: r for r in read_csv(annotation_path)}
    selected = triage[:TOP_N]
    out_rows = []
    source_groups = defaultdict(list)

    for rank, t in enumerate(selected, 1):
        clip_id = t["clip_id"]
        m = by_id.get(clip_id, {})
        a = annotations.get(clip_id, {})
        source_file = t.get("source_file") or a.get("source_file") or m.get("source_file") or "UNKNOWN"
        source_url = (a.get("source_url") or m.get("source_url") or m.get("url") or "").strip()
        license_name = (a.get("license") or m.get("license") or "").strip()
        # A license label alone is not proof of the exact source's license or attribution.
        evidence_status = "source_url_and_license_evidence_missing"
        if source_url and license_name:
            evidence_status = "source_url_and_license_need_independent_verification"
        row = {
            "priority_rank": rank,
            "clip_id": clip_id,
            "source_file": source_file,
            "caption_en_draft": t.get("caption_en", ""),
            "auto_category": t.get("auto_category", ""),
            "priority_score_not_quality_score": t.get("priority_score_not_quality_score", ""),
            "source_url": source_url,
            "license_label_unverified": license_name,
            "creator_attribution": (a.get("creator_attribution") or m.get("creator") or "").strip(),
            "license_evidence_url": (a.get("license_evidence_url") or "").strip(),
            "permission_for_training": "false",
            "rights_review": "pending",
            "visual_review": "pending",
            "training_approval": "false",
            "evidence_status": evidence_status,
        }
        out_rows.append(row)
        source_groups[source_file].append(clip_id)

    out_csv = ann_dir / "ella_top12_rights_audit.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)

    source_rows = []
    for source, clip_ids in sorted(source_groups.items()):
        source_rows.append({
            "source_file": source,
            "selected_clip_ids": ";".join(clip_ids),
            "source_url": "",
            "creator_or_rightsholder": "",
            "exact_license_and_version": "",
            "license_evidence_url": "",
            "attribution_text_required": "",
            "commercial_use_allowed": "unknown",
            "derivatives_allowed": "unknown",
            "model_training_permission": "unknown",
            "rights_review": "pending",
        })
    source_csv = ann_dir / "ella_top12_source_rights_checklist.csv"
    with source_csv.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(source_rows[0].keys()))
        w.writeheader()
        w.writerows(source_rows)

    report = {
        "dataset": "ELLA_SELECTED40_TOP12",
        "selected_clips": len(out_rows),
        "independent_sources_to_clear": len(source_rows),
        "clip_audit_csv": str(out_csv),
        "source_checklist_csv": str(source_csv),
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "important": "Top-12 are ranked candidates only. Do not train or redistribute until exact source, creator, license version, attribution requirements, and permission for model training are independently verified.",
    }
    report_path = ann_dir / "ella_top12_rights_audit_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\nSOURCE CHECKLIST:")
    for r in source_rows:
        print(f"- {r['source_file']}: {r['selected_clip_ids']}")
    print(f"\nCLIP AUDIT: {out_csv}")
    print(f"SOURCE CHECKLIST CSV: {source_csv}")
    print(f"REPORT: {report_path}")

if __name__ == "__main__":
    main()

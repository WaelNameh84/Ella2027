#!/usr/bin/env python3
"""Ella Trainer Kit: rights-aware dataset audit and specialist training-pack planner.

This tool does not download weights, train a base model, or contact any service.
It prepares reproducible, leakage-aware manifests and per-specialist job specs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

PROFILES = {
    "character": {
        "goal": "identity preservation across views, expressions, outfits and shots",
        "required": ["caption", "character_id", "source", "license", "permission_for_training"],
        "recommended_tags": ["face", "hair", "clothing", "age_appearance", "distinctive_features", "camera_view"],
        "evaluation": ["identity_similarity", "face_drift", "outfit_drift", "cross_shot_consistency"],
    },
    "motion": {
        "goal": "natural temporal motion, body mechanics and object interaction",
        "required": ["caption", "action", "source", "license", "permission_for_training"],
        "recommended_tags": ["action", "motion_direction", "pace", "contact_event", "camera_motion", "temporal_phases"],
        "evaluation": ["motion_smoothness", "anatomy_stability", "object_contact", "temporal_coherence"],
    },
    "cinematic": {
        "goal": "cinematography, lighting, composition, lens language and color",
        "required": ["caption", "shot_type", "lighting", "camera_motion", "source", "license", "permission_for_training"],
        "recommended_tags": ["shot_type", "lens", "camera_angle", "camera_motion", "lighting", "color_grade", "composition"],
        "evaluation": ["composition", "lighting_consistency", "camera_intent", "visual_coherence"],
    },
}

def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON at {path}:{line_no}: {exc}") from exc
        if not isinstance(row, dict):
            raise SystemExit(f"Expected an object at {path}:{line_no}")
        row["_line"] = line_no
        rows.append(row)
    return rows

def audit(rows: list[dict[str, Any]], profile: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    required = PROFILES[profile]["required"]
    ready, rejected = [], []
    for row in rows:
        reasons = []
        p = Path(str(row.get("video_path", ""))).expanduser()
        if not p.is_file():
            reasons.append("video_file_missing")
        if row.get("permission_for_training") is not True:
            reasons.append("training_permission_not_true")
        for key in required:
            if key == "permission_for_training":
                continue
            if row.get(key) in (None, "", []):
                reasons.append(f"missing_{key}")
        if row.get("review_status") not in ("approved", "human_reviewed", "verified"):
            reasons.append("human_review_not_approved")
        item = {k: v for k, v in row.items() if k != "_line"}
        item["audit_line"] = row.get("_line")
        if reasons:
            item["rejection_reasons"] = reasons
            rejected.append(item)
        else:
            ready.append(item)
    return ready, rejected

def split_groups(rows: list[dict[str, Any]], seed: int) -> dict[str, list[dict[str, Any]]]:
    # Keep frames/clips from the same source sequence in one split to reduce leakage.
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = str(row.get("sequence_id") or row.get("source_asset_id") or row.get("group_id") or row["video_path"])
        groups.setdefault(key, []).append(row)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    if len(keys) < 3:
        raise SystemExit("Need at least 3 independent sequence/source groups for train/validation/test. Add reviewed data; do not split near-duplicate frames randomly.")
    n = len(keys)
    n_test = max(1, round(n * 0.10))
    n_val = max(1, round(n * 0.10))
    if n_test + n_val >= n:
        n_test, n_val = 1, 1
    test_keys = set(keys[:n_test])
    val_keys = set(keys[n_test:n_test+n_val])
    result = {"train": [], "validation": [], "test": []}
    for key, items in groups.items():
        name = "test" if key in test_keys else "validation" if key in val_keys else "train"
        result[name].extend(items)
    return result

def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, default=Path("ella_training_pack"))
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--profiles", nargs="+", choices=sorted(PROFILES), default=list(PROFILES))
    args = ap.parse_args()

    rows = read_jsonl(args.manifest)
    if not rows:
        raise SystemExit("Manifest is empty.")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "tool": "ella-trainer-kit",
        "version": "1.0.0",
        "manifest": str(args.manifest.resolve()),
        "seed": args.seed,
        "input_rows": len(rows),
        "profiles": {},
        "training_executed": False,
        "weights_downloaded": False,
        "note": "This creates reviewed data packs and training specifications only. Actual LoRA training remains locked until a legally cleared, T4-benchmarked base checkpoint and its exact trainer backend are approved.",
    }
    for profile in args.profiles:
        ready, rejected = audit(rows, profile)
        profile_dir = args.output_dir / profile
        profile_dir.mkdir(parents=True, exist_ok=True)
        write_jsonl(profile_dir / "rejected.jsonl", rejected)
        info = {
            "profile": profile,
            "goal": PROFILES[profile]["goal"],
            "required_annotations": PROFILES[profile]["required"],
            "recommended_annotations": PROFILES[profile]["recommended_tags"],
            "evaluation_metrics": PROFILES[profile]["evaluation"],
            "approved_rows": len(ready),
            "rejected_rows": len(rejected),
            "split_counts": {},
            "training_config": {
                "method": "LoRA",
                "base_model_id": None,
                "base_model_revision": None,
                "rank": 4,
                "alpha": 8,
                "precision": "fp16",
                "gradient_checkpointing": True,
                "max_train_steps": 500,
                "learning_rate": 0.0001,
                "micro_batch_size": 1,
                "gradient_accumulation_steps": 4,
                "resolution_policy": "must be selected from measured T4 VRAM before training",
                "enabled": False,
            },
        }
        if ready:
            splits = split_groups(ready, args.seed)
            for split, items in splits.items():
                write_jsonl(profile_dir / f"{split}.jsonl", items)
                info["split_counts"][split] = len(items)
        else:
            info["warning"] = "No rows passed the rights, metadata and human-review gates."
        (profile_dir / "training_spec.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        summary["profiles"][profile] = info
    summary["input_sha256"] = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    (args.output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

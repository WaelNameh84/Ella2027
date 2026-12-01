#!/usr/bin/env python3
"""Create a rights-aware annotation manifest for Ella video training data.

This utility never uploads files and never assumes that discovered videos are
licensed for training. Every row must be reviewed and completed by a human.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True, help="Folder containing candidate videos")
    parser.add_argument("--output", default="ella_training_manifest.jsonl")
    args = parser.parse_args()

    root = Path(args.input_dir).expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"Input directory does not exist: {root}")

    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS)
    if not files:
        raise SystemExit(f"No supported videos found under: {root}")

    out = Path(args.output).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for path in files:
            row = {
                "video_path": str(path),
                "caption": "",
                "character_id": None,
                "camera_motion": None,
                "shot_type": None,
                "lighting": None,
                "action": None,
                "source": None,
                "license": None,
                "permission_for_training": False,
                "split": "unassigned",
                "review_status": "needs_human_review",
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"Found {len(files)} videos")
    print(f"Manifest: {out.resolve()}")
    print("IMPORTANT: No row is training-ready until source, license, permission, caption, and split are reviewed.")


if __name__ == "__main__":
    main()

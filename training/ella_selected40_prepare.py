#!/usr/bin/env python3
"""Prepare the already-selected 40 Ella clips for human annotation; never trains or downloads."""
from __future__ import annotations
import argparse, csv, json, shutil, subprocess
from collections import defaultdict
from pathlib import Path

FIELDS = [
    "clip_id", "video_path", "source_file", "sequence_id", "split",
    "caption_en", "character_id", "action", "camera_motion", "shot_type",
    "lighting", "source_url", "license", "permission_for_training",
    "review_status", "visual_review"
]

def probe(path: Path, ffprobe: str) -> dict:
    exe = shutil.which(ffprobe) if "/" not in ffprobe else ffprobe
    if not exe:
        raise RuntimeError("ffprobe_not_found")
    p = subprocess.run(
        [exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=30
    )
    if p.returncode:
        raise RuntimeError("ffprobe_failed: " + p.stderr[-300:])
    data = json.loads(p.stdout)
    streams = data.get("streams", [])
    if not streams:
        raise RuntimeError("video_stream_missing")
    return {"width": streams[0].get("width"), "height": streams[0].get("height"),
            "fps": streams[0].get("avg_frame_rate"),
            "duration": float(data.get("format", {}).get("duration") or 0)}

def prepare(dataset_dir: Path, output_dir: Path, ffprobe: str = "ffprobe") -> dict:
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing selected-40 manifest: {manifest_path}")
    source = json.loads(manifest_path.read_text(encoding="utf-8"))
    clips = source.get("manifest", [])
    if len(clips) != 40:
        raise ValueError(f"Expected 40 selected clips; manifest contains {len(clips)}")
    grouped = defaultdict(list)
    checked = []
    for item in clips:
        path = Path(item.get("file", "")).expanduser()
        if not path.is_file() or path.stat().st_size < 10_000:
            raise FileNotFoundError(f"Selected clip missing or too small: {path}")
        meta = probe(path, ffprobe)
        source_file = str(item.get("source_file") or "unknown_source")
        grouped[source_file].append((item, path, meta))
        checked.append((item, path, meta, source_file))
    sources = sorted(grouped)
    if len(sources) < 3:
        raise ValueError(f"Need at least 3 independent source films for grouped splits; found {len(sources)}")
    # Keep every clip from one source film in exactly one split.
    n = len(sources)
    train_end = max(1, round(n * 0.70))
    val_end = max(train_end + 1, round(n * 0.85))
    val_end = min(val_end, n - 1)
    split_by_source = {}
    for i, name in enumerate(sources):
        split_by_source[name] = "train" if i < train_end else ("validation" if i < val_end else "test")

    output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for item, path, meta, source_file in checked:
        rows.append({
            "clip_id": item.get("clip_id") or path.name,
            "video_path": str(path.resolve()),
            "source_file": source_file,
            "sequence_id": source_file,
            "split": split_by_source[source_file],
            "caption_en": "",
            "character_id": "",
            "action": "",
            "camera_motion": "",
            "shot_type": "",
            "lighting": "",
            "source_url": "",
            "license": item.get("license") or "CC BY 3.0 — verify source attribution",
            "permission_for_training": "false",
            "review_status": "needs_human_review",
            "visual_review": "pending"
        })
    csv_path = output_dir / "ella_selected40_annotation_template.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "dataset": "ELLA_SELECTED40",
        "clips_verified": len(rows),
        "independent_source_films": len(sources),
        "split_clip_counts": {s: sum(r["split"] == s for r in rows) for s in ("train", "validation", "test")},
        "split_source_counts": {s: sum(v == s for v in split_by_source.values()) for s in ("train", "validation", "test")},
        "source_split": split_by_source,
        "annotation_csv": str(csv_path.resolve()),
        "all_video_files_ffprobe_verified": True,
        "captions_complete": False,
        "rights_approved": False,
        "training_started": False,
        "weights_downloaded": False,
        "next_action": "Complete caption_en and source_url, verify each film's attribution/license and explicit training permission, then set permission_for_training=true and review_status=approved only for cleared rows."
    }
    report_path = output_dir / "ella_selected40_readiness.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\nANNOTATION TEMPLATE:", csv_path)
    return report

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset-dir", type=Path, default=Path("/kaggle/working/approved-media/ella_dataset_v1"))
    ap.add_argument("--output-dir", type=Path, default=Path("/kaggle/working/approved-media/ella_dataset_v1/annotations"))
    ap.add_argument("--ffprobe", default="ffprobe")
    args = ap.parse_args()
    prepare(args.dataset_dir, args.output_dir, args.ffprobe)

if __name__ == "__main__":
    main()

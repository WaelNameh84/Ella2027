#!/usr/bin/env python3
"""Low-cost temporal motion probe for ELLA_SELECTED40.

Samples existing MP4s with ffmpeg at low resolution. No downloads, no training,
no changes to source videos. Scores are screening signals, not semantic approval.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np

WIDTH, HEIGHT, FPS = 160, 90, 2
FRAME_BYTES = WIDTH * HEIGHT * 3

def probe(path: Path, ffmpeg: str) -> dict:
    cmd = [
        ffmpeg, "-v", "error", "-i", str(path),
        "-an", "-sn", "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=area",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    diffs: list[float] = []
    changed: list[float] = []
    previous = None
    frames = 0
    try:
        assert proc.stdout is not None
        while True:
            raw = proc.stdout.read(FRAME_BYTES)
            if not raw:
                break
            if len(raw) != FRAME_BYTES:
                break
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)
            frames += 1
            if previous is not None:
                delta = np.abs(frame.astype(np.int16) - previous.astype(np.int16))
                diffs.append(float(delta.mean()))
                changed.append(float((delta.mean(axis=2) > 12).mean()))
            previous = frame.copy()
        stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        code = proc.wait(timeout=60)
        if code != 0:
            raise RuntimeError(stderr[-500:] or f"ffmpeg exited {code}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()

    mean_diff = float(np.mean(diffs)) if diffs else 0.0
    mean_changed = float(np.mean(changed)) if changed else 0.0
    if frames < 3:
        label = "insufficient_sample"
    elif mean_diff < 1.0 and mean_changed < 0.01:
        label = "very_low_temporal_change"
    elif mean_diff < 4.0 and mean_changed < 0.04:
        label = "low_temporal_change"
    else:
        label = "visible_temporal_change"

    return {
        "sampled_frames": frames,
        "sample_fps": FPS,
        "mean_frame_difference_0_255": round(mean_diff, 4),
        "mean_changed_pixel_fraction": round(mean_changed, 5),
        "motion_screen": label,
    }

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-dir", default="/kaggle/working/approved-media/ella_dataset_v1")
    args = ap.parse_args()
    dataset = Path(args.dataset_dir)
    source = dataset / "annotations/ella_selected40_quality_review.csv"
    if not source.is_file():
        raise FileNotFoundError(source)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg executable not found")
    with source.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 40:
        raise ValueError(f"Expected 40 clips, found {len(rows)}")

    results = []
    for i, row in enumerate(rows, 1):
        video = Path(row["video_path"])
        if not video.is_file():
            raise FileNotFoundError(video)
        metrics = probe(video, ffmpeg)
        results.append({
            "clip_id": row["clip_id"],
            "source_file": row["source_file"],
            "caption_en": row["caption_en"],
            **metrics,
        })
        print(
            f"{i:02d}/40 {row['clip_id']} | {metrics['motion_screen']} | "
            f"mean_diff={metrics['mean_frame_difference_0_255']} | "
            f"changed={metrics['mean_changed_pixel_fraction']}"
        )

    out_csv = dataset / "annotations/ella_selected40_motion_probe.csv"
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    counts = {}
    for item in results:
        key = item["motion_screen"]
        counts[key] = counts.get(key, 0) + 1
    report = {
        "dataset": "ELLA_SELECTED40",
        "clips_probed": len(results),
        "method": "ffmpeg 2fps, 160x90 RGB; mean adjacent-frame pixel difference",
        "status_counts": counts,
        "semantic_motion_verified": False,
        "camera_motion_separated_from_subject_motion": False,
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "csv": str(out_csv),
        "interpretation": "Use scores only to prioritize visual review; cuts, flicker, and camera motion can raise scores."
    }
    out_json = dataset / "annotations/ella_selected40_motion_probe_report.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n" + json.dumps(report, indent=2))
    print(f"\nMotion CSV: {out_csv}\nReport: {out_json}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Automated temporal audit for ELLA_SELECTED40.

Samples existing clips only. Measures optical flow, scene-cut risk, near-static
frames, decode coverage, and duplicate-like sampled frames. These are screening
signals, not semantic approval or legal approval. Never downloads, modifies
media, approves training, or starts training.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

DEFAULT_DATASET = Path("/kaggle/working/approved-media/ella_dataset_v1")
DEFAULT_MANIFEST = Path("/kaggle/working/approved-media/blender_open_movies/blender_open_movies_manifest.json")


def sample_video(path: Path, sample_fps: float, width: int) -> dict:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {path}")
    source_fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    duration = frame_count / source_fps if source_fps > 0 else 0.0
    interval = max(1, int(round(source_fps / sample_fps))) if source_fps > 0 else 1

    prev = None
    flows, changed, hist_sims, cuts = [], [], [], 0
    sampled, decode_errors = 0, 0
    frame_index = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_index % interval == 0:
            h, w = frame.shape[:2]
            target_h = max(1, int(round(h * width / max(w, 1))))
            small = cv2.resize(frame, (width, target_h), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hist = cv2.calcHist([small], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256])
            hist = cv2.normalize(hist, hist).flatten()
            sampled += 1
            if prev is not None:
                flow = cv2.calcOpticalFlowFarneback(prev["gray"], gray, None, 0.5, 2, 15, 2, 5, 1.1, 0)
                mag = cv2.magnitude(flow[..., 0], flow[..., 1])
                flows.append(float(np.median(mag)))
                changed.append(float(np.mean(cv2.absdiff(prev["gray"], gray) > 12)))
                sim = float(cv2.compareHist(prev["hist"].astype("float32"), hist.astype("float32"), cv2.HISTCMP_CORREL))
                hist_sims.append(sim)
                if sim < 0.15:
                    cuts += 1
            prev = {"gray": gray, "hist": hist}
        frame_index += 1
    cap.release()

    pairs = max(0, sampled - 1)
    mean_flow = float(np.mean(flows)) if flows else 0.0
    median_flow = float(np.median(flows)) if flows else 0.0
    mean_changed = float(np.mean(changed)) if changed else 0.0
    cut_rate = cuts / pairs if pairs else 0.0
    low_motion_rate = float(np.mean(np.asarray(flows) < 0.15)) if flows else 1.0
    duplicate_rate = float(np.mean(np.asarray(hist_sims) > 0.995)) if hist_sims else 0.0

    flags = []
    if sampled < 8:
        flags.append("too_few_sampled_frames")
    if low_motion_rate > 0.75:
        flags.append("mostly_low_motion")
    if cut_rate > 0.20:
        flags.append("high_scene_cut_risk")
    if duplicate_rate > 0.30:
        flags.append("repeated_or_near_duplicate_frames")
    if frame_index < max(1, frame_count * 0.90):
        flags.append("decode_coverage_below_90pct")

    return {
        "source_fps": round(source_fps, 3),
        "reported_duration_seconds": round(duration, 3),
        "sampled_frames": sampled,
        "sample_fps": sample_fps,
        "mean_optical_flow_magnitude": round(mean_flow, 5),
        "median_optical_flow_magnitude": round(median_flow, 5),
        "mean_changed_pixel_fraction": round(mean_changed, 5),
        "low_motion_pair_fraction": round(low_motion_rate, 5),
        "scene_cut_risk_fraction": round(cut_rate, 5),
        "near_duplicate_pair_fraction": round(duplicate_rate, 5),
        "flags": ";".join(flags),
        "screening_status": "review_candidate" if flags else "metrics_pass_review_still_required",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--source-manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--sample-fps", type=float, default=2.0)
    ap.add_argument("--width", type=int, default=160)
    args = ap.parse_args()

    annotation = args.dataset_dir / "annotations/ella_selected40_quality_review.csv"
    if not annotation.is_file():
        raise FileNotFoundError(f"Run the existing selected-40 annotation preparation first: {annotation}")
    with annotation.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 40:
        raise ValueError(f"Expected 40 selected clips, found {len(rows)}")

    source_map = {}
    if args.source_manifest.is_file():
        source_data = json.loads(args.source_manifest.read_text(encoding="utf-8"))
        for film in source_data.get("films", []):
            source_map[film.get("file", "")] = film

    results = []
    for i, row in enumerate(rows, 1):
        video = Path(row["video_path"])
        if not video.is_file():
            raise FileNotFoundError(f"Missing clip {row.get('clip_id')}: {video}")
        metrics = sample_video(video, args.sample_fps, args.width)
        film = source_map.get(row.get("source_file", ""), {})
        result = {
            "clip_id": row.get("clip_id", ""),
            "source_file": row.get("source_file", ""),
            "source_film": film.get("name", "UNMATCHED"),
            "source_license": film.get("license", "UNKNOWN"),
            "source_credit": film.get("credit", ""),
            "caption_en_draft": row.get("caption_en", ""),
            **metrics,
        }
        results.append(result)
        print(
            f"{i:02d}/40 {result['clip_id']} | {result['source_film']} | "
            f"flow={metrics['median_optical_flow_magnitude']:.3f} | "
            f"cuts={metrics['scene_cut_risk_fraction']:.1%} | "
            f"{metrics['screening_status']}"
        )

    out_dir = args.dataset_dir / "annotations"
    out_csv = out_dir / "ella_selected40_deep_video_audit.csv"
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    status_counts = {}
    film_counts = {}
    for item in results:
        status_counts[item["screening_status"]] = status_counts.get(item["screening_status"], 0) + 1
        film_counts[item["source_film"]] = film_counts.get(item["source_film"], 0) + 1

    report = {
        "dataset": "ELLA_SELECTED40",
        "clips_audited": len(results),
        "source_manifest_found": args.source_manifest.is_file(),
        "source_film_counts": film_counts,
        "screening_status_counts": status_counts,
        "method": "OpenCV sampled decode, Farneback optical flow, frame difference, color histogram similarity",
        "limitations": [
            "Optical flow is a proxy and does not prove meaningful subject motion.",
            "Scene-cut and duplicate thresholds are conservative screening heuristics.",
            "Draft captions are not semantically verified.",
            "This audit does not independently certify license provenance or commercial rights."
        ],
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "model_weights_downloaded": False,
        "output_csv": str(out_csv),
        "next_step": "Use the audit to shortlist clips, then select a T4-compatible pretrained video base for a small adapter/LoRA experiment; do not train a video model from scratch on 40 clips."
    }
    out_json = out_dir / "ella_selected40_deep_video_audit_report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\nREPORT:")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\nCSV: {out_csv}\nJSON: {out_json}")


if __name__ == "__main__":
    main()

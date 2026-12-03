#!/usr/bin/env python3
"""Conservative automatic triage for ELLA_SELECTED40; never grants training approval."""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

W, H = 320, 180

def sample_frames(video: Path, ffmpeg: str, folder: Path) -> list[Path]:
    out = []
    for sec in range(5):
        dst = folder / f"{video.stem}_{sec}.jpg"
        cmd = [
            ffmpeg, "-y", "-v", "error", "-ss", str(sec), "-i", str(video),
            "-frames:v", "1", "-vf",
            f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2",
            str(dst)
        ]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode == 0 and dst.is_file():
            out.append(dst)
    return out

def ocr_frame(path: Path, tesseract: str | None) -> tuple[float, str]:
    if not tesseract:
        return 0.0, ""
    p = subprocess.run(
        [tesseract, str(path), "stdout", "--psm", "11", "tsv"],
        capture_output=True, text=True
    )
    if p.returncode != 0:
        return 0.0, ""
    confidences, words = [], []
    lines = p.stdout.splitlines()
    for line in lines[1:]:
        cols = line.split("\t")
        if len(cols) >= 12 and cols[11].strip():
            words.append(cols[11].strip())
            try:
                c = float(cols[10])
                if c >= 0:
                    confidences.append(c)
            except ValueError:
                pass
    return (float(np.mean(confidences)) if confidences else 0.0,
            " ".join(words))

def image_stats(path: Path) -> tuple[np.ndarray, float]:
    with Image.open(path) as im:
        im = im.convert("L").resize((W, H))
        a = np.asarray(im, dtype=np.float32)
    gx = np.abs(np.diff(a, axis=1))
    gy = np.abs(np.diff(a, axis=0))
    # Gradient arrays differ by one row/column. Crop BOTH to their
    # shared height/width before combining; this avoids NumPy broadcast errors.
    common_h = min(gx.shape[0], gy.shape[0])
    common_w = min(gx.shape[1], gy.shape[1])
    gx_aligned = gx[:common_h, :common_w]
    gy_aligned = gy[:common_h, :common_w]
    edge_strength = gx_aligned + gy_aligned
    edge_ratio = float((edge_strength > 45).mean())
    return a, edge_ratio

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-dir", default="/kaggle/working/approved-media/ella_dataset_v1")
    args = ap.parse_args()
    root = Path(args.dataset_dir)
    ann = root / "annotations/ella_selected40_quality_review.csv"
    motion_path = root / "annotations/ella_selected40_motion_probe.csv"
    if not ann.is_file() or not motion_path.is_file():
        raise FileNotFoundError("Run quality gate and motion probe first.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found")
    tesseract = shutil.which("tesseract")
    with ann.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    with motion_path.open(encoding="utf-8-sig", newline="") as f:
        motion = {r["clip_id"]: r for r in csv.DictReader(f)}
    if len(rows) != 40:
        raise ValueError(f"Expected 40 clips, got {len(rows)}")

    results = []
    with tempfile.TemporaryDirectory(prefix="ella_auto_triage_") as tmp:
        temp = Path(tmp)
        for i, row in enumerate(rows, 1):
            clip_id = row["clip_id"]
            video = Path(row["video_path"])
            if not video.is_file():
                raise FileNotFoundError(video)
            frames = sample_frames(video, ffmpeg, temp)
            if len(frames) < 3:
                raise RuntimeError(f"Could not sample enough frames from {video}")
            edge, ocr_coverages, ocr_texts = [], [], []
            for frame in frames:
                arr, edge_ratio = image_stats(frame)
                edge.append(edge_ratio)
                conf, txt = ocr_frame(frame, tesseract)
                ocr_texts.append(txt)
                ocr_coverages.append(min(1.0, len(txt) / 80.0))
            m = motion.get(clip_id, {})
            mean_diff = float(m.get("mean_frame_difference_0_255") or 0)
            changed = float(m.get("mean_changed_pixel_fraction") or 0)
            text_hits = sum(bool(t.strip()) for t in ocr_texts)
            text_score = float(np.mean(ocr_coverages)) if ocr_coverages else 0.0
            cut_risk = mean_diff >= 32 or changed >= 0.65
            static_risk = mean_diff < 4 and changed < 0.04
            text_risk = bool(tesseract) and text_hits >= 2 and text_score >= 0.12

            if text_risk:
                category = "text_or_title_possible_manual_check"
                reason = "OCR detected recurring readable text; do not auto-exclude"
            elif static_risk:
                category = "low_motion_possible_manual_check"
                reason = "Very low temporal change"
            elif cut_risk:
                category = "high_change_cut_or_camera_risk"
                reason = "Large frame changes may be cuts, camera movement, or fast action"
            else:
                category = "motion_candidate_manual_check"
                reason = "Temporal change present; subject motion is not proven"

            # A ranking aid only: penalize OCR-heavy and extreme-change clips.
            rank = max(0.0, 100.0 - (45.0 if text_risk else 0.0)
                       - (20.0 if cut_risk else 0.0)
                       - (25.0 if static_risk else 0.0)
                       - min(15.0, abs(mean_diff - 18.0) * 0.5))
            results.append({
                "clip_id": clip_id,
                "source_file": row.get("source_file", ""),
                "caption_en": row.get("caption_en", ""),
                "auto_category": category,
                "priority_score_not_quality_score": round(rank, 2),
                "ocr_available": bool(tesseract),
                "ocr_text_frames": text_hits,
                "ocr_text_sample": " | ".join(t for t in ocr_texts if t)[:300],
                "edge_density_mean": round(float(np.mean(edge)), 5),
                "mean_frame_difference_0_255": mean_diff,
                "mean_changed_pixel_fraction": changed,
                "manual_visual_review_required": True,
                "training_approval": False,
            })
            print(f"{i:02d}/40 {clip_id}: {category} | priority={rank:.1f}")

    results.sort(key=lambda x: x["priority_score_not_quality_score"], reverse=True)
    out = root / "annotations/ella_selected40_auto_triage.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    counts = {}
    for r in results:
        counts[r["auto_category"]] = counts.get(r["auto_category"], 0) + 1
    report = {
        "dataset": "ELLA_SELECTED40",
        "clips": len(results),
        "ocr_engine": tesseract or "unavailable",
        "category_counts": counts,
        "top_priority_clip_ids": [r["clip_id"] for r in results[:12]],
        "automatic_classification_is_conservative": True,
        "subject_motion_verified": False,
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "output_csv": str(out),
        "note": "This ranks review priority only. OCR can miss stylized text; camera motion and cuts can mimic subject motion."
    }
    report_path = root / "annotations/ella_selected40_auto_triage_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n" + json.dumps(report, indent=2))
    print(f"\nCSV: {out}\nReport: {report_path}")

if __name__ == "__main__":
    main()

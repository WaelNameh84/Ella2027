#!/usr/bin/env python3
"""Create human-review contact sheets with five timestamped frames per clip."""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FRAME_W, FRAME_H = 320, 180
FRAMES_PER_CLIP = 5
CLIPS_PER_SHEET = 4
HEADER_H = 34
GAP = 12
BG = (24, 27, 33)
FG = (245, 245, 245)

def make_strip(video: Path, output: Path, ffmpeg: str) -> None:
    vf = (
        "fps=1,"
        f"scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=decrease,"
        f"pad={FRAME_W}:{FRAME_H}:(ow-iw)/2:(oh-ih)/2,"
        f"tile={FRAMES_PER_CLIP}x1"
    )
    cmd = [
        ffmpeg, "-y", "-v", "error", "-i", str(video), "-an", "-sn",
        "-vf", vf, "-frames:v", "1", str(output)
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 or not output.is_file():
        raise RuntimeError(f"ffmpeg failed for {video.name}: {p.stderr[-600:]}")
    with Image.open(output) as im:
        im.load()
        if im.width < FRAME_W * FRAMES_PER_CLIP or im.height < FRAME_H:
            raise RuntimeError(
                f"Expected five sampled frames for {video.name}, got {im.size}"
            )

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-dir", default="/kaggle/working/approved-media/ella_dataset_v1")
    args = ap.parse_args()
    dataset = Path(args.dataset_dir)
    annotation = dataset / "annotations/ella_selected40_quality_review.csv"
    if not annotation.is_file():
        raise FileNotFoundError(annotation)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg executable not found")

    with annotation.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 40:
        raise ValueError(f"Expected 40 review rows, found {len(rows)}")

    out_dir = dataset / "visual_review"
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(prefix="ella_visual_review_") as tmp:
        tmpdir = Path(tmp)
        strips = []
        for i, row in enumerate(rows, 1):
            video = Path(row["video_path"])
            if not video.is_file():
                raise FileNotFoundError(video)
            strip_path = tmpdir / f"strip_{i:02d}.jpg"
            make_strip(video, strip_path, ffmpeg)
            strips.append((row, strip_path))
            records.append({
                "clip_id": row["clip_id"],
                "video_path": str(video),
                "strip_file": f"ella_selected40_visual_{((i-1)//CLIPS_PER_SHEET)+1:02d}.jpg",
                "sample_times_seconds": [0, 1, 2, 3, 4],
            })
            print(f"{i:02d}/40 sampled: {row['clip_id']}")

        font = ImageFont.load_default()
        sheet_paths = []
        for start in range(0, len(strips), CLIPS_PER_SHEET):
            group = strips[start:start + CLIPS_PER_SHEET]
            sheet_no = start // CLIPS_PER_SHEET + 1
            width = FRAME_W * FRAMES_PER_CLIP
            height = len(group) * (HEADER_H + FRAME_H + GAP) + GAP
            sheet = Image.new("RGB", (width, height), BG)
            draw = ImageDraw.Draw(sheet)
            for j, (row, strip_path) in enumerate(group):
                y = GAP + j * (HEADER_H + FRAME_H + GAP)
                caption = str(row.get("caption_en", "")).strip()
                title = f"{row['clip_id']}  |  {Path(row['video_path']).name}"
                draw.text((4, y + 3), title[:100], fill=FG, font=font)
                with Image.open(strip_path) as strip:
                    strip = strip.convert("RGB").crop((0, 0, width, FRAME_H))
                    sheet.paste(strip, (0, y + HEADER_H))
                if caption:
                    draw.text((4, y + HEADER_H + FRAME_H - 13), caption[:150],
                              fill=(255, 230, 160), font=font)
            out = out_dir / f"ella_selected40_visual_{sheet_no:02d}.jpg"
            sheet.save(out, quality=90, optimize=True)
            sheet_paths.append(str(out))
            print(f"Created sheet {sheet_no}/10: {out}")

    report = {
        "dataset": "ELLA_SELECTED40",
        "clips": len(rows),
        "frames_per_clip": FRAMES_PER_CLIP,
        "sample_times_seconds": [0, 1, 2, 3, 4],
        "layout": f"{CLIPS_PER_SHEET} clips per sheet; five frames left-to-right per clip",
        "sheets": sheet_paths,
        "semantic_motion_verified": False,
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "instruction": "Manually inspect each row. Check subject movement, camera movement, cuts, text/title cards, and visual quality."
    }
    report_path = out_dir / "ella_selected40_visual_review_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("\n" + json.dumps(report, indent=2))
    print(f"\nOpen sheets in: {out_dir}")

if __name__ == "__main__":
    main()

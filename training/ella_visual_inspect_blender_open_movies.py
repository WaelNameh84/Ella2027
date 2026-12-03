#!/usr/bin/env python3
"""Low-resolution visual sampling of local open movies; no training or weight changes."""
import json, shutil, subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path("/kaggle/working/approved-media/blender_open_movies")
OUT = ROOT / "visual_inspection"
INTERVAL_SECONDS = 30
THUMB_W, THUMB_H = 320, 180
MAX_PER_FILM = 12

def stop(msg):
    raise SystemExit(msg)

def main():
    if not ROOT.is_dir():
        stop(f"Media directory missing: {ROOT}")
    files = sorted(ROOT.glob("*.mp4"))
    if not files:
        stop("No local MP4 films found.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        stop("ffmpeg is unavailable; enable/install ffmpeg in this Kaggle runtime.")
    try:
        from PIL import Image, ImageDraw
    except Exception as exc:
        stop(f"Pillow is required for contact sheets: {exc}")

    OUT.mkdir(parents=True, exist_ok=True)
    film_reports = []
    for video in files:
        film_dir = OUT / video.stem
        film_dir.mkdir(parents=True, exist_ok=True)
        for old in film_dir.glob("sample_*.jpg"):
            old.unlink()
        pattern = str(film_dir / "sample_%04d.jpg")
        vf = (
            f"fps=1/{INTERVAL_SECONDS},"
            f"scale={THUMB_W}:{THUMB_H}:force_original_aspect_ratio=decrease,"
            f"pad={THUMB_W}:{THUMB_H}:(ow-iw)/2:(oh-ih)/2"
        )
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video),
               "-vf", vf, "-q:v", "7", "-vsync", "vfr", pattern]
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if run.returncode:
            film_reports.append({"file": video.name, "error": run.stderr[-1200:]})
            continue
        samples = sorted(film_dir.glob("sample_*.jpg"))
        if not samples:
            film_reports.append({"file": video.name, "error": "No frames extracted"})
            continue

        # Select evenly distributed frames for a compact contact sheet.
        if len(samples) > MAX_PER_FILM:
            indices = [round(i * (len(samples)-1) / (MAX_PER_FILM-1)) for i in range(MAX_PER_FILM)]
            selected = [samples[i] for i in indices]
        else:
            selected = samples

        cols, rows = 3, (len(selected)+2)//3
        sheet = Image.new("RGB", (cols*THUMB_W, rows*(THUMB_H+26)), "white")
        draw = ImageDraw.Draw(sheet)
        for idx, frame_path in enumerate(selected):
            im = Image.open(frame_path).convert("RGB")
            x, y = (idx % cols)*THUMB_W, (idx // cols)*(THUMB_H+26)
            sheet.paste(im, (x, y))
            # Sample number and approximate timestamp, based on fixed extraction interval.
            sample_no = int(frame_path.stem.split("_")[-1])
            draw.text((x+5, y+THUMB_H+4), f"t~{sample_no*INTERVAL_SECONDS}s", fill="black")
        sheet_path = film_dir / "contact_sheet.jpg"
        sheet.save(sheet_path, quality=88, optimize=True)

        # Coarse visual-change proxy between adjacent low-res samples, not optical flow.
        diffs = []
        prev = None
        for frame_path in samples:
            im = Image.open(frame_path).convert("L").resize((80,45))
            if prev is not None:
                import PIL.ImageChops
                diff = PIL.ImageChops.difference(prev, im)
                hist = diff.histogram()
                total_px = sum(hist)
                mean_abs = sum(i*count for i,count in enumerate(hist)) / max(total_px,1)
                diffs.append(round(mean_abs/255.0, 4))
            prev = im
        film_reports.append({
            "file": video.name,
            "size_bytes": video.stat().st_size,
            "sample_interval_seconds": INTERVAL_SECONDS,
            "decoded_thumbnail_count": len(samples),
            "contact_sheet_frames": len(selected),
            "mean_adjacent_sample_pixel_difference_0_to_1": round(sum(diffs)/len(diffs),4) if diffs else None,
            "max_adjacent_sample_pixel_difference_0_to_1": max(diffs) if diffs else None,
            "contact_sheet": str(contact_sheet),
            "interpretation": "Difference is a coarse visual-change proxy across 30-second samples; it is not motion estimation or a training-quality score."
        })

    report = {
        "probe": "ella_visual_inspect_blender_open_movies",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_directory": str(ROOT),
        "output_directory": str(OUT),
        "sampling_interval_seconds": INTERVAL_SECONDS,
        "thumbnail_resolution": f"{THUMB_W}x{THUMB_H}",
        "max_contact_sheet_frames_per_film": MAX_PER_FILM,
        "films_inspected": len(film_reports),
        "films": film_reports,
        "training_started": False,
        "model_weights_changed": False,
        "full_resolution_frames_saved": False,
        "decision": "PASS_VISUAL_SAMPLES_EXTRACTED_FOR_HUMAN_REVIEW" if all(x.get("contact_sheet") for x in film_reports) else "PARTIAL_VISUAL_INSPECTION",
        "limitations": [
            "Sparse thumbnails support scene-content review, not reliable motion-quality measurement.",
            "No dataset labels/captions are created.",
            "No license or third-party rights are independently certified by this visual probe.",
            "No training, optimizer step, or model-weight modification is performed."
        ]
    }
    report_path = OUT / "ella_visual_inspection_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nOpen contact sheets in: {OUT}")
    print(f"Report: {report_path}")

if __name__ == "__main__":
    main()

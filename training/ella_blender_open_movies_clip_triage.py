#!/usr/bin/env python3
"""Clip-level quality triage for locally cached Blender Open Movies.

No model downloads, no training, no weight changes. Uses low-resolution
1 fps grayscale samples to rank candidate clips for human/dataset review.
"""
import csv
import json
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path("/kaggle/working/approved-media/blender_open_movies")
OUT = ROOT / "clip_triage"
WIDTH, HEIGHT = 160, 90
FPS = 1
CLIP_SECONDS = 5
STRIDE_SECONDS = 5
MIN_CLIP_SECONDS = 4


def run(cmd, timeout=900, binary=False):
    p = subprocess.run(cmd, capture_output=True, text=not binary, timeout=timeout)
    if p.returncode:
        err = p.stderr
        if isinstance(err, bytes):
            err = err.decode("utf-8", errors="replace")
        raise RuntimeError(str(err)[-2000:])
    return p.stdout


def percentile_rank(values, value):
    import numpy as np
    arr = np.asarray(values, dtype=float)
    if len(arr) <= 1:
        return 0.5
    return float(np.mean(arr <= value))


def main():
    import numpy as np

    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise SystemExit("ffmpeg/ffprobe unavailable")
    if not ROOT.exists():
        raise SystemExit(f"Missing media directory: {ROOT}")
    films = sorted(ROOT.glob("*.mp4"))
    if len(films) != 8:
        raise SystemExit(f"Expected 8 existing MP4s, found {len(films)}")

    OUT.mkdir(parents=True, exist_ok=True)
    candidates = []
    per_film = []

    for film_no, video in enumerate(films, 1):
        print(f"[{film_no}/8] Decoding low-resolution samples: {video.name}", flush=True)
        meta = json.loads(run([
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(video)
        ]))
        duration = float(meta["format"]["duration"])

        raw = run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video),
            "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,format=gray",
            "-f", "rawvideo", "-pix_fmt", "gray", "-"
        ], timeout=1200, binary=True)

        frame_size = WIDTH * HEIGHT
        count = len(raw) // frame_size
        frames = np.frombuffer(raw[:count * frame_size], dtype=np.uint8).reshape(count, HEIGHT, WIDTH)
        if count < MIN_CLIP_SECONDS:
            per_film.append({"file": video.name, "error": "Too few decoded samples"})
            continue

        film_candidates = []
        starts = list(range(0, max(1, int(duration) - MIN_CLIP_SECONDS + 1), STRIDE_SECONDS))
        for start in starts:
            end = min(start + CLIP_SECONDS, duration)
            i0 = int(start * FPS)
            i1 = min(count, max(i0 + 1, int(np.ceil(end * FPS))))
            clip = frames[i0:i1]
            actual_seconds = min(len(clip), CLIP_SECONDS)
            if actual_seconds < MIN_CLIP_SECONDS:
                continue

            brightness = float(clip.mean()) / 255.0
            contrast = float(clip.std()) / 255.0
            blur_values = []
            for f in clip:
                x = f.astype(np.float32)
                padded = np.pad(x, 1, mode="edge")
                lap = padded[:-2,1:-1] + padded[2:,1:-1] + padded[1:-1,:-2] + padded[1:-1,2:] - 4.0*x
                blur_values.append(float(lap.var()))
            sharpness = float(np.mean(blur_values))
            diffs = [
                float(np.abs(clip[j-1].astype(np.int16) - clip[j].astype(np.int16)).mean()) / 255.0
                for j in range(1, len(clip))
            ]
            frame_change = float(np.mean(diffs)) if diffs else 0.0
            cut_count = 0
            previous_hist = None
            for f in clip:
                hist = np.histogram(f, bins=32, range=(0, 256))[0].astype(np.float64)
                hist = hist / max(float(hist.sum()), 1.0)
                if previous_hist is not None:
                    d = float(np.sqrt(max(0.0, 1.0 - float(np.sqrt(previous_hist * hist).sum()))))
                    if d >= 0.45:
                        cut_count += 1
                previous_hist = hist

            clipped_dark = float(np.mean(clip <= 5))
            clipped_bright = float(np.mean(clip >= 250))
            exposure_penalty = min(1.0, (clipped_dark + clipped_bright) / 0.35)
            # Candidate descriptors only; final balanced score is assigned below.
            row = {
                "file": video.name,
                "start_seconds": round(float(start), 2),
                "end_seconds": round(float(end), 2),
                "duration_seconds": round(float(end - start), 2),
                "brightness_0_to_1": round(brightness, 4),
                "contrast_0_to_1": round(contrast, 4),
                "sharpness_laplacian_variance": round(sharpness, 3),
                "mean_frame_change_0_to_1": round(frame_change, 4),
                "estimated_internal_cuts": int(cut_count),
                "near_black_pixel_fraction": round(clipped_dark, 4),
                "near_white_pixel_fraction": round(clipped_bright, 4),
                "_exposure_penalty": exposure_penalty,
                "_film": video.name,
            }
            film_candidates.append(row)

        # Normalize sharpness and moderate motion within each film to avoid
        # favoring only naturally high-detail/high-motion titles.
        sharp_values = [x["sharpness_laplacian_variance"] for x in film_candidates]
        motion_values = [x["mean_frame_change_0_to_1"] for x in film_candidates]
        for row in film_candidates:
            sharp_rank = percentile_rank(sharp_values, row["sharpness_laplacian_variance"])
            motion_rank = percentile_rank(motion_values, row["mean_frame_change_0_to_1"])
            # Prefer some motion without automatically rewarding extreme changes.
            motion_balance = max(0.0, 1.0 - abs(motion_rank - 0.55) / 0.55)
            brightness = row["brightness_0_to_1"]
            exposure_balance = max(0.0, 1.0 - abs(brightness - 0.48) / 0.48)
            contrast = row["contrast_0_to_1"]
            contrast_balance = min(1.0, contrast / 0.20)
            cut_penalty = 0.25 if row["estimated_internal_cuts"] > 1 else 0.0
            score = (
                0.35 * sharp_rank
                + 0.25 * motion_balance
                + 0.20 * exposure_balance
                + 0.20 * contrast_balance
                - cut_penalty
                - 0.20 * row["_exposure_penalty"]
            )
            row["triage_score_0_to_1"] = round(max(0.0, min(1.0, score)), 4)
            row["review_flags"] = []
            if row["sharpness_laplacian_variance"] < float(np.percentile(sharp_values, 20)):
                row["review_flags"].append("relatively_soft_or_low_detail")
            if row["mean_frame_change_0_to_1"] < float(np.percentile(motion_values, 15)):
                row["review_flags"].append("very_low_sampled_change")
            if row["estimated_internal_cuts"] > 1:
                row["review_flags"].append("possible_scene_cut_inside_clip")
            if row["near_black_pixel_fraction"] + row["near_white_pixel_fraction"] > 0.35:
                row["review_flags"].append("heavy_exposure_clipping")
            for key in ("_exposure_penalty", "_film"):
                row.pop(key, None)
        candidates.extend(film_candidates)
        per_film.append({
            "file": video.name,
            "duration_seconds": round(duration, 2),
            "decoded_samples": int(count),
            "candidate_clips": len(film_candidates),
            "best_candidate_scores": sorted(
                [x["triage_score_0_to_1"] for x in film_candidates], reverse=True
            )[:5]
        })

    ranked = sorted(candidates, key=lambda x: x["triage_score_0_to_1"], reverse=True)
    top = ranked[:40]
    csv_path = OUT / "ella_clip_triage_candidates.csv"
    json_path = OUT / "ella_clip_triage_report.json"

    fields = [
        "file", "start_seconds", "end_seconds", "duration_seconds",
        "triage_score_0_to_1", "brightness_0_to_1", "contrast_0_to_1",
        "sharpness_laplacian_variance", "mean_frame_change_0_to_1",
        "estimated_internal_cuts", "near_black_pixel_fraction",
        "near_white_pixel_fraction", "review_flags"
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in ranked:
            out = dict(row)
            out["review_flags"] = ";".join(out["review_flags"])
            writer.writerow({k: out.get(k) for k in fields})

    report = {
        "probe": "ella_blender_open_movies_clip_triage",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "films_analyzed": len(per_film),
        "candidate_clips": len(candidates),
        "sampling": {
            "resolution": f"{WIDTH}x{HEIGHT}",
            "fps": FPS,
            "clip_seconds": CLIP_SECONDS,
            "stride_seconds": STRIDE_SECONDS
        },
        "films": per_film,
        "top_40_candidates": top,
        "csv_path": str(csv_path),
        "training_started": False,
        "model_weights_changed": False,
        "extra_model_downloads": False,
        "video_generation_started": False,
        "decision": "PASS_CLIP_LEVEL_TRIAGE_CREATED" if len(per_film) == 8 and len(candidates) else "PARTIAL_CLIP_TRIAGE",
        "limitations": [
            "The score is a heuristic shortlist, not a learned quality model.",
            "Low-resolution grayscale metrics cannot assess story, character identity, composition, or semantic content.",
            "Frame change is not optical flow and cannot establish motion quality.",
            "Candidates require later visual/rights review before any training use."
        ]
    }
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n========== TOP 40 CANDIDATE CLIPS ==========")
    for n, row in enumerate(top, 1):
        print(
            f"{n:02d}. {row['file']} | {row['start_seconds']:.0f}-{row['end_seconds']:.0f}s"
            f" | score={row['triage_score_0_to_1']:.3f}"
            f" | sharp={row['sharpness_laplacian_variance']:.1f}"
            f" | change={row['mean_frame_change_0_to_1']:.3f}"
            f" | flags={','.join(row['review_flags']) or 'none'}"
        )
    print("\n========== SUMMARY ==========")
    print(json.dumps({
        "decision": report["decision"],
        "films_analyzed": report["films_analyzed"],
        "candidate_clips": report["candidate_clips"],
        "json_report": str(json_path),
        "csv_report": str(csv_path),
        "training_started": False,
        "model_weights_changed": False,
        "extra_model_downloads": False
    }, indent=2))


if __name__ == "__main__":
    main()

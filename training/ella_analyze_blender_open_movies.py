#!/usr/bin/env python3
"""Automatic, lightweight content/motion statistics for local Blender films."""
import json, shutil, subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path("/kaggle/working/approved-media/blender_open_movies")
OUT = ROOT / "visual_inspection"
SAMPLE_SECONDS = 2.0
MAX_SAMPLES_PER_FILM = 120
W, H = 160, 90

def run(cmd, timeout=600, text=True):
    p = subprocess.run(cmd, capture_output=True, text=text, timeout=timeout)
    if p.returncode:
        raise RuntimeError(p.stderr[-1500:] or f"Command failed: {cmd[:4]}")
    return p.stdout

def main():
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise SystemExit("ffmpeg/ffprobe unavailable.")
    try:
        import cv2
        import numpy as np
    except Exception as e:
        raise SystemExit(f"OpenCV/NumPy unavailable in current Python: {e}")

    files = sorted(ROOT.glob("*.mp4"))
    if len(files) != 8:
        raise SystemExit(f"Expected 8 existing MP4s, found {len(files)}")
    OUT.mkdir(parents=True, exist_ok=True)
    results = []

    for video in files:
        meta = json.loads(run([
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(video)
        ]))
        duration = float(meta["format"]["duration"])
        interval = max(SAMPLE_SECONDS, duration / MAX_SAMPLES_PER_FILM)
        vf = f"fps=1/{interval},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=gray"
        raw = run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video),
            "-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-"
        ], timeout=900, text=False)
        frame_bytes = W * H
        count = len(raw) // frame_bytes
        if count < 2:
            results.append({"file": video.name, "error": "Insufficient decoded samples"})
            continue

        frames = np.frombuffer(raw[:count*frame_bytes], dtype=np.uint8).reshape(count, H, W)
        diffs, cuts, entropies, brightness, contrasts = [], 0, [], [], []
        prev_hist = None
        for i, frame in enumerate(frames):
            brightness.append(float(frame.mean()) / 255.0)
            contrasts.append(float(frame.std()) / 255.0)
            hist = cv2.calcHist([frame], [0], None, [32], [0,256]).flatten()
            hist = hist / max(hist.sum(), 1.0)
            nz = hist[hist > 0]
            entropies.append(float(-(nz * np.log2(nz)).sum()))
            if i:
                # Coarse adjacent-frame pixel displacement proxy, not optical flow.
                diffs.append(float(cv2.absdiff(frames[i-1], frame).mean()) / 255.0)
                if prev_hist is not None:
                    d = cv2.compareHist(prev_hist.astype("float32"), hist.astype("float32"), cv2.HISTCMP_BHATTACHARYYA)
                    if d >= 0.45:
                        cuts += 1
            prev_hist = hist

        results.append({
            "file": video.name,
            "duration_seconds": round(duration, 2),
            "sample_count": int(count),
            "sample_interval_seconds": round(interval, 2),
            "estimated_scene_transitions": int(cuts),
            "scene_transitions_per_minute": round(cuts / max(duration/60, 1e-6), 2),
            "mean_adjacent_frame_change_0_to_1": round(float(np.mean(diffs)), 4),
            "p90_adjacent_frame_change_0_to_1": round(float(np.percentile(diffs, 90)), 4),
            "mean_grayscale_entropy_bits": round(float(np.mean(entropies)), 3),
            "mean_brightness_0_to_1": round(float(np.mean(brightness)), 3),
            "mean_contrast_0_to_1": round(float(np.mean(contrasts)), 3),
            "interpretation": "Heuristic low-resolution statistics only; scene cuts and frame differences are not semantic understanding or validated motion metrics."
        })

    valid = [x for x in results if "error" not in x]
    report = {
        "probe": "ella_analyze_blender_open_movies",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "sample_resolution": f"{W}x{H}",
        "target_sample_interval_seconds": SAMPLE_SECONDS,
        "max_samples_per_film": MAX_SAMPLES_PER_FILM,
        "films_analyzed": len(valid),
        "films": results,
        "training_started": False,
        "model_weights_changed": False,
        "extra_model_downloads": False,
        "decision": "PASS_AUTOMATED_CONTENT_STATISTICS_READY_FOR_DATASET_TRIAGE" if len(valid)==8 else "PARTIAL_AUTOMATED_ANALYSIS",
        "limitations": [
            "No semantic labels, character detection, or scene descriptions are produced.",
            "Scene transition count and frame differences are rough proxies, not true motion quality.",
            "Visual statistics cannot determine license provenance or third-party rights.",
            "Human review remains ideal, but no image upload is required for this report."
        ]
    }
    target = OUT / "ella_automated_content_analysis.json"
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nReport saved: {target}")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Prepare a small, attributed FineVideo sample for Ella; never starts training."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO_ID = "HuggingFaceFV/finevideo"
OUT_DIR = Path("/kaggle/working/approved-media")
MANIFEST = OUT_DIR / "finevideo_attribution_manifest.json"
MAX_CLIPS = int(os.getenv("ELLA_FINEVIDEO_MAX_CLIPS", "8"))
MAX_SCANNED = int(os.getenv("ELLA_FINEVIDEO_MAX_SCANNED", "1500"))
MAX_SOURCE_BYTES = 120 * 1024 * 1024
MAX_TOTAL_OUTPUT_BYTES = 350 * 1024 * 1024
MIN_SCENE_SECONDS = 5.0
MAX_SCENE_SECONDS = 8.0
ALLOWED_CATEGORIES = {
    "Film & Animation", "People & Blogs", "Entertainment",
    "Education", "Travel & Events", "Howto & Style",
}

def timestamp_seconds(value):
    if not value:
        return None
    try:
        parts = str(value).split(":")
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        return float(value)
    except (TypeError, ValueError):
        return None

def get_hf_token():
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    if token:
        return token
    try:
        from kaggle_secrets import UserSecretsClient
        secrets = UserSecretsClient()
        for key in ("HF_TOKEN", "HUGGINGFACE_TOKEN"):
            try:
                token = secrets.get_secret(key)
                if token:
                    return token
            except Exception:
                pass
    except Exception:
        pass
    return None

def choose_scene(meta):
    cm = meta.get("content_metadata") or {}
    scenes = cm.get("scenes") or []
    candidates = []
    for scene in scenes:
        ts = scene.get("timestamps") or {}
        start = timestamp_seconds(ts.get("start_timestamp"))
        end = timestamp_seconds(ts.get("end_timestamp"))
        if start is None or end is None or end <= start:
            continue
        duration = min(MAX_SCENE_SECONDS, end - start)
        if duration < MIN_SCENE_SECONDS:
            continue
        score = float(scene.get("dynamismScore") or 0.0)
        cast_bonus = 0.15 if scene.get("cast") else 0.0
        candidates.append((score + cast_bonus, start, duration, scene))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    _, start, duration, scene = candidates[0]
    return start, duration, scene

def main():
    if not shutil.which("ffmpeg"):
        raise SystemExit("BLOCKED: ffmpeg is not installed. No files downloaded.")
    token = get_hf_token()
    if not token:
        raise SystemExit(
            "BLOCKED: add a Kaggle Secret named HF_TOKEN after accepting FineVideo's "
            "access terms on Hugging Face. No files downloaded."
        )

    try:
        from datasets import load_dataset
    except Exception as exc:
        raise SystemExit(f"BLOCKED: datasets import failed: {exc}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted(OUT_DIR.glob("ella_finevideo_*.mp4"))
    if existing:
        print(f"Found {len(existing)} existing Ella FineVideo clips; refusing to overwrite.")
        print(f"Output: {OUT_DIR}")
        return

    print("Opening FineVideo in streaming mode; full 673 GB dataset will NOT be downloaded.")
    try:
        stream = load_dataset(REPO_ID, split="train", streaming=True, token=token)
        iterator = iter(stream)
        records = []
        total_bytes = 0
        scanned = 0
        saved = 0

        while scanned < MAX_SCANNED and saved < MAX_CLIPS:
            try:
                sample = next(iterator)
            except StopIteration:
                break
            scanned += 1
            meta = sample.get("json") or {}
            category = str(meta.get("content_parent_category") or "")
            if category not in ALLOWED_CATEGORIES:
                continue
            if int(meta.get("youtube_age_limit") or 0) > 0:
                continue
            selected = choose_scene(meta)
            if selected is None:
                continue

            video_bytes = sample.get("mp4")
            if not isinstance(video_bytes, (bytes, bytearray)) or not video_bytes:
                continue
            if len(video_bytes) > MAX_SOURCE_BYTES:
                continue

            start, duration, scene = selected
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
                tmp.write(video_bytes)
                source_path = Path(tmp.name)

            clip_name = f"ella_finevideo_{saved + 1:02d}.mp4"
            clip_path = OUT_DIR / clip_name
            command = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-ss", f"{start:.3f}", "-i", str(source_path),
                "-t", f"{duration:.3f}", "-map", "0:v:0", "-map", "0:a?",
                "-vf", "scale='min(640,iw)':-2:force_divisible_by=2,fps=12",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
                "-movflags", "+faststart", str(clip_path),
            ]
            result = subprocess.run(command, capture_output=True, text=True)
            source_path.unlink(missing_ok=True)
            if result.returncode != 0 or not clip_path.exists() or clip_path.stat().st_size == 0:
                clip_path.unlink(missing_ok=True)
                continue

            clip_size = clip_path.stat().st_size
            if total_bytes + clip_size > MAX_TOTAL_OUTPUT_BYTES:
                clip_path.unlink(missing_ok=True)
                break

            video_id = str(meta.get("original_video_filename") or "").removesuffix(".mp4")
            json_id = str(meta.get("original_json_filename") or "").removesuffix(".json")
            video_id = video_id or json_id
            source_url = f"https://www.youtube.com/watch?v={video_id}" if video_id else ""
            records.append({
                "file": clip_name,
                "source_dataset": REPO_ID,
                "source_video_url": source_url,
                "youtube_title": meta.get("youtube_title", ""),
                "youtube_channel": meta.get("youtube_channel", ""),
                "content_parent_category": category,
                "content_fine_category": meta.get("content_fine_category", ""),
                "original_license": "Creative Commons Attribution (CC BY); verify source-specific attribution",
                "attribution": f"{meta.get('youtube_channel', '')} — {meta.get('youtube_title', '')}",
                "source_video_id": video_id,
                "source_duration_seconds": meta.get("duration_seconds"),
                "clip_start_seconds": round(start, 3),
                "clip_duration_seconds": round(duration, 3),
                "scene_title": scene.get("title", ""),
                "scene_cast": scene.get("cast", []),
                "scene_description": " ".join(
                    str(a.get("description", "")) for a in (scene.get("activities") or [])
                ),
                "metadata": meta,
            })
            total_bytes += clip_size
            saved += 1
            print(f"Saved {clip_name} | {category} | {clip_size / 1024 / 1024:.1f} MiB")

        with MANIFEST.open("w", encoding="utf-8") as f:
            json.dump({
                "dataset": REPO_ID,
                "dataset_license": "CC BY; original video licenses and attribution clauses apply",
                "dataset_terms": "https://huggingface.co/datasets/HuggingFaceFV/finevideo#terms-of-use-for-finevideo",
                "clips": records,
                "counts": {"scanned": scanned, "saved": saved, "total_bytes": total_bytes},
                "training_started": False,
            }, f, ensure_ascii=False, indent=2)

        print(json.dumps({
            "decision": "PASS_SAMPLE_PREPARED_NO_TRAINING" if saved else "NO_ELIGIBLE_CLIPS_FOUND",
            "scanned": scanned,
            "clips_saved": saved,
            "total_output_mib": round(total_bytes / 1024 / 1024, 2),
            "output_dir": str(OUT_DIR),
            "manifest": str(MANIFEST),
            "training_started": False,
            "full_dataset_downloaded": False,
        }, ensure_ascii=False, indent=2))
        if not saved:
            print("No matching clips in this scan. Increase ELLA_FINEVIDEO_MAX_SCANNED only if needed.")
    except Exception as exc:
        message = str(exc)
        if "gated" in message.lower() or "401" in message or "403" in message:
            raise SystemExit(
                "ACCESS BLOCKED: open the FineVideo page, accept its access terms, "
                "then add your Hugging Face token as Kaggle Secret HF_TOKEN. "
                "No training was started."
            )
        raise

if __name__ == "__main__":
    main()

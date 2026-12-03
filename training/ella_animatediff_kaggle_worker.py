#!/usr/bin/env python3
"""Kaggle T4 worker: claim Ella video jobs, render with the cached AnimateDiff preset,
upload MP4 to the signed Cloudinary target returned by Render, and complete the job.

Uses the existing KAGGLE_LTX_WORKER_TOKEN/WORKER_TOKEN already configured on Render.
No GitHub token is needed. The legacy LTX worker is not modified or deleted.
"""
from __future__ import annotations
import os, time, json, subprocess, sys, tempfile
from pathlib import Path
import requests

API_BASE = os.environ.get("ELLA_API_BASE", "https://ella2027.onrender.com/api").rstrip("/")
TOKEN = (os.environ.get("KAGGLE_LTX_WORKER_TOKEN")
         or os.environ.get("ELLA_KAGGLE_WORKER_TOKEN")
         or os.environ.get("WORKER_TOKEN") or "").strip()
REPO = Path("/kaggle/working/ella-engine-source")
GENERATOR = REPO / "training/ella_animatediff_generate.py"
OUT = Path("/kaggle/working/ella_animatediff_jobs")
OUT.mkdir(parents=True, exist_ok=True)
HEADERS = {"Authorization": f"Bearer {TOKEN}", "X-Ella-Worker-Engine": "animatediff"}

def request(method: str, path: str, **kwargs):
    response = requests.request(method, API_BASE + path, headers=HEADERS, timeout=kwargs.pop("timeout", 90), **kwargs)
    response.raise_for_status()
    return response.json()

def render(job: dict) -> Path:
    prompt = str(job.get("prompt") or "").strip()
    if not prompt:
        raise RuntimeError("Render returned an empty scene prompt.")
    seconds = max(1, min(4, int(round(float(job.get("durationSeconds") or 4)))))
    frames = max(8, min(32, seconds * 8))
    output = OUT / f"ella_{job['id']}.mp4"
    cmd = [sys.executable, str(GENERATOR), "--prompt", prompt,
           "--frames", str(frames), "--steps", "16",
           "--width", "512", "--height", "512", "--fps", "8",
           "--output", str(output)]
    subprocess.run(cmd, check=True)
    if not output.is_file() or output.stat().st_size < 10_000:
        raise RuntimeError("AnimateDiff did not produce a valid MP4.")
    return output

def upload_video(upload: dict, video: Path) -> str:
    required = ("uploadUrl", "apiKey", "timestamp", "folder", "publicId", "signature")
    if any(not upload.get(k) for k in required):
        raise RuntimeError("Render did not provide complete signed Cloudinary upload details.")
    with video.open("rb") as stream:
        response = requests.post(upload["uploadUrl"], data={
            "api_key": upload["apiKey"], "timestamp": upload["timestamp"],
            "folder": upload["folder"], "public_id": upload["publicId"],
            "signature": upload["signature"],
        }, files={"file": (video.name, stream, "video/mp4")}, timeout=240)
    response.raise_for_status()
    result = response.json()
    url = result.get("secure_url")
    if not url:
        raise RuntimeError("Cloudinary did not return a secure video URL.")
    return url

def main():
    if not TOKEN:
        raise SystemExit("Missing worker token. Use the existing Kaggle worker secret already used by Ella; do not create or paste a new token.")
    if not GENERATOR.is_file():
        raise SystemExit(f"Missing generator: {GENERATOR}")
    health = request("GET", "/kaggle-worker/health")
    print("ELLA_WORKER_HEALTH", json.dumps(health), flush=True)
    print("AnimateDiff worker online. Keep this Kaggle cell running.", flush=True)
    while True:
        try:
            payload = request("POST", "/kaggle-worker/claim", json={})
            job = payload.get("job")
            if not job:
                time.sleep(8)
                continue
            job_id = job["id"]
            lease = job["leaseToken"]
            print("CLAIMED", job_id, flush=True)
            video = render(job)
            video_url = upload_video(job["upload"], video)
            request("POST", f"/kaggle-worker/{job_id}/complete", json={
                "leaseToken": lease, "videoUrl": video_url, "bytes": video.stat().st_size
            })
            print("ELLA_VIDEO_SAVED", job_id, video_url, flush=True)
        except requests.HTTPError as exc:
            body = exc.response.text[:1200] if exc.response is not None else str(exc)
            print("WORKER_HTTP_ERROR", body, flush=True)
            time.sleep(12)
        except Exception as exc:
            print("WORKER_JOB_ERROR", str(exc)[:1200], flush=True)
            time.sleep(8)

if __name__ == "__main__":
    main()

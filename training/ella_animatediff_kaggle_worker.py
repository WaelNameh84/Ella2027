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
REPO = Path(os.environ.get("ELLA_ENGINE_REPO", "/kaggle/working/ella-animatediff"))
GENERATOR = REPO / "training/ella_animatediff_generate.py"
OUT = Path("/kaggle/working/ella_animatediff_jobs")
CHARACTER_LORA = Path(os.environ.get("ELLA_CHARACTER_LORA", "/kaggle/working/ella_models/character_lora/pytorch_lora_weights.safetensors"))
OUT.mkdir(parents=True, exist_ok=True)
HEADERS = {"Authorization": f"Bearer {TOKEN}", "X-Ella-Worker-Engine": "animatediff"}

def request(method: str, path: str, **kwargs):
    response = requests.request(method, API_BASE + path, headers=HEADERS, timeout=kwargs.pop("timeout", 90), **kwargs)
    response.raise_for_status()
    return response.json()

def render(job: dict, job_id: str, lease: str) -> Path:
    prompt = str(job.get("prompt") or "").strip()
    if not prompt:
        raise RuntimeError("Render returned an empty scene prompt.")
    seconds = float(job.get("durationSeconds") or 4)
    if seconds < 1 or seconds > 8:
        raise RuntimeError(f"AnimateDiff T4 preset supports scene durations from 1 to 8 seconds; requested {seconds:g}s.")
    frames = max(8, min(32, int(round(seconds * 8))))
    fps = frames / seconds
    # Fit the requested project aspect ratio into the T4 512px budget instead
    # of silently rendering every project as a square.
    ratio = str(job.get("aspectRatio") or "16:9").lower().replace(" ", "")
    ratio_map = {"16:9": (512, 288), "9:16": (288, 512), "1:1": (512, 512),
                 "4:3": (512, 384), "3:4": (384, 512), "21:9": (512, 216)}
    width, height = ratio_map.get(ratio, (512, 288))
    output = OUT / f"ella_{job_id}.mp4"
    cmd = [sys.executable, str(GENERATOR), "--prompt", prompt,
           "--frames", str(frames), "--steps", "28",
           "--width", str(width), "--height", str(height), "--fps", str(fps),
           "--output", str(output)]
    reference_path = None
    if job.get("mode") == "image":
        reference_url = str(job.get("referenceImageUrl") or "")
        if not reference_url.startswith("https://"):
            raise RuntimeError("Image-to-video requires a public HTTPS reference image URL.")
        response = requests.get(reference_url, timeout=60, stream=True)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").split(";")[0].lower()
        if not content_type.startswith("image/"):
            raise RuntimeError(f"Reference URL did not return an image (content-type={content_type}).")
        image_chunks = []
        image_total = 0
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            image_total += len(chunk)
            if image_total > 20 * 1024 * 1024:
                raise RuntimeError("Reference image exceeds the 20 MB worker limit.")
            image_chunks.append(chunk)
        image_bytes = b"".join(image_chunks)
        if not image_bytes:
            raise RuntimeError("Reference image is empty.")
        reference_path = OUT / f"ella_reference_{job_id}.img"
        reference_path.write_bytes(image_bytes)
        from PIL import Image
        with Image.open(reference_path) as image_check:
            image_check.verify()
        cmd.extend(["--reference-image", str(reference_path)])
        print("ELLA_REFERENCE_IMAGE_READY", f"bytes={len(image_bytes)}", flush=True)
    if CHARACTER_LORA.is_file():
        cmd.extend(["--character-lora", str(CHARACTER_LORA)])
        print("ELLA_CHARACTER_LORA_READY", str(CHARACTER_LORA), flush=True)
    else:
        print("ELLA_CHARACTER_LORA_MISSING: base model only; identity training has not been completed in this session.", flush=True)
    print(f"ELLA_RENDER_START job={job_id} frames={frames} fps={fps:.3f} duration_target={seconds:.3f}s steps=28 size={width}x{height} aspect={ratio}", flush=True)
    process = subprocess.Popen(cmd, cwd=str(REPO))
    last_heartbeat = time.monotonic()
    while process.poll() is None:
        time.sleep(20)
        if time.monotonic() - last_heartbeat >= 60:
            try:
                request("POST", f"/kaggle-worker/{job_id}/heartbeat", json={"leaseToken": lease})
                print(f"ELLA_HEARTBEAT job={job_id}", flush=True)
            except requests.RequestException as heartbeat_exc:
                # A transient heartbeat HTTP error must not abandon the live
                # inference subprocess. Keep waiting for its actual exit code;
                # completion/failure reporting will validate the lease.
                response = getattr(heartbeat_exc, "response", None)
                status = response.status_code if response is not None else "network"
                detail = response.text[:300] if response is not None else str(heartbeat_exc)[:300]
                print(f"ELLA_HEARTBEAT_RETRY status={status} detail={detail}", flush=True)
            last_heartbeat = time.monotonic()
    if process.returncode != 0:
        raise RuntimeError(f"AnimateDiff generator exited with code {process.returncode}.")
    if not output.is_file() or output.stat().st_size < 10_000:
        raise RuntimeError("AnimateDiff did not produce a valid MP4.")
    print(f"ELLA_RENDER_DONE job={job_id} bytes={output.stat().st_size}", flush=True)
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
    idle_cycles = 0
    while True:
        job = None
        job_id = ""
        lease = ""
        try:
            payload = request("POST", "/kaggle-worker/claim", json={})
            job = payload.get("job")
            if not job:
                idle_cycles += 1
                if idle_cycles % 4 == 0:
                    print("ELLA_WAITING_FOR_ANIMATEDIFF_JOB", flush=True)
                time.sleep(8)
                continue
            idle_cycles = 0
            job_id = job["id"]
            lease = job["leaseToken"]
            print("CLAIMED", job_id, flush=True)
            try:
                video = render(job, job_id, lease)
                video_url = upload_video(job["upload"], video)
                request("POST", f"/kaggle-worker/{job_id}/complete", json={
                    "leaseToken": lease, "videoUrl": video_url, "bytes": video.stat().st_size
                })
                print("ELLA_VIDEO_SAVED", job_id, video_url, flush=True)
            except Exception as job_exc:
                message = str(job_exc)[:800]
                print("WORKER_JOB_ERROR", message, flush=True)
                try:
                    request("POST", f"/kaggle-worker/{job_id}/fail",
                            json={"leaseToken": lease, "error": message})
                    print("ELLA_JOB_MARKED_FAILED", job_id, flush=True)
                except Exception as fail_exc:
                    print("WORKER_FAIL_REPORT_ERROR", str(fail_exc)[:500], flush=True)
        except requests.HTTPError as exc:
            body = exc.response.text[:1200] if exc.response is not None else str(exc)
            print("WORKER_HTTP_ERROR", body, flush=True)
            time.sleep(12)
        except Exception as exc:
            print("WORKER_LOOP_ERROR", str(exc)[:1200], flush=True)
            time.sleep(8)

if __name__ == "__main__":
    main()

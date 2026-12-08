#!/usr/bin/env python3
"""Wan2.2 TI2V-5B Kaggle worker for Ella2027.

Run only after wael2028_v23.py has verified/downloaded the pinned ComfyUI,
GGUF, VAE, UMT5 encoder and Turbo LoRA assets. This worker starts ComfyUI,
claims only kaggle-wan22 jobs, renders via the exact v23 workflow, and uploads
the MP4 to the signed Cloudinary target supplied by Ella.
"""
from __future__ import annotations

import base64
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import requests

WORK = Path("/kaggle/working")
COMFY_DIR = WORK / "ComfyUI"
OUTPUT_DIR = WORK / "ella_wan22_jobs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

GGUF_NAME = "Wan2_2-TI2V-5B-Turbo-Q4_K_M.gguf"
TE_NAME = "umt5-xxl-encoder-Q4_K_M.gguf"
VAE_NAME = "wan2.2_vae.safetensors"
LORA_NAME = "Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors"

API_BASE = os.environ.get("ELLA_API_BASE", "https://ella2027.onrender.com/api").rstrip("/")
TOKEN = (os.environ.get("KAGGLE_LTX_WORKER_TOKEN")
         or os.environ.get("ELLA_KAGGLE_WORKER_TOKEN")
         or os.environ.get("WORKER_TOKEN") or "").strip()
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "X-Ella-Worker-Engine": "wan22",
    "Accept": "application/json",
}
COMFY = "http://127.0.0.1:8188"
FPS = 16
FRAMES_PER_SEGMENT = 49
SEGMENT_SECONDS = FRAMES_PER_SEGMENT / FPS
MAX_JOB_SECONDS = 60
NEGATIVE = "blurry, low quality, distorted anatomy, deformed face, extra limbs, duplicate subjects, flicker, jitter, watermark, text, logo, static image"


def api(method: str, path: str, *, json_body=None, timeout=90):
    response = requests.request(
        method, API_BASE + path, headers=HEADERS, json=json_body, timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def comfy_json(path: str, *, method="GET", body=None, timeout=60):
    response = requests.request(method, COMFY + path, json=body, timeout=timeout)
    response.raise_for_status()
    return response.json()


def start_comfyui():
    required = [
        COMFY_DIR / "main.py",
        COMFY_DIR / "models" / "unet" / GGUF_NAME,
        COMFY_DIR / "models" / "clip" / TE_NAME,
        COMFY_DIR / "models" / "vae" / VAE_NAME,
        COMFY_DIR / "models" / "loras" / LORA_NAME,
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError("Wan2.2 assets missing after v23 setup: " + ", ".join(missing))
    gpu = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.free,memory.total", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True, timeout=15
    ).stdout.strip()
    if not gpu:
        raise RuntimeError("No NVIDIA GPU detected.")
    print("WAN22_GPU", gpu, flush=True)

    log_path = WORK / "ella_wan22_worker_comfyui.log"
    log = open(log_path, "a", buffering=1)
    proc = subprocess.Popen(
        [sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8188",
         "--lowvram", "--dont-print-server"],
        cwd=str(COMFY_DIR), stdout=log, stderr=subprocess.STDOUT
    )
    deadline = time.time() + 300
    while time.time() < deadline:
        if proc.poll() is not None:
            log.close()
            raise RuntimeError(f"ComfyUI exited during worker startup. Inspect {log_path}")
        try:
            info = comfy_json("/object_info", timeout=10)
            needed = ["UnetLoaderGGUF", "CLIPLoaderGGUF", "VAELoader",
                      "CLIPTextEncode", "WanImageToVideo", "KSampler",
                      "VAEDecode", "VHS_VideoCombine", "LoraLoaderModelOnly",
                      "ModelSamplingSD3", "LoadImage", "EmptyImage"]
            absent = [name for name in needed if name not in info]
            if absent:
                raise RuntimeError("Missing ComfyUI nodes: " + ", ".join(absent))
            return proc, log, info
        except requests.RequestException:
            time.sleep(3)
    proc.terminate()
    log.close()
    raise RuntimeError("ComfyUI API did not become ready within 300 seconds.")


def download_reference(url: str, job_id: str, data_url: str = "") -> str:
    if data_url:
        if not data_url.startswith("data:image/") or "," not in data_url:
            raise RuntimeError("Ella supplied an invalid reference image data URL.")
        header, encoded = data_url.split(",", 1)
        content_type = header[5:].split(";", 1)[0].lower()
        if content_type not in ("image/jpeg", "image/png", "image/webp"):
            raise RuntimeError("Reference image type must be JPEG, PNG, or WebP.")
        try:
            image_bytes = base64.b64decode(encoded, validate=True)
        except Exception as exc:
            raise RuntimeError("Reference image data is not valid base64.") from exc
    elif url:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https":
            raise RuntimeError("Reference image URL must use HTTPS.")
        response = requests.get(url, timeout=60)
        response.raise_for_status()
        image_bytes = response.content
        content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
    else:
        return ""
    if not image_bytes or len(image_bytes) > 20 * 1024 * 1024:
        raise RuntimeError("Reference image is empty or exceeds 20 MB.")
    suffix = ".png" if content_type == "image/png" else ".webp" if content_type == "image/webp" else ".jpg"
    name = f"ella_ref_{job_id}{suffix}"
    uploaded = requests.post(
        COMFY + "/upload/image",
        files={"image": (name, image_bytes, content_type or "image/jpeg")},
        data={"type": "input", "overwrite": "true"},
        timeout=60,
    )
    uploaded.raise_for_status()
    result = uploaded.json()
    actual = result.get("name")
    if not isinstance(actual, str) or not actual:
        raise RuntimeError("ComfyUI did not confirm the uploaded reference image.")
    return actual


def build_workflow(prompt: str, width: int, height: int, frames: int,
                   prefix: str, image_name: str | None):
    if image_name:
        image_node = {"class_type": "LoadImage", "inputs": {"image": image_name}}
    else:
        image_node = {"class_type": "EmptyImage", "inputs": {
            "width": width, "height": height, "batch_size": 1, "color": 0
        }}
    workflow = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": GGUF_NAME}},
        "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": TE_NAME, "type": "wan"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_NAME}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": NEGATIVE}},
        "6": image_node,
        "7": {"class_type": "WanImageToVideo", "inputs": {
            "positive": ["4", 0], "negative": ["5", 0], "vae": ["3", 0],
            "start_image": ["6", 0], "width": width, "height": height,
            "length": frames, "batch_size": 1
        }},
        "8": {"class_type": "KSampler", "inputs": {
            "model": ["12", 0], "positive": ["7", 0], "negative": ["7", 1],
            "latent_image": ["7", 2], "seed": random.randint(1, 2**31 - 1),
            "steps": 4, "cfg": 1.0, "sampler_name": "euler",
            "scheduler": "simple", "denoise": 1.0
        }},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "VHS_VideoCombine", "inputs": {
            "images": ["9", 0], "frame_rate": FPS, "loop_count": 0,
            "filename_prefix": prefix, "format": "video/h264-mp4",
            "pix_fmt": "yuv420p", "crf": 19, "save_metadata": True
        }},
        "11": {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": ["1", 0], "lora_name": LORA_NAME, "strength_model": 0.6
        }},
        "12": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["11", 0], "shift": 8.0}},
    }
    # Fail before enqueue if the installed node contracts differ from the
    # workflow graph; never submit a partially compatible graph.
    info = comfy_json("/object_info", timeout=30)
    for node_id, node in workflow.items():
        spec = info.get(node["class_type"], {}).get("input", {})
        required = set(spec.get("required", {}))
        supplied = set(node["inputs"])
        missing = required - supplied
        if missing:
            raise RuntimeError(
                f"ComfyUI workflow mismatch at {node['class_type']} node {node_id}: "
                f"missing required inputs {sorted(missing)}"
            )
        for name, value in node["inputs"].items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                if value[0] not in workflow:
                    raise RuntimeError(f"Workflow link {node_id}.{name} points to missing node {value[0]}")
    return workflow


def wait_for_video(prompt_id: str, timeout=1800) -> Path:
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = comfy_json("/history/" + urllib.parse.quote(prompt_id), timeout=20)
        entry = history.get(prompt_id)
        if entry:
            status = entry.get("status", {})
            if status.get("status_str") in ("error", "cancelled"):
                raise RuntimeError("ComfyUI generation failed: " + json.dumps(status)[:1200])
            if status.get("completed") and entry.get("outputs"):
                outputs = entry["outputs"]
                candidates = []
                for output in outputs.values():
                    for field in ("videos", "gifs", "images"):
                        values = output.get(field, [])
                        if isinstance(values, list):
                            candidates.extend(item for item in values if isinstance(item, dict))
                candidate = next((item for item in candidates
                                  if str(item.get("filename", "")).lower().endswith(".mp4")), None)
                if not candidate:
                    raise RuntimeError("ComfyUI completed but produced no MP4 in history.")
                response = requests.get(COMFY + "/view", params={
                    "filename": candidate["filename"],
                    "subfolder": candidate.get("subfolder", ""),
                    "type": candidate.get("type", "output")
                }, timeout=180)
                response.raise_for_status()
                target = OUTPUT_DIR / f"{prompt_id}.mp4"
                target.write_bytes(response.content)
                if target.stat().st_size < 50_000:
                    raise RuntimeError("ComfyUI output is unexpectedly small.")
                return target
        time.sleep(4)
    raise TimeoutError("Wan2.2 generation timed out.")


def render(job: dict, comfy_proc) -> Path:
    prompt = str(job.get("prompt") or "").strip()
    if not prompt:
        raise RuntimeError("Ella returned an empty scene prompt.")
    seconds = float(job.get("durationSeconds") or 3)
    if not 1 <= seconds <= MAX_JOB_SECONDS:
        raise RuntimeError(f"Requested scene duration must be between 1 and {MAX_JOB_SECONDS} seconds.")
    ratio = str(job.get("aspectRatio") or "16:9")
    width, height = (480, 832) if ratio in ("9:16", "3:4") else ((832, 480) if ratio == "16:9" else (640, 640))
    image_name = download_reference(
        str(job.get("referenceImageUrl") or ""), str(job["id"]),
        str(job.get("referenceImageDataUrl") or "")
    )
    pieces = []
    remaining = seconds
    segment = 0
    while remaining > 0.01:
        if comfy_proc.poll() is not None:
            raise RuntimeError("ComfyUI stopped during generation.")
        segment_seconds = min(SEGMENT_SECONDS, remaining)
        frames = max(17, min(FRAMES_PER_SEGMENT, int(round(segment_seconds * FPS)) + 1))
        segment_prompt = prompt
        if segment:
            segment_prompt += " Continue the same scene naturally; preserve character identity, clothing, location, lighting, and camera continuity from the reference."
        prefix = f"ella_wan22_{job['id']}_{segment:02d}"
        workflow = build_workflow(segment_prompt, width, height, frames, prefix, image_name or None)
        queued = comfy_json("/prompt", method="POST", body={"prompt": workflow, "client_id": "ella2027-wan22"}, timeout=90)
        prompt_id = queued.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise RuntimeError("ComfyUI did not return a valid prompt_id: " + json.dumps(queued)[:1200])
        clip = wait_for_video(prompt_id)
        pieces.append(clip)
        remaining -= segment_seconds
        segment += 1
    final = OUTPUT_DIR / f"ella_{job['id']}_final.mp4"
    if len(pieces) == 1:
        subprocess.run(["ffmpeg", "-y", "-i", str(pieces[0]), "-t", str(seconds),
                        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(final)], check=True,
                       capture_output=True, text=True, timeout=300)
    else:
        listing = OUTPUT_DIR / f"concat_{job['id']}.txt"
        listing.write_text("\n".join(f"file '{p.as_posix()}'" for p in pieces))
        joined = OUTPUT_DIR / f"joined_{job['id']}.mp4"
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c", "copy", str(joined)], check=True, capture_output=True,
                       text=True, timeout=300)
        subprocess.run(["ffmpeg", "-y", "-i", str(joined), "-t", str(seconds),
                        "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(final)], check=True,
                       capture_output=True, text=True, timeout=300)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "json", str(final)],
                           check=True, capture_output=True, text=True, timeout=30)
    duration = float(json.loads(probe.stdout).get("format", {}).get("duration", 0))
    if abs(duration - seconds) > 0.5 or final.stat().st_size < 50_000:
        raise RuntimeError(f"Final MP4 verification failed: duration={duration}, bytes={final.stat().st_size}")
    if final.stat().st_size > 100 * 1024 * 1024:
        raise RuntimeError("Generated MP4 exceeds the 100 MB Cloudinary worker limit.")
    return final


def upload_video(upload: dict, video: Path) -> str:
    required = ("uploadUrl", "apiKey", "timestamp", "folder", "publicId", "signature")
    if any(not upload.get(key) for key in required):
        raise RuntimeError("Ella did not provide all signed Cloudinary upload fields.")
    with video.open("rb") as stream:
        response = requests.post(upload["uploadUrl"], data={
            "api_key": upload["apiKey"], "timestamp": upload["timestamp"],
            "folder": upload["folder"], "public_id": upload["publicId"],
            "signature": upload["signature"],
        }, files={"file": (video.name, stream, "video/mp4")}, timeout=300)
    response.raise_for_status()
    result = response.json()
    url = result.get("secure_url")
    if not isinstance(url, str) or not url.startswith("https://res.cloudinary.com/"):
        raise RuntimeError("Cloudinary did not return a trusted secure video URL.")
    return url


def heartbeat(job_id: str, lease: str, stop: threading.Event):
    while not stop.wait(45):
        try:
            api("POST", f"/kaggle-worker/{job_id}/heartbeat", json_body={"leaseToken": lease}, timeout=20)
        except Exception as exc:
            print("HEARTBEAT_ERROR", str(exc)[:500], flush=True)


def process_job(job: dict, comfy_proc):
    job_id = str(job["id"])
    lease = str(job["leaseToken"])
    stop = threading.Event()
    beat = threading.Thread(target=heartbeat, args=(job_id, lease, stop), daemon=True)
    beat.start()
    try:
        print("WAN22_CLAIMED", job_id, flush=True)
        video = render(job, comfy_proc)
        video_url = upload_video(job["upload"], video)
        api("POST", f"/kaggle-worker/{job_id}/complete", json_body={
            "leaseToken": lease, "videoUrl": video_url, "bytes": video.stat().st_size
        }, timeout=60)
        print("WAN22_SAVED", job_id, video_url, flush=True)
    except Exception as exc:
        message = str(exc)[:800]
        print("WAN22_JOB_FAILED", job_id, message, flush=True)
        try:
            api("POST", f"/kaggle-worker/{job_id}/fail", json_body={
                "leaseToken": lease, "error": message
            }, timeout=60)
        except Exception as report_exc:
            print("WAN22_FAIL_REPORT_ERROR", str(report_exc)[:500], flush=True)
    finally:
        stop.set()
        beat.join(timeout=3)


def main():
    if not TOKEN:
        raise SystemExit("Missing Kaggle secret KAGGLE_LTX_WORKER_TOKEN.")
    health = api("GET", "/kaggle-worker/health")
    if health.get("status") != "ok" or health.get("storage") is not True:
        raise SystemExit("Ella worker health or Cloudinary storage check failed: " + json.dumps(health))
    comfy_proc, log, _ = start_comfyui()
    print("ELLA_WAN22_WORKER_READY", json.dumps({
        "engine": "kaggle-wan22", "model": "Wan2.2-TI2V-5B-Turbo-Q4_K_M",
        "lora": LORA_NAME, "comfyui": COMFY, "api": API_BASE
    }), flush=True)
    try:
        while True:
            if comfy_proc.poll() is not None:
                raise RuntimeError("ComfyUI exited; worker stopped rather than claiming jobs without a GPU engine.")
            try:
                payload = api("POST", "/kaggle-worker/claim", json_body={}, timeout=60)
                job = payload.get("job")
                if not job:
                    time.sleep(8)
                    continue
                process_job(job, comfy_proc)
            except requests.HTTPError as exc:
                body = exc.response.text[:1200] if exc.response is not None else str(exc)
                print("ELLA_API_HTTP_ERROR", body, flush=True)
                time.sleep(12)
            except Exception as exc:
                print("ELLA_WORKER_LOOP_ERROR", str(exc)[:1200], flush=True)
                time.sleep(10)
    finally:
        comfy_proc.terminate()
        try:
            comfy_proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            comfy_proc.kill()
        log.close()


if __name__ == "__main__":
    main()

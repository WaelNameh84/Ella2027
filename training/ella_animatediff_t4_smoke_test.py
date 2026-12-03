#!/usr/bin/env python3
"""One-shot AnimateDiff FP16 inference smoke test for a Kaggle Tesla T4.

This is an inference compatibility test only. It does not train, fine-tune,
modify the selected 40 clips, or upload generated media.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

BASE_MODEL = "Lykon/dreamshaper-8"
MOTION_ADAPTER = "guoyww/animatediff-motion-adapter-v1-5-2"
ROOT = Path("/kaggle/working/ella_animatediff_test")
CACHE = Path("/tmp/ella_model_cache")
OUT = ROOT / "ella_animatediff_t4_smoke_test.mp4"
REPORT = ROOT / "ella_animatediff_t4_smoke_test.json"

def fail(message: str) -> None:
    raise SystemExit("ELLA_SMOKE_TEST_BLOCKED: " + message)

def disk_free_gib(path: Path) -> float:
    return shutil.disk_usage(path).free / (1024 ** 3)

def main() -> None:
    try:
        import torch
    except Exception as exc:
        fail(f"PyTorch import failed: {exc}")

    if not torch.cuda.is_available():
        fail("CUDA is unavailable. Select a Kaggle GPU accelerator and rerun.")

    gpu = torch.cuda.get_device_properties(0)
    free_vram, total_vram = torch.cuda.mem_get_info(0)
    if total_vram < 10 * 1024**3:
        fail(f"GPU VRAM is below 10 GiB: {total_vram / 1024**3:.2f} GiB.")

    ROOT.mkdir(parents=True, exist_ok=True)

    # Store multi-GB weights on Kaggle temporary storage, not working quota.
    old_cache = Path("/kaggle/working/ella_model_cache")
    if old_cache.exists() and not CACHE.exists():
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        print("Moving existing model cache to /tmp to free working storage...")
        shutil.move(str(old_cache), str(CACHE))
    CACHE.mkdir(parents=True, exist_ok=True)

    free_disk = disk_free_gib(Path("/tmp"))
    if free_disk < 8.0:
        fail(f"Only {free_disk:.2f} GiB free on /tmp; need at least 8 GiB for model cache and temporary files.")
    print(f"Model-cache volume free: {free_disk:.2f} GiB (/tmp)")

    try:
        from huggingface_hub import snapshot_download
        from diffusers import AnimateDiffPipeline, DDIMScheduler, MotionAdapter
        from diffusers.utils import export_to_video
    except Exception as exc:
        fail(f"Required libraries are missing or incompatible. Install diffusers, transformers, accelerate, huggingface_hub, safetensors, imageio and imageio-ffmpeg first. Details: {exc}")

    print(f"GPU: {gpu.name} | VRAM: {total_vram / 1024**3:.2f} GiB")
    print(f"Disk free before model load: {free_disk:.2f} GiB")
    print("Downloading only FP16 model components; safety checker and full-precision weights are excluded.")

    started = time.time()
    base_dir = snapshot_download(
        repo_id=BASE_MODEL,
        cache_dir=str(CACHE),
        allow_patterns=[
            "model_index.json",
            "scheduler/*",
            "tokenizer/*",
            "text_encoder/config.json",
            "text_encoder/model.fp16.safetensors",
            "unet/config.json",
            "unet/diffusion_pytorch_model.fp16.safetensors",
            "vae/config.json",
            "vae/diffusion_pytorch_model.fp16.safetensors",
        ],
    )

    # The base model advertises optional safety components that this
    # AnimateDiff pipeline does not use. Remove them from the local index,
    # preventing Transformers from looking for a missing preprocessor config.
    model_index_path = Path(base_dir) / "model_index.json"
    model_index = json.loads(model_index_path.read_text(encoding="utf-8"))
    for optional_component in ("feature_extractor", "safety_checker"):
        model_index.pop(optional_component, None)
    model_index_path.write_text(json.dumps(model_index, indent=2), encoding="utf-8")

    adapter = MotionAdapter.from_pretrained(
        MOTION_ADAPTER,
        torch_dtype=torch.float16,
        variant="fp16",
        use_safetensors=True,
        cache_dir=str(CACHE),
    )

    pipe = AnimateDiffPipeline.from_pretrained(
        base_dir,
        motion_adapter=adapter,
        torch_dtype=torch.float16,
        variant="fp16",
        use_safetensors=True,
        local_files_only=True,
    )
    pipe.scheduler = DDIMScheduler.from_config(
        pipe.scheduler.config,
        clip_sample=False,
        beta_schedule="linear",
        timestep_spacing="linspace",
        steps_offset=1,
    )
    pipe.enable_vae_slicing()
    pipe.enable_vae_tiling()
    pipe.enable_model_cpu_offload()

    prompt = (
        "cinematic fantasy film shot, a lone traveler walking through an ancient "
        "pine forest at dawn, gentle natural body movement, subtle drifting mist, "
        "coherent camera motion, detailed environment, dramatic soft lighting"
    )
    negative = "flicker, jitter, deformed anatomy, duplicate people, text, watermark, low quality"
    with torch.inference_mode():
        result = pipe(
            prompt=prompt,
            negative_prompt=negative,
            num_frames=16,
            height=512,
            width=512,
            num_inference_steps=8,
            guidance_scale=5.0,
            generator=torch.Generator(device="cpu").manual_seed(20261203),
        )

    frames = result.frames[0]
    export_to_video(frames, str(OUT), fps=8)
    elapsed = round(time.time() - started, 2)
    if not OUT.is_file() or OUT.stat().st_size < 10_000:
        fail("Pipeline returned but MP4 output is missing or unexpectedly small.")

    report = {
        "status": "inference_smoke_test_passed",
        "training_started": False,
        "dataset_modified": False,
        "weights_uploaded": False,
        "base_model": BASE_MODEL,
        "base_model_license": "creativeml-openrail-m",
        "motion_adapter": MOTION_ADAPTER,
        "motion_adapter_license": "not verified from the model card; do not redistribute its weights until checked",
        "gpu": gpu.name,
        "vram_total_gib": round(total_vram / 1024**3, 2),
        "frames": len(frames),
        "resolution": "512x512",
        "steps": 8,
        "fps": 8,
        "elapsed_seconds_including_downloads_and_load": elapsed,
        "output_mp4": str(OUT),
        "output_bytes": OUT.stat().st_size,
        "loader_fix": "Optional safety-checker and feature-extractor entries were removed from the local Diffusers model index; no safety model is loaded.",
        "next_step": "Only after this inference test passes, prepare a separately gated small adapter-training experiment. Do not train the full motion module on 40 clips.",
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("VIDEO:", OUT)
    print("REPORT:", REPORT)

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Generate a prompt-driven Ella video with the cached AnimateDiff T4 model.

Inference only: no training, dataset edits, or model-weight uploads.
"""
from __future__ import annotations
import argparse, json, shutil, time
from pathlib import Path

BASE_MODEL = "Lykon/dreamshaper-8"
VAE_MODEL = "stabilityai/sd-vae-ft-mse"
MOTION_ADAPTER = "guoyww/animatediff-motion-adapter-v1-5-2"
CACHE = Path("/tmp/ella_model_cache")
DEFAULT_OUT = Path("/kaggle/working/ella_generated")

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True, help="Describe the video shot in English.")
    ap.add_argument("--negative", default="flicker, jitter, deformed anatomy, duplicate people, text, watermark, low quality")
    ap.add_argument("--frames", type=int, default=16)
    ap.add_argument("--steps", type=int, default=28)
    ap.add_argument("--width", type=int, default=512)
    ap.add_argument("--height", type=int, default=512)
    ap.add_argument("--fps", type=float, default=8.0)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--character-lora", type=Path, default=Path("/kaggle/working/ella_models/character_lora/pytorch_lora_weights.safetensors"))
    ap.add_argument("--lora-scale", type=float, default=0.85)
    ap.add_argument("--reference-image", type=Path, default=None)
    ap.add_argument("--ip-adapter-scale", type=float, default=0.65)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUT / "ella_video.mp4")
    args = ap.parse_args()

    if args.frames < 8 or args.frames > 32:
        ap.error("--frames must be between 8 and 32 for this T4 preset")
    if args.steps < 12 or args.steps > 32:
        ap.error("--steps must be between 12 and 32 for acceptable image detail")
    if args.width % 8 or args.height % 8 or min(args.width, args.height) < 256 or max(args.width, args.height) > 512:
        ap.error("width and height must be multiples of 8, between 256 and 512 on T4")
    if args.fps < 4 or args.fps > 24:
        ap.error("--fps must be between 4 and 24")

    import torch
    if not torch.cuda.is_available():
        raise SystemExit("ELLA_GENERATION_BLOCKED: Kaggle GPU is not active.")
    gpu = torch.cuda.get_device_properties(0)
    if gpu.total_memory < 10 * 1024**3:
        raise SystemExit("ELLA_GENERATION_BLOCKED: this preset requires at least 10 GiB VRAM.")

    from huggingface_hub import snapshot_download
    from diffusers import AnimateDiffPipeline, AutoencoderKL, DDIMScheduler, MotionAdapter
    from diffusers.utils import export_to_video

    print("ELLA_LOAD_BASE_MODEL", flush=True)
    base_dir = snapshot_download(
        repo_id=BASE_MODEL, cache_dir=str(CACHE), local_files_only=True,
        allow_patterns=[
            "model_index.json", "scheduler/*", "tokenizer/*", "feature_extractor/*",
            "text_encoder/config.json", "text_encoder/model.fp16.safetensors",
            "unet/config.json", "unet/diffusion_pytorch_model.fp16.safetensors",
            "vae/config.json", "vae/diffusion_pytorch_model.fp16.safetensors",
        ],
    )
    print("ELLA_LOAD_MOTION_ADAPTER", flush=True)
    adapter = MotionAdapter.from_pretrained(
        MOTION_ADAPTER, torch_dtype=torch.float16, variant="fp16",
        use_safetensors=True, cache_dir=str(CACHE), local_files_only=True,
    )
    print("ELLA_BUILD_PIPELINE", flush=True)
    pipe = AnimateDiffPipeline.from_pretrained(
        base_dir, motion_adapter=adapter, torch_dtype=torch.float16,
        variant="fp16", use_safetensors=True, local_files_only=True,
    )
    # Replace the DreamShaper checkpoint's half-precision VAE with the
    # standard full-precision SD1.5 MSE VAE. Casting FP16 weights to FP32
    # cannot recover precision already lost in the checkpoint.
    vae_dir = snapshot_download(
        repo_id=VAE_MODEL, cache_dir=str(CACHE), local_files_only=True,
        allow_patterns=["config.json", "diffusion_pytorch_model.safetensors"],
    )
    pipe.vae = AutoencoderKL.from_pretrained(
        vae_dir, torch_dtype=torch.float32, use_safetensors=True,
        local_files_only=True,
    )
    # AnimateDiff denoises in FP16; cast only at the VAE decode boundary.
    _original_decode_latents = pipe.decode_latents
    def _decode_latents_fp32(latents, decode_chunk_size=None):
        latents = latents.to(dtype=pipe.vae.post_quant_conv.weight.dtype)
        return _original_decode_latents(latents, decode_chunk_size)
    pipe.decode_latents = _decode_latents_fp32
    print(
        f"ELLA_VAE_LOADED model={VAE_MODEL} dtype={pipe.vae.post_quant_conv.weight.dtype} "
        f"latent_channels={pipe.vae.config.latent_channels}",
        flush=True,
    )
    if args.reference_image is not None:
        if not args.reference_image.is_file():
            raise SystemExit(f"ELLA_GENERATION_BLOCKED: reference image not found: {args.reference_image}")
        from PIL import Image
        with Image.open(args.reference_image) as ref_check:
            ref_check.verify()
        print("ELLA_LOAD_IP_ADAPTER", flush=True)
        ip_dir = snapshot_download(
            repo_id="h94/IP-Adapter", cache_dir=str(CACHE), local_files_only=True,
            allow_patterns=["models/ip-adapter_sd15.bin", "models/image_encoder/*", "models/image_encoder/**", "models/image_encoder/config.json"],
        )
        pipe.load_ip_adapter(ip_dir, subfolder="models", weight_name="ip-adapter_sd15.bin")
        pipe.set_ip_adapter_scale(max(0.0, min(1.0, args.ip_adapter_scale)))
    if args.character_lora.is_file():
        print(f"ELLA_LOAD_CHARACTER_LORA path={args.character_lora}", flush=True)
        pipe.load_lora_weights(
            str(args.character_lora.parent),
            weight_name=args.character_lora.name,
            adapter_name="ella-character",
        )
        pipe.set_adapters(["ella-character"], adapter_weights=[max(0.0, min(1.5, args.lora_scale))])
    else:
        print("ELLA_CHARACTER_LORA_NOT_FOUND: using base model without identity LoRA", flush=True)

    pipe.scheduler = DDIMScheduler.from_config(
        pipe.scheduler.config, clip_sample=False, beta_schedule="linear",
        timestep_spacing="linspace", steps_offset=1,
    )
    pipe.enable_vae_slicing()
    pipe.enable_vae_tiling()
    pipe.enable_model_cpu_offload()
    print("ELLA_PIPELINE_READY", flush=True)

    # CLIP in Stable Diffusion 1.5 accepts at most 77 tokens. App-generated
    # scene descriptions can be much longer; truncate explicitly before
    # encoding so CLIP never receives an overlength sequence.
    clip_limit = min(int(getattr(pipe.tokenizer, "model_max_length", 77)), 77)
    prompt_tokens = pipe.tokenizer(
        args.prompt, truncation=True, max_length=clip_limit,
        padding=False, return_tensors=None,
    )["input_ids"]
    prompt_used = pipe.tokenizer.decode(prompt_tokens, skip_special_tokens=True)
    negative_tokens = pipe.tokenizer(
        args.negative, truncation=True, max_length=clip_limit,
        padding=False, return_tensors=None,
    )["input_ids"]
    negative_used = pipe.tokenizer.decode(negative_tokens, skip_special_tokens=True)
    print(
        f"ELLA_PROMPT_GUARD original_tokens={len(pipe.tokenizer(args.prompt, truncation=False)['input_ids'])} "
        f"used_tokens={len(prompt_tokens)} clip_limit={clip_limit}",
        flush=True,
    )

    reference_image = None
    if args.reference_image is not None:
        from PIL import Image
        reference_image = Image.open(args.reference_image).convert("RGB")
        reference_image = reference_image.resize((args.width, args.height), Image.Resampling.LANCZOS)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    print(f"ELLA_INFERENCE_START frames={args.frames} steps={args.steps} resolution={args.width}x{args.height}", flush=True)
    with torch.inference_mode():
        result = pipe(
            prompt=prompt_used, negative_prompt=negative_used,
            num_frames=args.frames, height=args.height, width=args.width,
            num_inference_steps=args.steps, guidance_scale=7.0,
            generator=torch.Generator(device="cpu").manual_seed(args.seed),
            **({"ip_adapter_image": reference_image} if reference_image is not None else {}),
        )
    print("ELLA_INFERENCE_DONE; validating decoded frames", flush=True)
    import numpy as np
    frame_stats = []
    for index, frame in enumerate(result.frames[0]):
        arr = np.asarray(frame.convert("RGB"), dtype=np.uint8)
        if arr.size == 0:
            raise SystemExit(f"ELLA_GENERATION_FAILED: frame {index} is empty.")
        spread = int(arr.max()) - int(arr.min())
        std = float(arr.std())
        frame_stats.append({"frame": index, "min": int(arr.min()), "max": int(arr.max()),
                            "std": round(std, 2), "range": spread})
    mean_std = float(np.mean([x["std"] for x in frame_stats]))
    min_range = min(x["range"] for x in frame_stats)
    print(f"ELLA_FRAME_VALIDATION mean_std={mean_std:.2f} min_range={min_range}", flush=True)
    # Reject only genuinely collapsed/near-constant frames. A std of 7-8
    # with a usable tonal range is low-contrast, but is not an empty frame;
    # let it reach the user's studio so it can be reviewed rather than
    # incorrectly converting a completed render into a failed job.
    if mean_std < 4.0 or min_range < 16:
        raise SystemExit(
            "ELLA_GENERATION_FAILED: decoded frames are effectively constant; "
            "video upload blocked because the output contains no usable visual content."
        )
    export_to_video(result.frames[0], str(args.output), fps=args.fps)
    if not args.output.is_file() or args.output.stat().st_size < 10_000:
        raise SystemExit("ELLA_GENERATION_FAILED: MP4 output missing or too small.")
    report = {
        "status": "video_generated", "training_started": False,
        "character_lora": str(args.character_lora) if args.character_lora.is_file() else None,
        "character_lora_scale": args.lora_scale if args.character_lora.is_file() else None,
        "reference_image": str(args.reference_image) if args.reference_image else None,
        "ip_adapter_scale": args.ip_adapter_scale if args.reference_image else None,
        "gpu": gpu.name, "base_model": BASE_MODEL,
        "motion_adapter": MOTION_ADAPTER, "prompt": args.prompt,
        "prompt_used": prompt_used, "clip_token_limit": clip_limit,
        "frames": args.frames, "resolution": f"{args.width}x{args.height}",
        "steps": args.steps, "fps": args.fps, "seed": args.seed,
        "vae_model": VAE_MODEL, "vae_dtype": "float32", "frame_validation_mean_std": round(mean_std, 2),
        "frame_validation_min_range": min_range,
        "elapsed_seconds": round(time.time() - started, 2),
        "output_mp4": str(args.output), "output_bytes": args.output.stat().st_size,
    }
    report_path = args.output.with_suffix(".json")
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("VIDEO:", args.output)
    print("REPORT:", report_path)

if __name__ == "__main__":
    main()

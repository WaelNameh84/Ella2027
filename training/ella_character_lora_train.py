#!/usr/bin/env python3
"""Train an Ella identity LoRA for the SD1.5 base used by the AnimateDiff worker.

Requires 5+ consented reference images in one directory. The resulting LoRA is
compatible with the DreamShaper-8 SD1.5 base and is loaded by the video generator.
This script does not claim that a model is trained until the output file exists.
"""
from __future__ import annotations
import argparse, os, subprocess, sys
from pathlib import Path

def run(cmd: list[str]) -> None:
    print("ELLA_LORA_CMD", " ".join(map(str, cmd)), flush=True)
    subprocess.run(cmd, check=True)

def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--images", type=Path, default=Path("/kaggle/working/ella_training_images"))
    p.add_argument("--output", type=Path, default=Path("/kaggle/working/ella_models/character_lora"))
    p.add_argument("--instance-prompt", default="photo of ella_person, same person, consistent facial identity")
    p.add_argument("--steps", type=int, default=600)
    p.add_argument("--rank", type=int, default=8)
    p.add_argument("--resolution", type=int, default=512)
    p.add_argument("--base-model", default="Lykon/dreamshaper-8")
    p.add_argument("--diffusers-repo", type=Path, default=Path("/kaggle/working/diffusers"))
    args = p.parse_args()

    if args.steps < 100 or args.steps > 2000:
        p.error("--steps must be between 100 and 2000")
    if args.rank not in (4, 8, 16, 32):
        p.error("--rank must be 4, 8, 16, or 32")
    images = [x for x in args.images.rglob("*") if x.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
    if len(images) < 5:
        raise SystemExit(
            f"ELLA_LORA_BLOCKED: found {len(images)} usable images in {args.images}; "
            "identity training requires at least 5 varied, clear reference images. "
            "No fake or placeholder LoRA will be created."
        )
    try:
        from PIL import Image
        for path in images:
            with Image.open(path) as im:
                im.verify()
    except Exception as exc:
        raise SystemExit(f"ELLA_LORA_BLOCKED: invalid training image: {exc}")

    import torch
    if not torch.cuda.is_available():
        raise SystemExit("ELLA_LORA_BLOCKED: CUDA GPU is not active.")
    if torch.cuda.get_device_properties(0).total_memory < 10 * 1024**3:
        raise SystemExit("ELLA_LORA_BLOCKED: this SD1.5 LoRA preset requires at least 10 GiB VRAM.")

    from huggingface_hub import snapshot_download
    base_dir = snapshot_download(
        repo_id=args.base_model, cache_dir="/tmp/ella_model_cache",
        local_files_only=True,
        allow_patterns=["model_index.json", "scheduler/*", "tokenizer/*",
                        "text_encoder/config.json", "text_encoder/*.safetensors",
                        "unet/config.json", "unet/*.safetensors",
                        "vae/config.json", "vae/*.safetensors"],
    )
    repo = args.diffusers_repo
    if not (repo / "examples/dreambooth/train_dreambooth_lora.py").is_file():
        if repo.exists():
            import shutil
            shutil.rmtree(repo)
        run(["git", "clone", "--depth", "1", "--branch", "v0.35.1", "https://github.com/huggingface/diffusers.git", str(repo)])
    trainer = repo / "examples/dreambooth/train_dreambooth_lora.py"
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", "/tmp/ella_model_cache/hf")
    command = [
        sys.executable, str(trainer),
        "--pretrained_model_name_or_path", str(base_dir),
        "--instance_data_dir", str(args.images),
        "--output_dir", str(args.output),
        "--instance_prompt", args.instance_prompt,
        "--resolution", str(args.resolution),
        "--train_batch_size", "1",
        "--gradient_accumulation_steps", "1",
        "--gradient_checkpointing",
        "--learning_rate", "1e-4",
        "--lr_scheduler", "constant",
        "--lr_warmup_steps", "0",
        "--max_train_steps", str(args.steps),
        "--checkpointing_steps", str(max(100, args.steps // 3)),
        "--rank", str(args.rank),
        "--mixed_precision", "fp16",
        "--use_8bit_adam",
        "--dataloader_num_workers", "0",
        "--report_to", "none",
    ]
    run(command)
    weights = args.output / "pytorch_lora_weights.safetensors"
    if not weights.is_file() or weights.stat().st_size < 100_000:
        raise SystemExit("ELLA_LORA_FAILED: trainer exited without a valid LoRA safetensors file.")
    print(f"ELLA_LORA_TRAINED path={weights} bytes={weights.stat().st_size} images={len(images)} steps={args.steps}", flush=True)

if __name__ == "__main__":
    main()

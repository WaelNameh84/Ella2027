# Ella AnimateDiff full Kaggle engine

This branch packages the AnimateDiff SD1.5 inference worker with an optional Ella identity LoRA training stage.

## What this is
- Base image model: `Lykon/dreamshaper-8` (SD 1.5 family).
- Motion module: `guoyww/animatediff-motion-adapter-v1-5-2`.
- FP32 SD1.5 VAE to avoid the washed-out FP16 decode path seen in earlier runs.
- Optional identity LoRA trained against the exact same base model, then loaded by the generator.
- Image-to-video uses Diffusers' native `AnimateDiffVideoToVideoPipeline` with the supplied reference image repeated as the conditioning clip; no separate IP-Adapter download is required.
- Worker is routed separately as `kaggle-animatediff`; it must not be queued as `kaggle-ltx`.

## Identity training requirements
Place at least five clear, varied reference images of the same character in:
`/kaggle/working/ella_training_images`

Run:
```bash
python training/ella_character_lora_train.py --images /kaggle/working/ella_training_images
```

The output is:
`/kaggle/working/ella_models/character_lora/pytorch_lora_weights.safetensors`

The training script intentionally refuses to produce a fake/empty LoRA if the dataset is missing or invalid. A trained LoRA is a binary artifact created by running the training process on a real GPU; it cannot be honestly fabricated or pre-committed from source code.

## Important limits
- A T4 inference smoke test and a completed real Ella job are still required before describing this provider as production-verified.
- This is SD1.5 + AnimateDiff, not a modern native video foundation model. It has a strict 512px generation budget and is expected to be slower and less temporally consistent than larger video models.
- The image-to-video conditioning path is now wired in source but still requires a real T4 runtime test. Text-to-video is the original code path; neither mode is production-verified by this commit.

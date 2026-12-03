# Real LTX + Finetrainers T4 Preflight

Date: 2026-12-03  
Branch: `feature/ella-cinematic-engine-lab`  
Finetrainers source commit: `358b616f504359458df2c56e4696959c22e00926`

## Result

`PASS_REAL_LTX_FINETRAINERS_ADAMW_SETUP_AND_CHECKPOINTED_BACKWARD_NO_STEP`

The Kaggle run completed successfully with the following environment:

- Python 3.10.14
- PyTorch 2.5.1+cu124
- Diffusers 0.33.0
- PEFT 0.14.0
- Accelerate 1.1.1
- GPU: NVIDIA Tesla T4, 14.562 GiB

## Verified

- Existing local LTX Transformer loaded; no weights downloaded.
- Finetrainers model-specific training patches applied.
- LoRA adapters attached: 3,670,016 trainable parameters across 448 tensors.
- Frozen base model; FP16 base and FP32 LoRA adapters.
- Full activation checkpointing applied.
- Finetrainers AdamW optimizer created; optimizer parameter IDs matched LoRA parameters exactly.
- Finetrainers LambdaLR scheduler created.
- One synthetic spatiotemporal 5D latent forward/backward passed.
- 448 finite gradient tensors; 130 nonzero gradient tensors.
- Peak GPU allocation: 3.633 GiB; free GPU memory after backward: 10.247 GiB.

## Explicitly not performed

- No optimizer step.
- No scheduler step.
- No parameter updates.
- No model training run.
- No video generation.
- No dataset, VAE, or text encoder load.
- No full `Trainer.run()`.
- Training backend is **not certified** by this preflight.

## Interpretation

This validates the pinned Finetrainers patch/setup path, LoRA-only AdamW parameter selection, scheduler construction, full activation checkpointing, and a synthetic 5D latent forward/backward through the real local LTX Transformer on one Tesla T4.

It does **not** establish end-to-end video training, real dataset handling, VAE/text-encoder integration, full Trainer execution, or generated-video quality. A separate controlled integration preflight is required before any actual training run.

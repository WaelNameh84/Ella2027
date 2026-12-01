# Ella Trainer Kit (T4-safe preparation)

This kit builds three separate, rights-aware specialist training packs:
- Character trainer: identity and appearance consistency.
- Motion trainer: temporal movement and physical interaction.
- Cinematic trainer: camera, composition, lighting and grading.

## Run on Kaggle

1. Run the resource-only notebook first:
   \`notebooks/ELLA_CINEMATIC_ENGINE_TRAINER_KAGGLE.ipynb\`
2. Upload/copy only training media that you own or have explicit permission to use.
3. Create a draft manifest:
   \`python training/ella_dataset_manifest.py --input-dir /kaggle/input/your-approved-data --output /kaggle/working/ella_manifest.jsonl\`
4. Human-review each JSONL row. Fill caption, source, license, required profile tags; set \`permission_for_training=true\` only with documented permission; set \`review_status=approved\`. For leakage-safe splits, add \`sequence_id\` (or \`source_asset_id\`) to keep related clips together.
5. Build the specialist packs:
   \`python training/ella_trainer.py --manifest /kaggle/working/ella_manifest.jsonl --output-dir /kaggle/working/ella_training_pack\`

The output contains train/validation/test manifests, rejected rows and a per-specialist \`training_spec.json\`.

## Important execution boundary

This version deliberately does **not** download model weights or start LoRA training. A trainer cannot be honestly called runnable until the exact base checkpoint, its license, supported training implementation, and T4 memory/speed have been verified together. The config is disabled by default; do not flip it on by hand. This prevents wasting Kaggle GPU quota on an incompatible 9B–22B model.

Vimoo-1.0-Lite is now recorded as a research candidate, not an approved T4 runtime: its model card describes a ~9.5B denoiser and recommends a 16GB VRAM/32GB RAM machine; T4's advertised 15GB class does not establish a safe fit. See the decision matrix and source links before any download.


## Runtime and adapter lifecycle

The generic runtime is in `training/ella_adapter_runtime.py`. It provides:
- GPU free-memory preflight (no model download).
- PEFT adapter attachment only after a model-specific backend explicitly supplies verified `ella_lora_target_modules`.
- Atomic checkpoint directories containing adapter weights, optimizer/scheduler state and RNG state, plus a `LATEST` resume pointer. Stateful samplers are saved/restored when they expose `state_dict`/`load_state_dict`; generic samplers without that API do not promise exact mid-epoch sample-order replay.
- A gradient-accumulation training loop whose `loss_fn(model, batch)` must be implemented by the chosen architecture backend.

Copy `training/ELLA_RUNTIME_CONFIG.example.json`, set a verified checkpoint ID/revision and output directory, then run the config validation / GPU-only check:
```bash
python training/ella_adapter_runtime.py --config training/ELLA_RUNTIME_CONFIG.example.json
python training/ella_adapter_runtime.py --config training/ELLA_RUNTIME_CONFIG.example.json --check-gpu --required-vram-gib 10
```

Training remains locked (`allow_training=false`). Do not enable it until the model-specific backend, license, dataset rights and actual Kaggle memory fit are verified. The runtime deliberately does not pretend a generic loss function can train every video diffusion architecture.

Run CPU/mock unit tests:
```bash
cd training
python -m unittest discover -s tests -v
```

See `docs/ELLA_TRAINING_STATUS_AR.md` for the exact boundary between implemented code and work still requiring a selected model backend and Kaggle validation.

## Candidate constraints reviewed on 2026-12-01

CogVideoX-2B is not an approved training base for the Kaggle T4 path. Official Diffusers documentation reports about 47GB VRAM for LoRA training at batch size 1. Its inference route is a separate question: official material lists low-memory Diffusers modes, but the newer TorchAO quantization path targets Ampere+ while Tesla T4 is Turing (CC 7.5), and the upstream tests are not a T4 benchmark. The model card also describes 6-second, 8-FPS, 720×480 output and English-only prompting. No weight download is authorized by this note.

The current training packs are dataset preparation and trainer specifications, not three trained neural networks. The three specialist adapters still require a model-specific training backend and a compatible accelerator. The 36 CPU tests passing validate the software contracts only; they do not validate model quality or GPU inference.

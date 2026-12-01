# Ella Trainer Kit (T4-safe preparation)

This kit builds three separate, rights-aware specialist training packs:
- Character trainer: identity and appearance consistency.
- Motion trainer: temporal movement and physical interaction.
- Cinematic trainer: camera, composition, lighting and grading.

## Run on Kaggle

1. Run the resource-only notebook first:
   \`notebooks/ELLA_CINEMATIC_ENGINE_KAGGLE_LAB.ipynb\`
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

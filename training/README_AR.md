# Ella training data preparation

This folder contains CPU-only preparation utilities. They do not download models,
train weights, upload media, or connect to Render/Cloudinary.

## Build a manifest

```bash
python training/ella_dataset_manifest.py --input-dir /path/to/your/videos --output ella_training_manifest.jsonl
```

Every discovered video is marked `needs_human_review` and
`permission_for_training=false`. Before training, manually verify rights and
complete the caption, source, license, permission, and train/validation split.
Do not use scraped, copyrighted, or unknown-origin videos without a valid
training permission.

The first training experiment will be a small LoRA only after the baseline
generator has passed inference tests and the dataset has passed review.

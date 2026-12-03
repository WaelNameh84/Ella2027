#!/usr/bin/env python3
"""Prepare a small public Bora video sample for Ella data-pipeline validation only."""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

REPO_ID = "midxbhai/Bora"
BASE = "https://huggingface.co/datasets/midxbhai/Bora/resolve/main/"
OUT_DIR = Path("/kaggle/working/approved-media")
MANIFEST_OUT = OUT_DIR / "bora_sample_attribution_manifest.json"
MAX_CLIPS = 12
MAX_CLIP_BYTES = 35 * 1024 * 1024
MAX_TOTAL_BYTES = 250 * 1024 * 1024
PREFERRED_CLUSTERS = [
    "human_motion", "animal_motion", "vehicles_transport",
    "nature_weather_time", "rigid_mechanical", "fluid_liquid",
    "fire_smoke", "underwater",
]

def download(url: str, dest: Path, limit: int) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": "Ella2027-dataset-preparation/1.0"})
    total = 0
    with urllib.request.urlopen(req, timeout=60) as response, dest.open("wb") as out:
        length = response.headers.get("Content-Length")
        if length and int(length) > limit:
            raise ValueError(f"File exceeds safety limit ({length} bytes)")
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError("Download exceeded safety limit")
            out.write(chunk)
    return total

def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if any(OUT_DIR.glob("ella_bora_*.mp4")):
        print("Existing Bora sample files found; refusing to overwrite.")
        print(f"Output: {OUT_DIR}")
        return

    manifest_url = BASE + "clips_manifest.csv"
    with tempfile.TemporaryDirectory(prefix="ella-bora-") as tmp:
        csv_path = Path(tmp) / "clips_manifest.csv"
        try:
            download(manifest_url, csv_path, 80 * 1024 * 1024)
        except Exception as exc:
            raise SystemExit(
                "Could not fetch public Bora manifest. No videos downloaded. "
                f"Reason: {exc}"
            )
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))

        # Keep source-specific licensing and original source links with every file.
        eligible = []
        for row in rows:
            cluster = (row.get("cluster") or "").strip()
            source = (row.get("source") or "").strip().lower()
            license_text = (row.get("license") or "").strip()
            filename = (row.get("clip_filename") or "").strip()
            if cluster not in PREFERRED_CLUSTERS or not filename or not license_text:
                continue
            if source not in {"pexels", "pixabay", "nasa"}:
                continue
            if Path(filename).name != filename:
                continue
            eligible.append(row)

        selected = []
        counts = {cluster: 0 for cluster in PREFERRED_CLUSTERS}
        # Round-robin across motion domains instead of taking a single dominant class.
        for cluster in PREFERRED_CLUSTERS:
            cluster_rows = [r for r in eligible if (r.get("cluster") or "").strip() == cluster]
            if cluster_rows:
                selected.append(cluster_rows[0])
                counts[cluster] += 1
        for row in eligible:
            if len(selected) >= MAX_CLIPS:
                break
            if row not in selected:
                selected.append(row)

        saved = []
        total = 0
        for row in selected:
            cluster = (row.get("cluster") or "").strip()
            filename = Path(row["clip_filename"]).name
            relative_path = f"clips/{cluster}/{filename}"
            url = BASE + quote(relative_path, safe="/")
            target = OUT_DIR / f"ella_bora_{len(saved)+1:02d}.mp4"
            temp_target = target.with_suffix(".part")
            try:
                size = download(url, temp_target, MAX_CLIP_BYTES)
                if total + size > MAX_TOTAL_BYTES:
                    temp_target.unlink(missing_ok=True)
                    break
                temp_target.replace(target)
            except Exception as exc:
                temp_target.unlink(missing_ok=True)
                print(f"Skipped {relative_path}: {exc}")
                continue

            total += size
            saved.append({
                "file": target.name,
                "dataset": REPO_ID,
                "dataset_card": "https://huggingface.co/datasets/midxbhai/Bora",
                "cluster": cluster,
                "category": row.get("category", ""),
                "source": row.get("source", ""),
                "license": row.get("license", ""),
                "description": row.get("description", ""),
                "original_url": row.get("original_url", ""),
                "dataset_file": relative_path,
                "file_size_bytes": size,
                "usage_note": (
                    "Check original_url and the source-specific license before any model training. "
                    "Pexels/Pixabay permissions are governed by their platform content licenses; "
                    "NASA footage is public domain."
                ),
            })
            print(f"Saved {target.name} | {cluster} | {size / 1024 / 1024:.2f} MiB")

        report = {
            "decision": "PASS_SMALL_SAMPLE_FOR_DATA_PIPELINE_VALIDATION" if saved else "NO_SAMPLE_DOWNLOADED",
            "dataset": REPO_ID,
            "dataset_license": "Mixed per clip: Pexels/Pixabay platform content licenses and NASA public domain",
            "dataset_card": "https://huggingface.co/datasets/midxbhai/Bora",
            "clips": saved,
            "clips_saved": len(saved),
            "total_bytes": total,
            "output_dir": str(OUT_DIR),
            "training_started": False,
            "weights_downloaded": False,
            "important_limitation": (
                "Bora clips are 2 seconds at about 160px wide and 8-12 fps. "
                "This sample is only for validating ingestion/metadata/motion inspection; "
                "it is NOT sufficient evidence or a recommended dataset for fine-tuning the LTX video model."
            ),
        }
        MANIFEST_OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: report[k] for k in (
            "decision", "clips_saved", "total_bytes", "output_dir",
            "training_started", "weights_downloaded", "important_limitation"
        )}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

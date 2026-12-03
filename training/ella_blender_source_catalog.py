#!/usr/bin/env python3
"""Inventory cached Blender Open Movie sources and recover local provenance metadata.

No downloads, training, or rights approvals. Does not guess film titles from numbered filenames.
"""
from __future__ import annotations
import argparse, csv, json, shutil, subprocess
from pathlib import Path

DEFAULT_ROOT = Path("/kaggle/working/approved-media")

def ffprobe_tags(video: Path, ffprobe: str):
    exe = shutil.which(ffprobe) if "/" not in ffprobe else ffprobe
    if not exe:
        return {"probe_error": "ffprobe_not_found"}
    p = subprocess.run(
        [exe, "-v", "error", "-show_entries", "format=filename,duration:format_tags",
         "-of", "json", str(video)], capture_output=True, text=True, timeout=30
    )
    if p.returncode:
        return {"probe_error": p.stderr[-300:]}
    d = json.loads(p.stdout or "{}")
    fmt = d.get("format", {})
    return {"duration_seconds": fmt.get("duration", ""),
            "embedded_tags": fmt.get("tags", {})}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--out-dir", type=Path, default=Path("/kaggle/working/approved-media/ella_dataset_v1/annotations"))
    ap.add_argument("--ffprobe", default="ffprobe")
    args = ap.parse_args()
    root = args.root
    if not root.is_dir():
        raise FileNotFoundError(root)

    videos = sorted(root.rglob("blender_open_*.mp4"))
    if not videos:
        raise FileNotFoundError(f"No blender_open_*.mp4 found under {root}")

    metadata_files = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".json", ".csv", ".txt", ".md"}:
            if p.stat().st_size <= 5_000_000:
                metadata_files.append(p)

    rows = []
    for video in videos:
        tags = ffprobe_tags(video, args.ffprobe)
        related = []
        stem = video.stem.lower()
        for meta in metadata_files:
            if meta == video:
                continue
            try:
                txt = meta.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if stem in txt.lower() or meta.stem.lower() in {stem, "manifest", "sources", "licenses", "credits"}:
                related.append(str(meta))
        rows.append({
            "source_file": video.name,
            "absolute_path": str(video.resolve()),
            "size_bytes": video.stat().st_size,
            "duration_seconds": tags.get("duration_seconds", ""),
            "embedded_tags_json": json.dumps(tags.get("embedded_tags", {}), ensure_ascii=False),
            "related_local_metadata_files": ";".join(related[:30]),
            "film_title": "",
            "creator_or_rightsholder": "",
            "official_source_url": "",
            "exact_license_version": "",
            "license_evidence_url": "",
            "training_permission": "unknown",
            "rights_status": "pending_manual_source_match",
        })

    args.out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.out_dir / "ella_blender_source_catalog.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    report = {
        "source_videos_found": len(rows),
        "metadata_files_scanned": len(metadata_files),
        "catalog_csv": str(csv_path),
        "source_titles_inferred": False,
        "rights_approved": False,
        "training_approved": False,
        "training_started": False,
        "next_step": "Use the related metadata paths and embedded tags to match numbered files to exact Blender film titles and official license pages. Do not infer identity or approve training from filenames alone.",
    }
    report_path = args.out_dir / "ella_blender_source_catalog_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\nSOURCE CATALOG:")
    for r in rows:
        print(f"- {r['source_file']} | {r['duration_seconds']}s | metadata: {r['related_local_metadata_files'] or 'not found'}")
    print(f"\nCSV: {csv_path}\nREPORT: {report_path}")

if __name__ == "__main__":
    main()

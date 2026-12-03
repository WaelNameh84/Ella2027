#!/usr/bin/env python3
"""Inspect locally downloaded Blender open movies without decoding or training."""
import json
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path("/kaggle/working/approved-media/blender_open_movies")
MANIFEST = ROOT / "blender_open_movies_manifest.json"
OUT = ROOT / "ella_open_movies_inspection.json"

def fail(message):
    raise SystemExit(message)

if not ROOT.is_dir():
    fail(f"Open-movie directory not found: {ROOT}")
if not MANIFEST.is_file():
    fail(f"Manifest not found: {MANIFEST}")
ffprobe = shutil.which("ffprobe")
if not ffprobe:
    fail("ffprobe is unavailable. Install/enable ffmpeg in this runtime; no files were changed.")

manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
files = sorted(ROOT.glob("*.mp4"))
if not files:
    fail("No MP4 files found.")

items = []
for path in files:
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_entries",
        "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,duration",
        "-show_entries", "format=duration,size,format_name",
        "-of", "json", str(path)
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if proc.returncode:
        items.append({"file": path.name, "bytes": path.stat().st_size,
                      "probe_error": proc.stderr.strip()[:1000]})
        continue
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    stream = streams[0] if streams else {}
    fmt = data.get("format", {})
    items.append({
        "file": path.name,
        "bytes": path.stat().st_size,
        "codec": stream.get("codec_name"),
        "profile": stream.get("profile"),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "pixel_format": stream.get("pix_fmt"),
        "r_frame_rate": stream.get("r_frame_rate"),
        "avg_frame_rate": stream.get("avg_frame_rate"),
        "frames": stream.get("nb_frames"),
        "video_duration_seconds": stream.get("duration"),
        "container": fmt.get("format_name"),
        "duration_seconds": fmt.get("duration"),
        "ffprobe_size_bytes": fmt.get("size"),
    })

manifest_entries = manifest.get("films", manifest.get("videos", []))
report = {
    "probe": "ella_inspect_blender_open_movies",
    "created_utc": datetime.now(timezone.utc).isoformat(),
    "directory": str(ROOT),
    "manifest": str(MANIFEST),
    "manifest_entry_count": len(manifest_entries) if isinstance(manifest_entries, list) else None,
    "mp4_file_count": len(files),
    "ffprobe": ffprobe,
    "files": items,
    "training_started": False,
    "video_decoded": False,
    "model_weights_changed": False,
    "decision": "PASS_MEDIA_METADATA_INSPECTED__RIGHTS_AND_DATASET_QUALITY_REVIEW_REQUIRED"
        if all(x.get("codec") and x.get("width") and x.get("height") for x in items)
        else "BLOCKED_SOME_MEDIA_METADATA_UNAVAILABLE",
    "note": "Metadata-only inspection. This does not certify training suitability, license provenance, scene diversity, or commercial-use rights."
}
OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
print(f"\nReport saved: {OUT}")

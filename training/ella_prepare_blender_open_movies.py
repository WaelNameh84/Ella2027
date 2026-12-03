#!/usr/bin/env python3
"""Download a bounded set of Blender Foundation open movies for Ella dataset inspection.
All sources are listed with per-film attribution. No training is started.
"""
from __future__ import annotations
import json, os, tempfile, urllib.request
from pathlib import Path

OUT = Path("/kaggle/working/approved-media/blender_open_movies")
MANIFEST = OUT / "blender_open_movies_manifest.json"
MAX_TOTAL = 900 * 1024 * 1024
UA = "Ella2027-open-movie-dataset-preparation/1.0"

# Official download links listed by The Studio's open-movie catalog.
# CC BY licenses require attribution; preserve the complete source files/credits.
FILMS = [
    {"name":"Big Buck Bunny","url":"https://video.blender.org/download/web-videos/bf1f3fb5-b119-4f9f-9930-8e20e892b898-720.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | www.bigbuckbunny.org","approx_mb":111},
    {"name":"Sintel","url":"https://video.blender.org/download/web-videos/0eb052d0-fd51-43e6-aa33-ecdbf77a5d40-720.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | durian.blender.org","approx_mb":200},
    {"name":"Tears of Steel","url":"https://video.blender.org/download/web-videos/8533ea43-4271-4a57-9694-e9d0b35e1aa1-720.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | mango.blender.org","approx_mb":225},
    {"name":"Spring","url":"https://video.blender.org/download/web-videos/3d95fb3d-c866-42c8-9db1-fe82f48ccb95-720.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | blender.org","approx_mb":97},
    {"name":"Agent 327: Operation Barbershop","url":"https://video.blender.org/download/web-videos/264ff760-803e-430e-8d81-15648e904183-804.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | agent327.com","approx_mb":45},
    {"name":"Sprite Fright","url":"https://video.blender.org/download/web-videos/a69d68a5-a0e0-4a80-9d66-49f093c97aaf-720.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | blender.org","approx_mb":102},
    {"name":"Charge","url":"https://video.blender.org/download/web-videos/04da454b-9893-4184-98f3-248d00625efe-1080.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | blender.org","approx_mb":101},
    {"name":"Caminandes 3: Llamigos","url":"https://video.blender.org/download/web-videos/23f3ef79-15dc-44c5-aa45-cf92e78a4509-1080.mp4","license":"CC BY 3.0","credit":"(CC) Blender Foundation | blender.org","approx_mb":51},
]
CATALOG = "https://www.thestudio.io/freevideos/"
LICENSE_URL = "https://creativecommons.org/licenses/by/3.0/"

def fetch(url: str, dest: Path, remaining: int) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    total = 0
    with urllib.request.urlopen(req, timeout=90) as response, dest.open("wb") as out:
        length = response.headers.get("Content-Length")
        if length and int(length) > remaining:
            raise ValueError(f"Would exceed total safety limit: {length} bytes")
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > remaining:
                raise ValueError("Download exceeded remaining size budget")
            out.write(chunk)
    if total < 1024 * 1024:
        raise ValueError(f"Suspiciously small file ({total} bytes)")
    return total

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    prior = {}
    if MANIFEST.exists():
        try:
            prior = {x.get("name"): x for x in json.loads(MANIFEST.read_text()).get("films", [])}
        except Exception:
            prior = {}
    saved, total = [], 0
    for i, film in enumerate(FILMS, 1):
        filename = f"blender_open_{i:02d}.mp4"
        target = OUT / filename
        if target.is_file() and target.stat().st_size >= 1024 * 1024:
            size = target.stat().st_size
            print(f"Reusing {filename} ({size/1024/1024:.1f} MiB)")
        else:
            remaining = MAX_TOTAL - total
            if remaining <= 0:
                print("Reached total download cap; stopping.")
                break
            part = target.with_suffix(".mp4.part")
            try:
                size = fetch(film["url"], part, remaining)
                part.replace(target)
                print(f"Downloaded {film['name']} ({size/1024/1024:.1f} MiB)")
            except Exception as exc:
                part.unlink(missing_ok=True)
                print(f"SKIPPED {film['name']}: {type(exc).__name__}: {exc}")
                continue
        total += size
        saved.append({
            **film, "file": filename, "bytes": size,
            "source_catalog": CATALOG,
            "license_url": LICENSE_URL,
            "training_rights_note": "CC BY 3.0 permits reuse/adaptation subject to attribution. Preserve this record and check any third-party elements/likeness rights before commercial use."
        })
    report = {
        "dataset": "Blender Foundation Open Movies selected from The Studio open-movie catalog",
        "decision": "PASS_OPEN_LICENSE_MEDIA_DOWNLOADED_FOR_INSPECTION" if saved else "NO_FILMS_DOWNLOADED",
        "films": saved, "films_saved": len(saved), "total_bytes": total,
        "output_dir": str(OUT), "catalog": CATALOG, "license": "Per-film CC BY 3.0 as listed in catalog",
        "training_started": False, "model_weights_downloaded": False,
        "note": "This is a small curated open-film corpus, not a large-scale LTX training dataset. Inspect codecs, frame rates, scene diversity and rights before any fine-tuning."
    }
    MANIFEST.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("decision","films_saved","total_bytes","output_dir","training_started","note")}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

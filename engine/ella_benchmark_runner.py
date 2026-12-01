#!/usr/bin/env python3
"""Run a controlled, artifact-verified local video inference benchmark.

No model download is performed. A complete local checkpoint and an explicit
model revision label are required. The same fixed case file can be reused
across backends to make comparisons reproducible.
"""
from __future__ import annotations
import argparse
import json
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ella_benchmark import BenchmarkRecord, record_benchmark, sha256_file


def probe_video(path: str | Path, ffprobe: str = "ffprobe") -> dict[str, Any]:
    target = Path(path)
    if not target.is_file() or target.stat().st_size <= 0:
        raise ValueError(f"video artifact is missing or empty: {target}")
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(target)],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode:
        raise RuntimeError(f"ffprobe failed: {proc.stderr[-1500:]}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("ffprobe returned invalid JSON") from exc
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    if not streams:
        raise ValueError("artifact contains no video stream")
    stream = streams[0]
    duration = float(stream.get("duration") or data.get("format", {}).get("duration") or 0)
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    rate_text = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    try:
        n, d = rate_text.split("/", 1)
        fps = float(n) / float(d)
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    if duration <= 0 or width <= 0 or height <= 0 or fps <= 0:
        raise ValueError("video stream has invalid duration, dimensions, or frame rate")
    return {"duration_seconds": duration, "width": width, "height": height,
            "fps": fps, "codec": stream.get("codec_name"),
            "size_bytes": target.stat().st_size}


def gpu_snapshot() -> dict[str, Any]:
    try:
        import torch
        if not torch.cuda.is_available():
            return {"cuda_available": False, "gpu_name": None, "peak_vram_mb": None}
        return {
            "cuda_available": True,
            "gpu_name": torch.cuda.get_device_name(0),
            "peak_vram_mb": round(torch.cuda.max_memory_allocated(0) / 1024**2, 2),
            "reserved_vram_mb": round(torch.cuda.max_memory_reserved(0) / 1024**2, 2),
        }
    except Exception as exc:
        return {"cuda_available": None, "gpu_name": None,
                "peak_vram_mb": None, "gpu_probe_error": str(exc)}


def run_cases(backend: Any, cases: list[dict[str, Any]], output_dir: Path,
              backend_id: str, model_revision: str, benchmark_path: Path,
              ffprobe: str = "ffprobe") -> list[dict[str, Any]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for index, case in enumerate(cases, 1):
        case_id = str(case.get("case_id") or f"case_{index:03d}")
        prompt = str(case.get("english_prompt") or "").strip()
        if not prompt:
            raise ValueError(f"{case_id}: english_prompt is required for this benchmark backend")
        requested = float(case.get("duration_seconds", 5))
        seed = int(case.get("seed", 2027))
        spec = dict(case)
        spec.update({"shot_id": case_id, "english_prompt": prompt,
                     "duration_seconds": requested, "seed": seed})
        target = output_dir / f"{case_id}.mp4"
        if target.exists():
            raise FileExistsError(f"refusing to overwrite an existing benchmark artifact: {target}")
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.reset_peak_memory_stats(0)
        except Exception:
            pass
        start = time.perf_counter()
        backend.generate_shot(spec, target)
        wall = time.perf_counter() - start
        media = probe_video(target, ffprobe)
        gpu = gpu_snapshot()
        record = BenchmarkRecord(
            backend_id=backend_id, model_revision=model_revision,
            hardware=str(gpu.get("gpu_name") or platform.platform()),
            width=media["width"], height=media["height"], fps=max(1, round(media["fps"])),
            requested_seconds=requested, generated_seconds=media["duration_seconds"],
            wall_seconds=wall, peak_vram_mb=gpu.get("peak_vram_mb"),
            output_path=str(target.resolve()), output_sha256=sha256_file(target),
            valid_video=True,
            notes=json.dumps({"case_id": case_id, "seed": seed, "codec": media["codec"],
                              "size_bytes": media["size_bytes"], "gpu": gpu},
                             ensure_ascii=False, sort_keys=True),
        )
        record_benchmark(benchmark_path, record)
        results.append({"case_id": case_id, "status": "recorded",
                        "wall_seconds": round(wall, 3), **media, **gpu,
                        "output": str(target.resolve())})
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--model-revision", required=True,
                    help="immutable model revision or local checkpoint fingerprint label")
    ap.add_argument("--cases", type=Path, required=True,
                    help="JSON array with case_id, english_prompt, duration_seconds, seed")
    ap.add_argument("--output-dir", type=Path, default=Path("benchmark_outputs"))
    ap.add_argument("--ledger", type=Path, default=Path("benchmark.jsonl"))
    ap.add_argument("--steps", type=int, default=50)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--ffprobe", default="ffprobe")
    args = ap.parse_args()
    if not (args.model_dir / "model_index.json").is_file():
        raise SystemExit("Local checkpoint is incomplete; benchmark runner never downloads model weights.")
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise SystemExit("cases file must contain a non-empty JSON array")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from backends.cogvideox2b_local import CogVideoX2BLocalBackend
    backend = CogVideoX2BLocalBackend(args.model_dir, steps=args.steps, seed=args.seed)
    backend.load()
    results = run_cases(backend, cases, args.output_dir,
                        backend.capabilities.backend_id, args.model_revision,
                        args.ledger, args.ffprobe)
    print(json.dumps({"backend": backend.capabilities.backend_id,
                      "model_revision": args.model_revision,
                      "case_count": len(results), "results": results},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

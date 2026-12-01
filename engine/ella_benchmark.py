#!/usr/bin/env python3
"""Reproducible inference benchmark ledger; records verified measurements only."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any
import json, platform, hashlib, math


@dataclass
class BenchmarkRecord:
    backend_id: str
    model_revision: str
    hardware: str
    width: int
    height: int
    fps: int
    requested_seconds: float
    generated_seconds: float
    wall_seconds: float
    peak_vram_mb: float | None
    output_path: str
    output_sha256: str
    valid_video: bool
    notes: str = ""


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _positive_finite(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite positive number")
    if not math.isfinite(float(value)) or float(value) <= 0:
        raise ValueError(f"{name} must be a finite positive number")


def validate_benchmark(record: BenchmarkRecord) -> None:
    if not record.backend_id.strip() or not record.model_revision.strip():
        raise ValueError("backend_id and model_revision are required")
    if not record.hardware.strip():
        raise ValueError("hardware description is required")
    for name in ("width", "height", "fps"):
        value = getattr(record, name)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    for name in ("requested_seconds", "generated_seconds", "wall_seconds"):
        _positive_finite(name, getattr(record, name))
    if record.peak_vram_mb is not None:
        _positive_finite("peak_vram_mb", record.peak_vram_mb)
    if not record.valid_video:
        raise ValueError("invalid video artifacts cannot enter the benchmark ledger")
    if len(record.output_sha256) != 64 or any(c not in "0123456789abcdef" for c in record.output_sha256.lower()):
        raise ValueError("output_sha256 must be a 64-character hexadecimal SHA-256")
    output = Path(record.output_path)
    if not output.is_file() or output.stat().st_size <= 0:
        raise ValueError("benchmark output file is missing or empty")
    actual_hash = sha256_file(output)
    if actual_hash.lower() != record.output_sha256.lower():
        raise ValueError("output_sha256 does not match the benchmark artifact")


def record_benchmark(path: str | Path, record: BenchmarkRecord) -> None:
    validate_benchmark(record)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(record), ensure_ascii=False, sort_keys=True) + "\\n")


def runtime_environment() -> dict[str, str]:
    return {"python": platform.python_version(), "platform": platform.platform()}

#!/usr/bin/env python3
"""Reproducible inference benchmark ledger; records measurements, never fabricates them."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any
import json, platform, time, hashlib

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

def sha256_file(path: str|Path) -> str:
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def record_benchmark(path: str|Path, record: BenchmarkRecord) -> None:
    if record.wall_seconds<=0 or record.requested_seconds<=0: raise ValueError("benchmark durations must be positive")
    if not record.backend_id or not record.model_revision: raise ValueError("backend_id and model_revision are required")
    if not record.valid_video: raise ValueError("invalid video artifacts cannot enter the benchmark ledger")
    target=Path(path); target.parent.mkdir(parents=True,exist_ok=True)
    with target.open("a",encoding="utf-8") as f:
        f.write(json.dumps(asdict(record),ensure_ascii=False,sort_keys=True)+"\n")

def runtime_environment() -> dict[str,str]:
    return {"python":platform.python_version(),"platform":platform.platform()}

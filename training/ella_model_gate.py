#!/usr/bin/env python3
"""Conservative model approval gate for Ella training/inference candidates."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

# Values are conservative evidence records, not performance promises.
CANDIDATES = {
    "cogvideox-2b": {
        "model_id": "zai-org/CogVideoX-2b",
        "training_vram_gib_per_gpu": 47.0,
        "training_precision": "fp16",
        "training_support": "official_diffusers_lora",
        "training_fit_on_t4_15gb": False,
        "notes": "Official Diffusers documentation reports 47GB VRAM for batch-1 LoRA fine-tuning. Quantized inference figures do not imply quantized training support.",
        "evidence_url": "https://huggingface.co/docs/diffusers/training/cogvideox"
    }
}

REQUIRED = ("license_verified", "weights_provenance_verified",
            "trainer_backend_verified", "hardware_fit_verified",
            "data_rights_verified", "validation_plan_verified")

def evaluate(candidate: str, evidence: dict[str, Any], available_vram_gib: float | None = None) -> dict[str, Any]:
    facts = CANDIDATES.get(candidate, {})
    missing = [k for k in REQUIRED if evidence.get(k) is not True]
    required_vram = evidence.get("required_training_vram_gib", facts.get("training_vram_gib_per_gpu"))
    if available_vram_gib is None:
        missing.append("actual_gpu_vram_not_measured")
    elif required_vram is None:
        missing.append("training_vram_requirement_unknown")
    elif available_vram_gib < float(required_vram):
        missing.append("insufficient_vram")
    if facts.get("training_fit_on_t4_15gb") is False and available_vram_gib is not None and available_vram_gib <= 15.5:
        missing.append("candidate_officially_exceeds_t4_training_memory")
    return {
        "candidate": candidate,
        "model_id": facts.get("model_id"),
        "approved": not missing,
        "blocking_gates": sorted(set(missing)),
        "required_training_vram_gib": required_vram,
        "available_vram_gib": available_vram_gib,
        "training_enabled": False,
        "evidence_url": facts.get("evidence_url"),
        "notes": facts.get("notes", "No verified model-specific evidence is registered. Candidate remains unapproved.")
    }

def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--evidence", type=Path, required=True)
    ap.add_argument("--available-vram-gib", type=float)
    args=ap.parse_args()
    evidence=json.loads(args.evidence.read_text(encoding="utf-8"))
    result=evaluate(args.candidate,evidence,args.available_vram_gib)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if not result["approved"]: raise SystemExit(2)

if __name__=="__main__": main()

#!/usr/bin/env python3
"""Rights- and hardware-gated scorecard for Ella video model experiments.

Standard-library only. It never downloads weights or runs a model.
A candidate is not ranked unless all hard gates and benchmark evidence pass.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

WEIGHTS = {
    "cinematic_realism": 15,
    "motion_quality": 15,
    "character_consistency": 18,
    "prompt_adherence": 12,
    "image_conditioning": 8,
    "audio_dialogue_lipsync": 10,
    "measured_speed": 10,
    "resource_efficiency": 5,
    "reproducibility": 4,
    "maintainability_integration": 3,
}
GATES = (
    "license_verified",
    "weights_provenance_verified",
    "hardware_fit_verified",
    "video_artifact_valid",
    "benchmark_complete",
)


def evaluate(candidate: dict[str, Any]) -> dict[str, Any]:
    missing = [key for key in GATES if candidate.get(key) is not True]
    scores = candidate.get("scores", {})
    invalid = []
    total = 0.0
    for key, weight in WEIGHTS.items():
        value = scores.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 5:
            invalid.append(key)
        else:
            total += (float(value) / 5.0) * weight

    eligible = not missing and not invalid
    return {
        "name": candidate.get("name", "unnamed"),
        "eligible": eligible,
        "score_out_of_100": round(total, 2) if eligible else None,
        "blocked_gates": missing,
        "missing_or_invalid_scores": invalid,
        "decision": "ELIGIBLE_FOR_COMPARISON" if eligible else "NOT_RANKABLE",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON file containing a list of candidate records")
    parser.add_argument("--output", type=Path, default=Path("ella_model_scorecard_results.json"))
    args = parser.parse_args()

    data = json.loads(args.input.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise SystemExit("Input JSON must be a list of candidate objects.")

    results = [evaluate(item) for item in data]
    ranked = sorted(
        (item for item in results if item["eligible"]),
        key=lambda item: item["score_out_of_100"],
        reverse=True,
    )
    report = {
        "weights": WEIGHTS,
        "results": results,
        "ranked_eligible_candidates": ranked,
        "note": "No candidate is approved for production by this score alone; human review and integration tests remain mandatory.",
    }
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

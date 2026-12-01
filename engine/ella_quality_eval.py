#!/usr/bin/env python3
"""Human-reviewed cinematic quality gate; no automatic claims from prompt metadata."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any
import json

QUALITY_DIMENSIONS=("visual_fidelity","motion_naturalness","character_consistency",
                    "camera_and_composition","temporal_stability","dialogue_and_lip_sync")

@dataclass
class QualityReview:
    sample_id: str
    reviewer: str
    scores: dict[str,int]
    defects: list[str]
    approved: bool = False
    notes: str = ""

def validate_review(review: QualityReview, minimum_score: int=3) -> None:
    if not review.sample_id.strip() or not review.reviewer.strip():
        raise ValueError("sample_id and reviewer are required")
    missing=set(QUALITY_DIMENSIONS)-set(review.scores)
    extra=set(review.scores)-set(QUALITY_DIMENSIONS)
    if missing or extra: raise ValueError(f"score dimensions mismatch; missing={sorted(missing)}, extra={sorted(extra)}")
    invalid={k:v for k,v in review.scores.items() if not isinstance(v,int) or isinstance(v,bool) or v<1 or v>5}
    if invalid: raise ValueError(f"scores must be integer values from 1 to 5: {invalid}")
    if review.approved and (review.defects or min(review.scores.values())<minimum_score):
        raise ValueError("cannot approve a sample with listed defects or scores below threshold")

def review_to_json(review: QualityReview) -> str:
    validate_review(review)
    return json.dumps(asdict(review),ensure_ascii=False,indent=2)

def acceptance_summary(reviews: list[QualityReview], minimum_samples: int=3, minimum_score: int=3) -> dict[str,Any]:
    for r in reviews: validate_review(r,minimum_score)
    passed=[r for r in reviews if r.approved]
    return {"sample_count":len(reviews),"approved_count":len(passed),
            "minimum_samples":minimum_samples,"minimum_score":minimum_score,
            "accepted":len(reviews)>=minimum_samples and len(passed)==len(reviews),
            "status":"accepted" if len(reviews)>=minimum_samples and len(passed)==len(reviews) else "not_yet_accepted"}

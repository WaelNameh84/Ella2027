#!/usr/bin/env python3
"""Structured motion/camera intent and continuity checks, independent of model backend."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any
import json

@dataclass
class MotionPlan:
    action: str
    subject_motion: str = "natural, physically plausible movement"
    camera_motion: str = "locked camera"
    camera_lens: str = "35mm"
    movement_speed: str = "natural"
    start_pose: str = ""
    end_pose: str = ""
    environment_motion: str = "subtle and physically consistent"
    temporal_constraints: list[str] | None = None
    negative_constraints: list[str] | None = None

    def validate(self) -> None:
        errors=[]
        if not self.action.strip(): errors.append("motion action is required")
        if self.movement_speed not in ("very_slow","slow","natural","fast","very_fast"):
            errors.append("unsupported movement_speed")
        if not self.camera_motion.strip(): errors.append("camera_motion is required")
        if errors: raise ValueError("; ".join(errors))

    def to_dict(self) -> dict[str,Any]:
        self.validate()
        return asdict(self)

def build_motion_spec(plan: MotionPlan) -> dict[str,Any]:
    plan.validate()
    return {
      "subject_action":plan.action,
      "subject_motion":plan.subject_motion,
      "camera":{"movement":plan.camera_motion,"lens":plan.camera_lens},
      "movement_speed":plan.movement_speed,
      "pose_transition":{"start":plan.start_pose,"end":plan.end_pose},
      "environment_motion":plan.environment_motion,
      "temporal_constraints":plan.temporal_constraints or ["preserve subject identity across all frames","avoid abrupt pose discontinuities","maintain physically plausible motion"],
      "negative_constraints":plan.negative_constraints or ["no unintended extra limbs","no face morphing","no flicker","no camera teleportation"],
    }

def motion_prompt(spec: dict[str,Any]) -> str:
    camera=spec["camera"]
    return (f"Action: {spec['subject_action']}. Subject motion: {spec['subject_motion']}. "
            f"Camera: {camera['movement']}, {camera['lens']}. Speed: {spec['movement_speed']}. "
            f"Start pose: {spec['pose_transition']['start']}. End pose: {spec['pose_transition']['end']}. "
            f"Temporal constraints: {'; '.join(spec['temporal_constraints'])}. "
            f"Avoid: {'; '.join(spec['negative_constraints'])}.")

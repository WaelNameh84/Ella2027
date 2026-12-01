#!/usr/bin/env python3
"""Explicit capability negotiation for video backends; never assumes model features."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Protocol

@dataclass(frozen=True)
class BackendCapabilities:
    backend_id: str
    supports_text_to_video: bool
    supports_image_to_video: bool = False
    supports_character_reference: bool = False
    supports_negative_prompt: bool = False
    supports_native_audio: bool = False
    supports_lip_sync: bool = False
    max_width: int = 0
    max_height: int = 0
    max_duration_seconds: float = 0.0
    supported_fps: tuple[int,...] = (24,)
    notes: str = ""

@dataclass(frozen=True)
class RenderRequirements:
    needs_text_to_video: bool = True
    needs_image_to_video: bool = False
    needs_character_reference: bool = False
    needs_negative_prompt: bool = False
    needs_native_audio: bool = False
    needs_lip_sync: bool = False
    width: int = 832
    height: int = 480
    duration_seconds: float = 5.0
    fps: int = 24

class VideoBackend(Protocol):
    capabilities: BackendCapabilities
    def generate_shot(self, shot_spec: dict[str,Any], output_path: Any) -> Any: ...

def check_compatibility(cap: BackendCapabilities, req: RenderRequirements) -> list[str]:
    errors=[]
    if req.needs_text_to_video and not cap.supports_text_to_video: errors.append("text_to_video_not_supported")
    if req.needs_image_to_video and not cap.supports_image_to_video: errors.append("image_to_video_not_supported")
    if req.needs_character_reference and not cap.supports_character_reference: errors.append("character_reference_not_supported")
    if req.needs_negative_prompt and not cap.supports_negative_prompt: errors.append("negative_prompt_not_supported")
    if req.needs_native_audio and not cap.supports_native_audio: errors.append("native_audio_not_supported")
    if req.needs_lip_sync and not cap.supports_lip_sync: errors.append("lip_sync_not_supported")
    if cap.max_width and req.width>cap.max_width: errors.append("requested_width_exceeds_backend_limit")
    if cap.max_height and req.height>cap.max_height: errors.append("requested_height_exceeds_backend_limit")
    if cap.max_duration_seconds and req.duration_seconds>cap.max_duration_seconds: errors.append("requested_duration_exceeds_backend_limit")
    if req.fps not in cap.supported_fps: errors.append("requested_fps_not_supported")
    if req.width<1 or req.height<1 or req.duration_seconds<=0: errors.append("invalid_render_dimensions_or_duration")
    return errors

def require_compatible_backend(cap: BackendCapabilities, req: RenderRequirements) -> None:
    errors=check_compatibility(cap,req)
    if errors:
        raise ValueError(f"Backend {cap.backend_id!r} cannot satisfy render requirements: {', '.join(errors)}")

def capabilities_report(cap: BackendCapabilities) -> dict[str,Any]:
    return asdict(cap)

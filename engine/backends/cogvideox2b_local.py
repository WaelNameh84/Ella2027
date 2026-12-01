#!/usr/bin/env python3
"""Experimental local-only CogVideoX-2B Diffusers backend.

This is an inference feasibility adapter, not Ella's approved production model.
It never downloads weights: the caller must provide a complete local checkpoint.
The model is text-to-video only here; audio, lip-sync and reference conditioning
are deliberately declared unsupported.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any
import hashlib

from ella_backend_contract import BackendCapabilities

class CogVideoX2BLocalBackend:
    capabilities = BackendCapabilities(
        backend_id="cogvideox-2b-local-experimental",
        supports_text_to_video=True,
        supports_image_to_video=False,
        supports_character_reference=False,
        supports_negative_prompt=True,
        supports_native_audio=False,
        supports_lip_sync=False,
        max_width=720,
        max_height=480,
        max_duration_seconds=6.0,
        supported_fps=(8,),
        notes="Experimental local-only Diffusers adapter; English prompt, 720x480, 8fps, <=6s; no audio or character references."
    )

    def __init__(self, model_dir: str|Path, steps: int=50, guidance_scale: float=6.0,
                 seed: int=2027):
        self.model_dir=Path(model_dir).expanduser().resolve()
        self.steps=int(steps); self.guidance_scale=float(guidance_scale); self.seed=int(seed)
        if self.steps<1 or self.steps>100: raise ValueError("steps must be between 1 and 100")
        if self.guidance_scale<=0: raise ValueError("guidance_scale must be positive")
        self.pipe=None

    def load(self):
        if self.pipe is not None: return self
        if not self.model_dir.is_dir() or not (self.model_dir/"model_index.json").is_file():
            raise FileNotFoundError("A complete local CogVideoX-2B Diffusers checkpoint is required; downloads are disabled")
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA GPU is required for CogVideoX-2B inference")
        from diffusers import CogVideoXPipeline
        pipe=CogVideoXPipeline.from_pretrained(
            str(self.model_dir),torch_dtype=torch.float16,local_files_only=True
        )
        pipe.enable_model_cpu_offload()
        pipe.vae.enable_slicing()
        pipe.vae.enable_tiling()
        self.pipe=pipe
        return self

    def generate_shot(self, shot_spec: dict[str,Any], output_path: str|Path) -> Path:
        if self.pipe is None: self.load()
        prompt=str(shot_spec.get("english_prompt") or "").strip()
        if not prompt:
            raise ValueError("CogVideoX-2B backend requires an explicit English english_prompt from the story director")
        duration=float(shot_spec.get("duration_seconds",5.0))
        if not 1.0<=duration<=self.capabilities.max_duration_seconds:
            raise ValueError("CogVideoX-2B supports shot durations from 1 to 6 seconds")
        # The temporal VAE expects 8k+1 frames; round to the nearest whole second.
        frames=max(9,min(49,int(round(duration))*8+1))
        shot_id=str(shot_spec.get("shot_id",""))
        stable_seed=int(shot_spec.get("seed",self.seed))
        if "seed" not in shot_spec and shot_id:
            stable_seed=(self.seed+int(hashlib.sha256(shot_id.encode()).hexdigest()[:8],16))%(2**31)
        import torch
        generator=torch.Generator(device="cuda").manual_seed(stable_seed)
        negative=str(shot_spec.get("negative_prompt") or "")
        result=self.pipe(
            prompt=prompt,
            negative_prompt=negative or None,
            height=480,width=720,num_frames=frames,
            num_inference_steps=self.steps,guidance_scale=self.guidance_scale,
            generator=generator,
        )
        video_frames=result.frames[0]
        from diffusers.utils import export_to_video
        output=Path(output_path); output.parent.mkdir(parents=True,exist_ok=True)
        export_to_video(video_frames,str(output),fps=8)
        if not output.is_file() or output.stat().st_size==0:
            raise RuntimeError("CogVideoX export produced no valid video file")
        return output

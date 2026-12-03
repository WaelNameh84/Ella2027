#!/usr/bin/env python
"""Offline/local-only readiness audit for the pinned LTX Finetrainers SFT path.

This audit never downloads weights, decodes media, creates an optimizer, or starts training.
It checks the pinned package API and whether required local components/media are present.
"""
import inspect
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

FINETRAINERS_DIR = Path("/kaggle/working/ella-finetrainers-v0.2.0")
EXPECTED_COMMIT = "358b616f504359458df2c56e4696959c22e00926"
MODEL_ROOT = Path("/kaggle/working/ella_ltx_transformer_only")
COMPONENT_ROOT = Path(os.environ.get("ELLA_LTX_COMPONENTS_DIR", "/tmp/ella_ltx_missing_components")).expanduser()
TRANSFORMER_DIR = MODEL_ROOT / "transformer"
REPORT = Path("/kaggle/working/ella_real_ltx_trainer_readiness_audit.json")

# Import the already-cloned pinned source tree directly; do not pip-install or access network.
if str(FINETRAINERS_DIR) not in sys.path:
    sys.path.insert(0, str(FINETRAINERS_DIR))

# Finetrainers imports wandb at package-import time. Keep this audit offline:
# provide a stub only when wandb is absent; attempted logging fails loudly.
import importlib.util
import importlib.machinery
import types
if importlib.util.find_spec("wandb") is None:
    _wandb_stub = types.ModuleType("wandb")
    _wandb_stub.__spec__ = importlib.machinery.ModuleSpec("wandb", loader=None)
    _wandb_stub.run = types.SimpleNamespace(url=None)
    def _wandb_disabled(*args, **kwargs):
        raise RuntimeError("wandb is disabled in this offline readiness audit.")
    _wandb_stub.init = _wandb_disabled
    _wandb_stub.log = _wandb_disabled
    _wandb_stub.finish = _wandb_disabled
    sys.modules["wandb"] = _wandb_stub

def exists_component(parent, name):
    p = parent / name
    return p.is_dir() and any(p.iterdir())

def main():
    out = {
        "probe": "ella_real_ltx_trainer_readiness_audit",
        "decision": "RUNNING",
        "weights_downloaded": False,
        "media_decoded": False,
        "optimizer_created": False,
        "optimizer_step_executed": False,
        "training_started": False,
        "video_generated": False,
        "full_trainer_run": False,
        "network_access_requested": False,
    }
    try:
        if not (FINETRAINERS_DIR / ".git").is_dir():
            raise RuntimeError(f"Pinned Finetrainers checkout missing: {FINETRAINERS_DIR}")
        commit = subprocess.check_output(
            ["git", "-C", str(FINETRAINERS_DIR), "rev-parse", "HEAD"],
            text=True, timeout=20
        ).strip()
        out["finetrainers_commit"] = commit
        if commit != EXPECTED_COMMIT:
            raise RuntimeError(f"Finetrainers commit mismatch: {commit}")

        import torch
        import diffusers
        import peft
        import accelerate
        if sys.version_info[:2] != (3, 10):
            raise RuntimeError(f"Expected Python 3.10, got {sys.version.split()[0]}")
        if not torch.__version__.startswith("2.5.1"):
            raise RuntimeError(f"Expected torch 2.5.1, got {torch.__version__}")
        if diffusers.__version__ != "0.33.0" or peft.__version__ != "0.14.0" or accelerate.__version__ != "1.1.1":
            raise RuntimeError("Pinned Python package versions do not match the certified preflight.")
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is unavailable.")

        from finetrainers import SFTTrainer
        from finetrainers.config import ModelType, TrainingType, _get_model_specifiction_cls
        from finetrainers.models.ltx_video import LTXVideoModelSpecification

        spec_cls = _get_model_specifiction_cls(ModelType.LTX_VIDEO, TrainingType.LORA)
        if spec_cls is not LTXVideoModelSpecification:
            raise RuntimeError("Finetrainers LTX LoRA model-spec registry mismatch.")

        # Finetrainers v0.2.0 expects component config entries as [library, class],
        # while this local Diffusers transformer config stores _class_name as a string.
        # Do not call ModelSpecification.__init__: it invokes the resolver and also
        # requires the VAE config. Validate the registered spec and load only the
        # already-local transformer config through Diffusers, with no component loading.
        from diffusers import LTXVideoTransformer3DModel
        transformer_config = LTXVideoTransformer3DModel.load_config(
            str(TRANSFORMER_DIR), local_files_only=True
        )
        if not isinstance(transformer_config, dict) or not transformer_config:
            raise RuntimeError("Diffusers could not parse the existing local LTX transformer config.")

        index_path = TRANSFORMER_DIR / "diffusion_pytorch_model.safetensors.index.json"
        config_path = TRANSFORMER_DIR / "config.json"
        index_ok = index_path.is_file()
        shard_names = []
        missing_shards = []
        if index_ok:
            import json as _json
            index = _json.loads(index_path.read_text(encoding="utf-8"))
            shard_names = sorted(set(index.get("weight_map", {}).values()))
            missing_shards = [s for s in shard_names if not (TRANSFORMER_DIR / s).is_file()]

        components = {
            "transformer": bool(config_path.is_file() and index_ok and shard_names and not missing_shards),
            "vae": (COMPONENT_ROOT / "vae" / "config.json").is_file() and (COMPONENT_ROOT / "vae" / "diffusion_pytorch_model.safetensors").is_file(),
            "tokenizer": exists_component(COMPONENT_ROOT, "tokenizer"),
            "text_encoder": (COMPONENT_ROOT / "text_encoder" / "config.json").is_file() and (COMPONENT_ROOT / "text_encoder" / "model.safetensors.index.json").is_file(),
        }
        media_env = os.environ.get("ELLA_APPROVED_MEDIA_DIR", "").strip()
        media_candidates = []
        if media_env:
            media_candidates.append(Path(media_env).expanduser())
        media_candidates += [
            Path("/kaggle/working/approved-media"),
            Path("/kaggle/working/ella-approved-media"),
            Path("/kaggle/input/ella-approved-media"),
        ]
        media_dir = next((p for p in media_candidates if p.is_dir()), None)
        media_files = []
        if media_dir:
            allowed = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
            media_files = [p for p in media_dir.rglob("*") if p.is_file() and p.suffix.lower() in allowed]

        out.update({
            "versions": {
                "python": sys.version.split()[0],
                "torch": torch.__version__,
                "diffusers": diffusers.__version__,
                "peft": peft.__version__,
                "accelerate": accelerate.__version__,
            },
            "gpu": {
                "name": torch.cuda.get_device_name(0),
                "total_gib": round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 3),
            },
            "sft_trainer_imported": True,
            "sft_trainer_constructor": str(inspect.signature(SFTTrainer.__init__)),
            "ltx_lora_model_spec_registered": True,
            "model_spec_constructor_inspected": True,
            "transformer_config_loaded_by_diffusers": True,
            "model_spec_type": spec_cls.__name__,
            "local_components": components,
            "components_directory": str(COMPONENT_ROOT),
            "transformer_shards_expected": len(shard_names),
            "transformer_shards_missing": missing_shards,
            "approved_media_dir": str(media_dir) if media_dir else None,
            "approved_video_file_count": len(media_files),
            "missing_requirements": [
                name for name, ok in components.items() if not ok
            ] + ([] if media_files else ["approved video dataset"]),
        })

        ready = all(components.values()) and bool(media_files)
        out["decision"] = (
            "PASS_LOCAL_COMPONENT_AND_DATA_READINESS__NO_TRAINING"
            if ready else
            "BLOCKED_LOCAL_COMPONENTS_OR_APPROVED_DATA_MISSING__NO_DOWNLOAD"
        )
        out["training_backend_certified"] = False
        out["scope"] = (
            "Imports pinned SFTTrainer, verifies the LTX LoRA model-spec registry, "
            "loads only the existing local transformer config through Diffusers, and "
            "checks local component directories plus approved video files. No model "
            "weights or other model components are loaded."
        )
    except Exception as exc:
        out["decision"] = "BLOCKED_TRAINER_READINESS_AUDIT"
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["traceback"] = traceback.format_exc()
    finally:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(out, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()

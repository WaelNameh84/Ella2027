#!/usr/bin/env python
"""Real LTX + pinned Finetrainers optimizer-construction preflight.
Runs the pinned trainer patches, LoRA setup, checkpointed backward, AdamW and LR-scheduler
construction. It NEVER calls optimizer.step() or changes model parameters.
"""
import gc
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

# Finetrainers imports wandb at package-import time through utils.hub, although
# this preflight never logs or publishes anything. Provide a strict offline stub
# only when wandb is absent; any attempted logging call fails loudly.
import importlib.util
import importlib.machinery
import types
if importlib.util.find_spec("wandb") is None:
    _wandb_stub = types.ModuleType("wandb")
    _wandb_stub.__spec__ = importlib.machinery.ModuleSpec("wandb", loader=None)
    _wandb_stub.run = SimpleNamespace(url=None)
    def _wandb_disabled(*args, **kwargs):
        raise RuntimeError("wandb is disabled in this offline preflight.")
    _wandb_stub.init = _wandb_disabled
    _wandb_stub.log = _wandb_disabled
    _wandb_stub.finish = _wandb_disabled
    sys.modules["wandb"] = _wandb_stub

FINETRAINERS_DIR = Path("/kaggle/working/ella-finetrainers-v0.2.0")
EXPECTED_FINETRAINERS_COMMIT = "358b616f504359458df2c56e4696959c22e00926"
MODEL_DIR = Path("/kaggle/working/ella_ltx_transformer_only/transformer")
REPORT_PATH = Path("/kaggle/working/ella_real_ltx_finetrainers_optimizer_preflight.json")

os.environ.setdefault("FINETRAINERS_ATTN_PROVIDER", "native")
os.environ.setdefault("FINETRAINERS_ATTN_CHECKS", "0")
if str(FINETRAINERS_DIR) not in sys.path:
    sys.path.insert(0, str(FINETRAINERS_DIR))

report = {
    "probe": "ella_real_ltx_finetrainers_optimizer_preflight",
    "decision": "RUNNING",
    "weights_downloaded": False,
    "optimizer_created": False,
    "optimizer_step_executed": False,
    "scheduler_step_executed": False,
    "parameter_values_updated": False,
    "model_training_started": False,
    "video_generated": False,
    "full_trainer_run": False,
    "training_backend_certified": False,
}
model = None
optimizer = None
lr_scheduler = None

def save_report():
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

try:
    # Verify the exact pinned trainer source; do not fetch, install, or modify it here.
    if not (FINETRAINERS_DIR / ".git").is_dir():
        raise RuntimeError(f"Pinned Finetrainers Git checkout missing: {FINETRAINERS_DIR}")
    commit = subprocess.check_output(
        ["git", "-C", str(FINETRAINERS_DIR), "rev-parse", "HEAD"],
        text=True, timeout=20
    ).strip()
    report["finetrainers_commit"] = commit
    if commit != EXPECTED_FINETRAINERS_COMMIT:
        raise RuntimeError(
            f"Finetrainers commit mismatch: expected {EXPECTED_FINETRAINERS_COMMIT}, got {commit}"
        )
    if not (MODEL_DIR / "config.json").is_file() or not (
        MODEL_DIR / "diffusion_pytorch_model.safetensors.index.json"
    ).is_file():
        raise RuntimeError("Existing local LTX transformer is incomplete; downloads are disabled.")

    import torch
    import diffusers
    import peft
    import accelerate
    from torch import nn
    from diffusers import LTXVideoTransformer3DModel
    from diffusers.training_utils import cast_training_params
    from peft import LoraConfig
    from finetrainers.config import ModelType, TrainingType
    from finetrainers.patches import perform_patches_for_training
    from finetrainers.optimizer import get_optimizer, get_lr_scheduler
    from finetrainers.parallel import ParallelBackendEnum
    from finetrainers.utils import apply_activation_checkpointing

    report["versions"] = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "diffusers": diffusers.__version__,
        "peft": peft.__version__,
        "accelerate": accelerate.__version__,
    }
    if sys.version_info[:2] != (3, 10):
        raise RuntimeError(f"Expected Python 3.10, got {sys.version}")
    if not torch.__version__.startswith("2.5.1"):
        raise RuntimeError(f"Expected torch 2.5.1, got {torch.__version__}")
    if diffusers.__version__ != "0.33.0":
        raise RuntimeError(f"Expected Diffusers 0.33.0, got {diffusers.__version__}")
    if peft.__version__ != "0.14.0":
        raise RuntimeError(f"Expected PEFT 0.14.0, got {peft.__version__}")
    if accelerate.__version__ != "1.1.1":
        raise RuntimeError(f"Expected Accelerate 1.1.1, got {accelerate.__version__}")
    if not torch.cuda.is_available() or torch.cuda.device_count() < 1:
        raise RuntimeError("CUDA GPU is unavailable.")

    gpu = torch.cuda.get_device_properties(0)
    free_before, total = torch.cuda.mem_get_info(0)
    report["gpu"] = {
        "name": gpu.name,
        "total_gib": round(total / 1024**3, 3),
        "free_before_gib": round(free_before / 1024**3, 3),
    }
    if "T4" not in gpu.name:
        raise RuntimeError(f"Expected Tesla T4, got {gpu.name}")
    torch.cuda.set_device(0)

    # Apply the same model-specific patches that Finetrainers applies in SFTTrainer.run().
    patch_args = SimpleNamespace(
        model_name=ModelType.LTX_VIDEO,
        training_type=TrainingType.LORA,
        layerwise_upcasting_modules=[],
    )
    patch_backend = SimpleNamespace(tensor_parallel_enabled=False)
    perform_patches_for_training(patch_args, patch_backend)
    report["finetrainers_training_patches_applied"] = True
    report["attention_provider"] = os.environ["FINETRAINERS_ATTN_PROVIDER"]

    # Reuse the already-downloaded transformer only.
    model = LTXVideoTransformer3DModel.from_pretrained(
        str(MODEL_DIR),
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
        use_safetensors=True,
        local_files_only=True,
    )
    report["base_model_loaded"] = True

    # Mirror Finetrainers SFTTrainer._prepare_trainable_parameters().
    for param in model.parameters():
        param.requires_grad_(False)
    target_regex = r"(transformer_blocks|single_transformer_blocks).*(to_q|to_k|to_v|to_out.0)"
    lora_config = LoraConfig(
        r=4,
        lora_alpha=4,
        init_lora_weights=True,
        target_modules=target_regex,
    )
    model.add_adapter(lora_config)
    cast_training_params([model], dtype=torch.float32)

    adapters = [(name, p) for name, p in model.named_parameters() if p.requires_grad]
    if not adapters:
        raise RuntimeError("Finetrainers-style add_adapter produced no trainable parameters.")
    if any(p.dtype != torch.float32 for _, p in adapters):
        raise RuntimeError("Trainable LoRA parameters are not all FP32.")
    base_trainables = [
        name for name, p in model.named_parameters()
        if p.requires_grad and "lora_" not in name
    ]
    if base_trainables:
        raise RuntimeError(f"Unexpected trainable base parameters: {base_trainables[:10]}")

    model.to(device="cuda:0")
    model.train()

    # Match the full activation-checkpointing path used by Finetrainers when enabled.
    model = apply_activation_checkpointing(model, checkpointing_type="full")
    report["gradient_checkpointing_applied"] = True
    report["lora_parameter_count"] = sum(p.numel() for _, p in adapters)
    report["trainable_tensor_count"] = len(adapters)
    report["base_parameters_trainable"] = len(base_trainables)
    report["precision"] = "FP16 frozen LTX base; FP32 trainable LoRA adapters"

    # Use Finetrainers' own optimizer and scheduler factories (Accelerate backend path).
    optimizer = get_optimizer(
        parallel_backend=ParallelBackendEnum.ACCELERATE,
        name="adamw",
        model_parts=[model],
        learning_rate=5e-5,
        beta1=0.9,
        beta2=0.99,
        epsilon=1e-8,
        weight_decay=1e-4,
        fused=False,
    )
    report["optimizer_created"] = True
    lr_scheduler = get_lr_scheduler(
        parallel_backend=ParallelBackendEnum.ACCELERATE,
        name="constant_with_warmup",
        optimizer=optimizer,
        num_warmup_steps=10,
        num_training_steps=100,
    )
    report["lr_scheduler_created"] = True

    trainable_ids = {id(p) for _, p in adapters}
    optimizer_ids = {
        id(p)
        for group in optimizer.param_groups
        for p in group["params"]
    }
    report["optimizer_parameter_count"] = sum(
        p.numel() for group in optimizer.param_groups for p in group["params"]
    )
    report["optimizer_parameter_ids_match_lora"] = optimizer_ids == trainable_ids
    report["optimizer_state_entries_before_step"] = len(optimizer.state)
    report["optimizer_class"] = type(optimizer).__name__
    report["lr_scheduler_class"] = type(lr_scheduler).__name__
    report["learning_rate"] = optimizer.param_groups[0]["lr"]
    if optimizer_ids != trainable_ids:
        raise RuntimeError("Finetrainers optimizer parameter groups do not match LoRA-only parameters.")
    if len(optimizer.state) != 0:
        raise RuntimeError("Optimizer unexpectedly allocated state before any optimizer step.")

    # One small real-transformer patched forward/backward, with checkpointing active.
    cfg = model.config
    patch_size = int(getattr(cfg, "patch_size", 1))
    patch_size_t = int(getattr(cfg, "patch_size_t", 1))
    latent_channels = int(cfg.in_channels) // (patch_size * patch_size * patch_size_t)
    frames, latent_h, latent_w = 2, 4, 4
    if frames % patch_size_t or latent_h % patch_size or latent_w % patch_size:
        raise RuntimeError("Probe latent grid is not divisible by the LTX patch configuration.")
    bsz, text_tokens = 1, 4
    seq_len = (frames // patch_size_t) * (latent_h // patch_size) * (latent_w // patch_size)
    latent_grid = torch.randn(
        bsz, latent_channels, frames, latent_h, latent_w,
        device="cuda:0", dtype=torch.float16,
    )
    hidden_states = latent_grid.reshape(
        bsz,
        latent_channels,
        frames // patch_size_t,
        patch_size_t,
        latent_h // patch_size,
        patch_size,
        latent_w // patch_size,
        patch_size,
    ).permute(0, 2, 4, 6, 1, 3, 5, 7).flatten(4, 7).flatten(1, 3)
    if tuple(hidden_states.shape) != (bsz, seq_len, int(cfg.in_channels)):
        raise RuntimeError(f"Unexpected patchified input shape: {tuple(hidden_states.shape)}")

    encoder_hidden_states = torch.randn(
        bsz, text_tokens, int(cfg.caption_channels),
        device="cuda:0", dtype=torch.float16,
    )
    encoder_attention_mask = torch.ones(
        bsz, text_tokens, device="cuda:0", dtype=torch.bool,
    )
    timestep = torch.tensor([500], device="cuda:0", dtype=torch.long)

    adapter_snapshot = {
        name: p.detach().cpu().clone()
        for name, p in adapters
    }
    model.zero_grad(set_to_none=True)
    torch.cuda.reset_peak_memory_stats(0)

    output = model(
        hidden_states=hidden_states,
        encoder_hidden_states=encoder_hidden_states,
        timestep=timestep,
        encoder_attention_mask=encoder_attention_mask,
        num_frames=frames,
        height=latent_h,
        width=latent_w,
        return_dict=True,
    )
    sample = output.sample if hasattr(output, "sample") else output[0]
    if sample.ndim != 3 or sample.shape[1] != seq_len:
        raise RuntimeError(f"Unexpected patched LTX output shape: {tuple(sample.shape)}")
    if not torch.isfinite(sample).all().item():
        raise RuntimeError("Patched LTX forward produced NaN/Inf.")
    loss = sample.float().square().mean()
    if not torch.isfinite(loss).item():
        raise RuntimeError("Loss is non-finite.")
    loss.backward()
    torch.cuda.synchronize(0)

    finite_gradients = 0
    nonzero_gradients = 0
    for name, param in adapters:
        grad = param.grad
        if grad is None:
            raise RuntimeError(f"Missing LoRA gradient: {name}")
        if not torch.isfinite(grad).all().item():
            raise RuntimeError(f"Non-finite LoRA gradient: {name}")
        finite_gradients += 1
        if grad.detach().abs().sum().item() > 0:
            nonzero_gradients += 1
    if finite_gradients == 0 or nonzero_gradients == 0:
        raise RuntimeError("No finite nonzero LoRA gradients were produced.")

    changed = [
        name for name, param in adapters
        if not torch.equal(param.detach().cpu(), adapter_snapshot[name])
    ]
    if changed:
        raise RuntimeError(f"LoRA parameter values changed without an optimizer step: {changed[:8]}")
    if len(optimizer.state) != 0:
        raise RuntimeError("Optimizer state changed despite no optimizer step.")

    free_after, total_after = torch.cuda.mem_get_info(0)
    report.update({
        "forward_backward_passed": True,
        "loss": float(loss.detach().cpu()),
        "output_shape": list(sample.shape),
        "latent_grid_shape": [bsz, latent_channels, frames, latent_h, latent_w],
        "transformer_input_shape": list(hidden_states.shape),
        "finite_gradient_tensors": finite_gradients,
        "nonzero_gradient_tensors": nonzero_gradients,
        "adapter_parameters_changed": changed,
        "optimizer_state_entries_after_backward_without_step": len(optimizer.state),
        "peak_gpu_allocated_gib": round(torch.cuda.max_memory_allocated(0) / 1024**3, 3),
        "free_gpu_after_backward_gib": round(free_after / 1024**3, 3),
        "gpu_total_after_gib": round(total_after / 1024**3, 3),
        "optimizer_step_executed": False,
        "scheduler_step_executed": False,
        "parameter_values_updated": False,
        "model_training_started": False,
        "full_trainer_run": False,
        "training_backend_certified": False,
        "scope": (
            "Pinned Finetrainers LTX training patches + add_adapter/cast_training_params + "
            "full activation checkpointing + Finetrainers AdamW/LR scheduler construction, "
            "then one synthetic 5D latent forward/backward. No optimizer or scheduler step; "
            "no dataset, VAE, text encoder, or full Trainer.run()."
        ),
        "decision": "PASS_REAL_LTX_FINETRAINERS_ADAMW_SETUP_AND_CHECKPOINTED_BACKWARD_NO_STEP",
    })

except Exception as exc:
    report["decision"] = "BLOCKED_REAL_LTX_FINETRAINERS_OPTIMIZER_PREFLIGHT"
    report["error"] = f"{type(exc).__name__}: {exc}"
    report["traceback"] = traceback.format_exc()[-12000:]
finally:
    try:
        if model is not None:
            del model
        if optimizer is not None:
            del optimizer
        if lr_scheduler is not None:
            del lr_scheduler
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
    except Exception:
        pass
    save_report()

print(json.dumps(report, indent=2, ensure_ascii=False))
print("Report:", REPORT_PATH)
if report.get("decision") != "PASS_REAL_LTX_FINETRAINERS_ADAMW_SETUP_AND_CHECKPOINTED_BACKWARD_NO_STEP":
    raise SystemExit(2)

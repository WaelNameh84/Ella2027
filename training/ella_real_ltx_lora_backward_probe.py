#!/usr/bin/env python
"""Bounded real-LTX forward/backward smoke test; never performs an optimizer step."""
import gc
import json
import sys
import traceback
from pathlib import Path

import torch
import diffusers
import peft
import accelerate
from torch import nn
from diffusers import LTXVideoTransformer3DModel
from peft import LoraConfig, get_peft_model
from accelerate import infer_auto_device_map, dispatch_model

MODEL_DIR = Path("/kaggle/working/ella_ltx_transformer_only/transformer")
REPORT_PATH = Path("/kaggle/working/ella_real_ltx_lora_backward_probe.json")

report = {
    "probe": "ella_real_ltx_forward_backward_smoke",
    "weights_downloaded": False,
    "base_model_loaded": False,
    "lora_attached": False,
    "forward_pass_executed": False,
    "backward_executed": False,
    "optimizer_created": False,
    "optimizer_step_executed": False,
    "parameter_values_updated": False,
    "model_training_started": False,
    "video_generated": False,
    "fp8_storage_cast_applied": False,
    "training_backend_certified": False,
}

model = None
try:
    if sys.version_info[:2] != (3, 10):
        raise RuntimeError(f"Expected Python 3.10, got {sys.version}")
    if not torch.__version__.startswith("2.5.1"):
        raise RuntimeError(f"Expected torch 2.5.1, got {torch.__version__}")
    if diffusers.__version__ != "0.33.0":
        raise RuntimeError(f"Expected diffusers 0.33.0, got {diffusers.__version__}")
    if peft.__version__ != "0.14.0":
        raise RuntimeError(f"Expected peft 0.14.0, got {peft.__version__}")
    if accelerate.__version__ != "1.1.1":
        raise RuntimeError(f"Expected accelerate 1.1.1, got {accelerate.__version__}")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable.")
    if torch.cuda.device_count() < 1:
        raise RuntimeError("No CUDA GPU found.")

    gpu_info = []
    for i in range(torch.cuda.device_count()):
        props = torch.cuda.get_device_properties(i)
        free, total = torch.cuda.mem_get_info(i)
        gpu_info.append({
            "index": i,
            "name": props.name,
            "total_gib": round(total / 1024**3, 3),
            "free_gib_before": round(free / 1024**3, 3),
        })
    if any("T4" not in g["name"] for g in gpu_info):
        raise RuntimeError(f"This probe expects Tesla T4 hardware: {gpu_info}")

    config_path = MODEL_DIR / "config.json"
    index_path = MODEL_DIR / "diffusion_pytorch_model.safetensors.index.json"
    if not config_path.is_file() or not index_path.is_file():
        raise RuntimeError(
            f"Local transformer files missing in {MODEL_DIR}. "
            "This probe does not download weights."
        )

    index = json.loads(index_path.read_text(encoding="utf-8"))
    shard_names = sorted(set(index.get("weight_map", {}).values()))
    if not shard_names:
        raise RuntimeError("Transformer index has no shard entries.")
    missing = [s for s in shard_names if not (MODEL_DIR / s).is_file()]
    if missing:
        raise RuntimeError(f"Missing local transformer shards: {missing}")

    report.update({
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "diffusers": diffusers.__version__,
        "peft": peft.__version__,
        "accelerate": accelerate.__version__,
        "gpus": gpu_info,
        "model_dir": str(MODEL_DIR),
        "indexed_shards": shard_names,
        "local_shard_bytes": sum((MODEL_DIR / s).stat().st_size for s in shard_names),
    })

    model = LTXVideoTransformer3DModel.from_pretrained(
        str(MODEL_DIR),
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
        use_safetensors=True,
        local_files_only=True,
    )
    report["base_model_loaded"] = True
    cfg = model.config
    report["model_config"] = {
        "in_channels": int(cfg.in_channels),
        "out_channels": int(cfg.out_channels),
        "caption_channels": int(cfg.caption_channels),
        "num_layers": int(cfg.num_layers),
        "num_attention_heads": int(cfg.num_attention_heads),
        "attention_head_dim": int(cfg.attention_head_dim),
        "patch_size": int(cfg.patch_size),
        "patch_size_t": int(cfg.patch_size_t),
    }

    suffixes = ["to_q", "to_k", "to_v", "to_out.0"]
    linear_names = [
        name for name, module in model.named_modules()
        if isinstance(module, nn.Linear)
    ]
    target_counts = {
        suffix: sum(name.endswith(suffix) for name in linear_names)
        for suffix in suffixes
    }
    targets = [suffix for suffix in suffixes if target_counts[suffix] > 0]
    if not targets:
        raise RuntimeError("No supported attention projection targets found.")

    model = get_peft_model(
        model,
        LoraConfig(
            r=4,
            lora_alpha=4,
            target_modules=targets,
            lora_dropout=0.0,
            bias="none",
            init_lora_weights=True,
        ),
    )
    adapters = [(name, param) for name, param in model.named_parameters()
                if "lora_" in name]
    if not adapters:
        raise RuntimeError("No LoRA adapter parameters were attached.")
    if any(param.dtype != torch.float32 for _, param in adapters):
        raise RuntimeError("Expected FP32 LoRA adapter parameters.")
    if any(not param.requires_grad for _, param in adapters):
        raise RuntimeError("At least one LoRA parameter is not trainable.")
    base_trainables = [
        name for name, param in model.named_parameters()
        if "lora_" not in name and param.requires_grad
    ]
    if base_trainables:
        raise RuntimeError(f"Base model parameters unexpectedly trainable: {base_trainables[:10]}")

    no_split = list(getattr(model.get_base_model(), "_no_split_modules", []) or [])
    device_map = infer_auto_device_map(
        model,
        max_memory={i: "6GiB" for i in range(torch.cuda.device_count())},
        no_split_module_classes=no_split,
        dtype=torch.float16,
    )
    used_gpu_ids = set()
    for value in device_map.values():
        if isinstance(value, int):
            used_gpu_ids.add(value)
        elif isinstance(value, str) and value.startswith("cuda:"):
            used_gpu_ids.add(int(value.split(":")[1]))
    if not used_gpu_ids or not used_gpu_ids.issubset(set(range(torch.cuda.device_count()))):
        raise RuntimeError(f"Unexpected CUDA device map: {device_map}")
    if any(value in ("cpu", "disk") for value in device_map.values()):
        raise RuntimeError(f"CPU/disk offload is not allowed: {device_map}")

    for i in range(torch.cuda.device_count()):
        torch.cuda.reset_peak_memory_stats(i)
    model = dispatch_model(model, device_map=device_map)
    for i in used_gpu_ids:
        torch.cuda.synchronize(i)

    # The v0.33.0 forward API is verified against the pinned source:
    # hidden_states [B,S,in_channels], encoder_hidden_states [B,T,caption_channels],
    # timestep [B], encoder_attention_mask [B,T], and matching RoPE grid dimensions.
    base = model.get_base_model()
    input_device = base.proj_in.weight.device
    bsz, frames, latent_h, latent_w = 1, 1, 1, 1
    seq_len = frames * latent_h * latent_w
    hidden_states = torch.randn(
        bsz, seq_len, int(cfg.in_channels),
        device=input_device, dtype=torch.float16
    )
    encoder_hidden_states = torch.randn(
        bsz, 1, int(cfg.caption_channels),
        device=input_device, dtype=torch.float16
    )
    timestep = torch.tensor([500], device=input_device, dtype=torch.long)
    encoder_attention_mask = torch.ones(
        bsz, 1, device=input_device, dtype=torch.bool
    )

    # Keep eval mode: autograd is enabled explicitly; no training-mode behavior is needed.
    model.eval()
    before = {
        name: param.detach().clone()
        for name, param in adapters
    }

    with torch.enable_grad():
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
        if sample.ndim != 3 or sample.shape[-1] != int(cfg.out_channels):
            raise RuntimeError(f"Unexpected output shape: {tuple(sample.shape)}")
        if not torch.isfinite(sample).all().item():
            raise RuntimeError("Forward output contains NaN or Inf.")
        report["forward_pass_executed"] = True
        report["forward_output_shape"] = list(sample.shape)
        report["forward_output_dtype"] = str(sample.dtype)

        loss = sample.float().square().mean()
        if not torch.isfinite(loss).item():
            raise RuntimeError("Smoke-test loss is not finite.")
        loss.backward()
        report["backward_executed"] = True
        report["loss"] = float(loss.detach().cpu())

    grad_rows = []
    for name, param in adapters:
        grad = param.grad
        if grad is None:
            grad_rows.append({"name": name, "has_grad": False})
            continue
        grad_rows.append({
            "name": name,
            "has_grad": True,
            "finite": bool(torch.isfinite(grad).all().item()),
            "grad_abs_sum": float(grad.detach().abs().sum().cpu()),
            "grad_max_abs": float(grad.detach().abs().max().cpu()),
        })
    finite_grads = [x for x in grad_rows if x.get("has_grad") and x.get("finite")]
    nonzero_grads = [x for x in finite_grads if x.get("grad_abs_sum", 0.0) > 0.0]
    if not finite_grads:
        raise RuntimeError("No finite LoRA gradients were produced.")
    if not nonzero_grads:
        raise RuntimeError("LoRA gradients are all zero.")
    if any(x.get("has_grad") and not x.get("finite") for x in grad_rows):
        raise RuntimeError("At least one LoRA gradient contains NaN or Inf.")

    changed = []
    for name, param in adapters:
        if not torch.equal(before[name], param.detach()):
            changed.append(name)
    if changed:
        raise RuntimeError(f"LoRA parameter values changed without an optimizer step: {changed[:10]}")

    memory = []
    for i in range(torch.cuda.device_count()):
        free, total = torch.cuda.mem_get_info(i)
        memory.append({
            "gpu": i,
            "name": torch.cuda.get_device_name(i),
            "allocated_gib": round(torch.cuda.memory_allocated(i) / 1024**3, 3),
            "reserved_gib": round(torch.cuda.memory_reserved(i) / 1024**3, 3),
            "peak_allocated_gib": round(torch.cuda.max_memory_allocated(i) / 1024**3, 3),
            "free_gib_after_backward": round(free / 1024**3, 3),
            "total_gib": round(total / 1024**3, 3),
        })

    report.update({
        "lora_attached": True,
        "lora_parameter_count": sum(p.numel() for _, p in adapters),
        "lora_gradient_tensors": len(finite_grads),
        "lora_nonzero_gradient_tensors": len(nonzero_grads),
        "lora_gradient_checks": grad_rows,
        "base_parameters_trainable": len(base_trainables),
        "used_gpu_ids": sorted(used_gpu_ids),
        "gpu_count_used": len(used_gpu_ids),
        "device_map": {str(k): str(v) for k, v in device_map.items()},
        "gpu_memory": memory,
        "sequence_length": seq_len,
        "synthetic_microbatch_only": True,
        "optimizer_created": False,
        "optimizer_step_executed": False,
        "parameter_values_updated": False,
        "model_training_started": False,
        "training_backend_certified": False,
        "precision": "FP16 frozen LTX transformer; FP32 LoRA adapters",
        "decision": "PASS_REAL_LTX_FORWARD_BACKWARD_LORA_GRADIENTS_NO_UPDATE",
    })

except Exception as exc:
    report.update({
        "decision": "BLOCKED_REAL_LTX_FORWARD_BACKWARD_PROBE",
        "error": f"{type(exc).__name__}: {exc}",
        "traceback": traceback.format_exc()[-14000:],
    })
finally:
    # Never leave gradient buffers resident; no optimizer or parameter update exists.
    if model is not None:
        for param in model.parameters():
            param.grad = None
    report["optimizer_created"] = False
    report["optimizer_step_executed"] = False
    report["parameter_values_updated"] = False
    report["model_training_started"] = False
    report["training_backend_certified"] = False
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print("Report saved:", REPORT_PATH)

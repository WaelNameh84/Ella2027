#!/usr/bin/env python
"""Ella real LTX transformer + LoRA load probe.

Loads only an already-downloaded transformer from local disk, attaches FP32
LoRA adapters, dispatches the model to available Tesla T4 GPU(s), and reports
memory. It performs NO forward, backward, optimizer step, training, or video
generation. It never downloads or deletes files.
"""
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
REPORT_PATH = Path("/kaggle/working/ella_real_ltx_lora_probe.json")

report = {
    "probe": "ella_real_ltx_lora_load_only",
    "weights_downloaded": False,
    "base_model_loaded": False,
    "lora_attached": False,
    "forward_pass_executed": False,
    "backward_executed": False,
    "optimizer_created": False,
    "model_training_started": False,
    "trainer_backend_certified": False,
    "fp8_storage_cast_applied": False,
}

model = None
try:
    if sys.version_info[:2] != (3, 10):
        raise RuntimeError(f"Expected Python 3.10, got {sys.version}")
    if not torch.__version__.startswith("2.5.1"):
        raise RuntimeError(f"Expected torch 2.5.1, got {torch.__version__}")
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
            "free_gib": round(free / 1024**3, 3),
        })
    if any("T4" not in g["name"] for g in gpu_info):
        raise RuntimeError(f"This probe expects Tesla T4 hardware: {gpu_info}")

    report.update({
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "diffusers": diffusers.__version__,
        "peft": peft.__version__,
        "accelerate": accelerate.__version__,
        "gpus": gpu_info,
        "model_dir": str(MODEL_DIR),
    })

    config_path = MODEL_DIR / "config.json"
    index_path = MODEL_DIR / "diffusion_pytorch_model.safetensors.index.json"
    if not config_path.is_file() or not index_path.is_file():
        raise RuntimeError(
            f"Local transformer files missing in {MODEL_DIR}. "
            "This script does not download weights."
        )

    index = json.loads(index_path.read_text(encoding="utf-8"))
    shard_names = sorted(set(index.get("weight_map", {}).values()))
    if not shard_names:
        raise RuntimeError("Transformer index has no shard entries.")
    missing = [s for s in shard_names if not (MODEL_DIR / s).is_file()]
    if missing:
        raise RuntimeError(f"Missing local transformer shards: {missing}")

    report["indexed_shards"] = shard_names
    report["local_shard_bytes"] = sum((MODEL_DIR / s).stat().st_size for s in shard_names)

    model = LTXVideoTransformer3DModel.from_pretrained(
        str(MODEL_DIR),
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
        use_safetensors=True,
        local_files_only=True,
    )
    report["base_model_loaded"] = True
    report["transformer_parameters"] = sum(p.numel() for p in model.parameters())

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
    report["lora_target_counts"] = target_counts
    report["lora_target_modules"] = targets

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
    report["lora_attached"] = True
    report["lora_parameter_count"] = sum(p.numel() for _, p in adapters)
    report["lora_dtypes_before_dispatch"] = sorted({str(p.dtype) for _, p in adapters})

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
        raise RuntimeError(f"CPU/disk offload is not allowed in this probe: {device_map}")

    for i in range(torch.cuda.device_count()):
        torch.cuda.reset_peak_memory_stats(i)
    model = dispatch_model(model, device_map=device_map)
    for i in used_gpu_ids:
        torch.cuda.synchronize(i)

    memory = []
    for i in range(torch.cuda.device_count()):
        free, total = torch.cuda.mem_get_info(i)
        memory.append({
            "gpu": i,
            "name": torch.cuda.get_device_name(i),
            "allocated_gib": round(torch.cuda.memory_allocated(i) / 1024**3, 3),
            "reserved_gib": round(torch.cuda.memory_reserved(i) / 1024**3, 3),
            "peak_allocated_gib": round(torch.cuda.max_memory_allocated(i) / 1024**3, 3),
            "free_gib_after_load": round(free / 1024**3, 3),
            "total_gib": round(total / 1024**3, 3),
        })

    cpu_parameter_count = sum(
        p.numel() for p in model.parameters() if p.device.type != "cuda"
    )
    if cpu_parameter_count:
        raise RuntimeError(f"{cpu_parameter_count} parameters remain off CUDA.")

    report.update({
        "used_gpu_ids": sorted(used_gpu_ids),
        "gpu_count_used": len(used_gpu_ids),
        "two_gpu_split_required": False,
        "device_map": {str(k): str(v) for k, v in device_map.items()},
        "gpu_memory": memory,
        "device_map_uses_both_t4": len(used_gpu_ids) == 2,
        "precision": "FP16 frozen LTX transformer; FP32 trainable LoRA adapters",
        "decision": "PASS_REAL_LTX_TRANSFORMER_LOADED_AND_LORA_ATTACHED_NO_TRAINING",
    })

except Exception as exc:
    report.update({
        "decision": "BLOCKED_REAL_LTX_LOCAL_LOAD_PROBE",
        "error": f"{type(exc).__name__}: {exc}",
        "traceback": traceback.format_exc()[-12000:],
    })
finally:
    report["forward_pass_executed"] = False
    report["backward_executed"] = False
    report["optimizer_created"] = False
    report["model_training_started"] = False
    report["trainer_backend_certified"] = False
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print("Report saved:", REPORT_PATH)

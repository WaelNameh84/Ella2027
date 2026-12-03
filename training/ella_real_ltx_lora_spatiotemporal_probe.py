#!/usr/bin/env python
"""Conservative real-LTX spatiotemporal smoke test; no optimizer or parameter updates."""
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
REPORT_PATH = Path("/kaggle/working/ella_real_ltx_spatiotemporal_probe.json")
SEQUENCE_SHAPES = [(1, 2, 2), (2, 2, 2), (2, 4, 4), (4, 4, 4), (4, 8, 8)]

report = {
    "probe": "ella_real_ltx_spatiotemporal_smoke",
    "weights_downloaded": False,
    "optimizer_created": False,
    "optimizer_step_executed": False,
    "parameter_values_updated": False,
    "model_training_started": False,
    "video_generated": False,
    "training_backend_certified": False,
    "spatiotemporal_shapes_requested": [list(x) for x in SEQUENCE_SHAPES],
    "stage_results": [],
}
model = None
adapter_snapshot = {}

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
    if not torch.cuda.is_available() or torch.cuda.device_count() < 1:
        raise RuntimeError("CUDA GPU is unavailable.")
    gpu_info = []
    for i in range(torch.cuda.device_count()):
        props = torch.cuda.get_device_properties(i)
        free, total = torch.cuda.mem_get_info(i)
        gpu_info.append({
            "index": i, "name": props.name,
            "total_gib": round(total / 1024**3, 3),
            "free_gib_before": round(free / 1024**3, 3),
        })
    if any("T4" not in g["name"] for g in gpu_info):
        raise RuntimeError(f"This probe expects Tesla T4 hardware: {gpu_info}")

    config_path = MODEL_DIR / "config.json"
    index_path = MODEL_DIR / "diffusion_pytorch_model.safetensors.index.json"
    if not config_path.is_file() or not index_path.is_file():
        raise RuntimeError(f"Local transformer files missing in {MODEL_DIR}; downloads are disabled.")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    shard_names = sorted(set(index.get("weight_map", {}).values()))
    if not shard_names or any(not (MODEL_DIR / s).is_file() for s in shard_names):
        raise RuntimeError("One or more local LTX transformer shards are missing.")

    report.update({
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "diffusers": diffusers.__version__,
        "peft": peft.__version__,
        "accelerate": accelerate.__version__,
        "gpus": gpu_info,
        "model_dir": str(MODEL_DIR),
        "indexed_shards": shard_names,
    })

    base_model = LTXVideoTransformer3DModel.from_pretrained(
        str(MODEL_DIR),
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
        use_safetensors=True,
        local_files_only=True,
    )
    report["base_model_loaded"] = True
    cfg = base_model.config
    suffixes = ["to_q", "to_k", "to_v", "to_out.0"]
    linear_names = [
        name for name, module in base_model.named_modules()
        if isinstance(module, nn.Linear)
    ]
    targets = [
        suffix for suffix in suffixes
        if any(name.endswith(suffix) for name in linear_names)
    ]
    if not targets:
        raise RuntimeError("No supported attention projection targets found.")

    model = get_peft_model(
        base_model,
        LoraConfig(
            r=4, lora_alpha=4, target_modules=targets,
            lora_dropout=0.0, bias="none", init_lora_weights=True,
        ),
    )
    adapters = [(name, param) for name, param in model.named_parameters()
                if "lora_" in name]
    if not adapters:
        raise RuntimeError("No LoRA adapters attached.")
    if any(p.dtype != torch.float32 or not p.requires_grad for _, p in adapters):
        raise RuntimeError("LoRA adapters must be trainable FP32 parameters.")
    base_trainables = [
        name for name, p in model.named_parameters()
        if "lora_" not in name and p.requires_grad
    ]
    if base_trainables:
        raise RuntimeError(f"Base parameters unexpectedly trainable: {base_trainables[:8]}")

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
        raise RuntimeError(f"CPU/disk offload is forbidden: {device_map}")

    model = dispatch_model(model, device_map=device_map)
    for i in used_gpu_ids:
        torch.cuda.synchronize(i)
    base = model.get_base_model()
    input_device = base.proj_in.weight.device
    model.eval()
    adapter_snapshot = {
        name: param.detach().cpu().clone()
        for name, param in adapters
    }
    report["used_gpu_ids"] = sorted(used_gpu_ids)
    report["device_map"] = {str(k): str(v) for k, v in device_map.items()}
    report["lora_parameter_count"] = sum(p.numel() for _, p in adapters)
    report["base_parameters_trainable"] = len(base_trainables)
    report["precision"] = "FP16 frozen LTX transformer; FP32 LoRA adapters"
    patch_size = int(getattr(cfg, "patch_size", 1))
    patch_size_t = int(getattr(cfg, "patch_size_t", 1))
    if patch_size < 1 or patch_size_t < 1:
        raise RuntimeError(f"Invalid model patch sizes: spatial={patch_size}, temporal={patch_size_t}")
    if int(cfg.in_channels) % (patch_size * patch_size * patch_size_t) != 0:
        raise RuntimeError(
            "Model in_channels is incompatible with configured patch sizes: "
            f"in_channels={cfg.in_channels}, patch_size={patch_size}, patch_size_t={patch_size_t}"
        )
    latent_channels = int(cfg.in_channels) // (patch_size * patch_size * patch_size_t)
    report["patch_config"] = {
        "patch_size": patch_size,
        "patch_size_t": patch_size_t,
        "latent_channels": latent_channels,
    }
    report["input_layout"] = (
        "real 5D latent grid [B,C,F,H,W], patchified with the LTX pipeline ordering "
        "to [B,F/patch_size_t*H/patch_size*W/patch_size,in_channels]; "
        "forward receives original latent F,H,W for 3D RoPE"
    )
    report["input_layout_verified"] = True

    for frames, latent_h, latent_w in SEQUENCE_SHAPES:
        if frames % patch_size_t or latent_h % patch_size or latent_w % patch_size:
            raise RuntimeError(
                f"Requested latent grid {(frames, latent_h, latent_w)} is not divisible "
                f"by temporal/spatial patch sizes {(patch_size_t, patch_size)}"
            )
        seq_len = (frames // patch_size_t) * (latent_h // patch_size) * (latent_w // patch_size)
        model.zero_grad(set_to_none=True)
        gc.collect()
        torch.cuda.empty_cache()
        free_before = {
            i: round(torch.cuda.mem_get_info(i)[0] / 1024**3, 3)
            for i in used_gpu_ids
        }
        stage = {
            "sequence_length": seq_len,
            "frames": frames,
            "latent_height": latent_h,
            "latent_width": latent_w,
            "latent_grid_shape": [1, latent_channels, frames, latent_h, latent_w],
            "patchified_hidden_states_shape": [1, seq_len, int(cfg.in_channels)],
            "patch_size": patch_size,
            "patch_size_t": patch_size_t,
            "forward_rope_grid": {"num_frames": frames, "height": latent_h, "width": latent_w},
            "free_gib_before": free_before,
            "status": "RUNNING",
        }
        try:
            for i in used_gpu_ids:
                torch.cuda.reset_peak_memory_stats(i)
            bsz, text_tokens = 1, 4
            # Build a real video-shaped latent grid and patchify with LTX pipeline ordering.
            latent_grid = torch.randn(
                bsz, latent_channels, frames, latent_h, latent_w,
                device=input_device, dtype=torch.float16,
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
            expected_tokens = (
                (frames // patch_size_t) * (latent_h // patch_size) * (latent_w // patch_size)
            )
            if tuple(hidden_states.shape) != (bsz, expected_tokens, int(cfg.in_channels)):
                raise RuntimeError(
                    "LTX patchification mismatch: "
                    f"got {tuple(hidden_states.shape)}, expected "
                    f"{(bsz, expected_tokens, int(cfg.in_channels))}"
                )
            encoder_hidden_states = torch.randn(
                bsz, text_tokens, int(cfg.caption_channels),
                device=input_device, dtype=torch.float16,
            )
            timestep = torch.tensor([500], device=input_device, dtype=torch.long)
            encoder_attention_mask = torch.ones(
                bsz, text_tokens, device=input_device, dtype=torch.bool,
            )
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
                if sample.ndim != 3 or sample.shape[1] != seq_len or sample.shape[-1] != int(cfg.out_channels):
                    raise RuntimeError(f"Unexpected output shape: {tuple(sample.shape)}")
                if not torch.isfinite(sample).all().item():
                    raise RuntimeError("Forward output contains NaN/Inf.")
                loss = sample.float().square().mean()
                if not torch.isfinite(loss).item():
                    raise RuntimeError("Loss contains NaN/Inf.")
                loss_value = float(loss.detach().cpu())
                loss.backward()

            finite_count = 0
            nonzero_count = 0
            for _, param in adapters:
                grad = param.grad
                if grad is not None:
                    if not torch.isfinite(grad).all().item():
                        raise RuntimeError("A LoRA gradient contains NaN/Inf.")
                    finite_count += 1
                    if grad.detach().abs().sum().item() > 0:
                        nonzero_count += 1
            if finite_count == 0 or nonzero_count == 0:
                raise RuntimeError("No finite nonzero LoRA gradients were produced.")

            for i in used_gpu_ids:
                torch.cuda.synchronize(i)
            stage.update({
                "status": "PASS",
                "output_shape": list(sample.shape),
                "loss": loss_value,
                "finite_gradient_tensors": finite_count,
                "nonzero_gradient_tensors": nonzero_count,
                "gpu_memory": {
                    i: {
                        "allocated_gib": round(torch.cuda.memory_allocated(i) / 1024**3, 3),
                        "reserved_gib": round(torch.cuda.memory_reserved(i) / 1024**3, 3),
                        "peak_allocated_gib": round(torch.cuda.max_memory_allocated(i) / 1024**3, 3),
                        "free_gib_after_backward": round(torch.cuda.mem_get_info(i)[0] / 1024**3, 3),
                        "total_gib": round(torch.cuda.mem_get_info(i)[1] / 1024**3, 3),
                    } for i in used_gpu_ids
                },
            })
            report["stage_results"].append(stage)
            print(json.dumps(stage, indent=2))
            del output, sample, loss, latent_grid, hidden_states, encoder_hidden_states, timestep, encoder_attention_mask
            model.zero_grad(set_to_none=True)
            gc.collect()
            torch.cuda.empty_cache()
        except Exception as stage_exc:
            stage.update({
                "status": "BLOCKED",
                "error": f"{type(stage_exc).__name__}: {stage_exc}",
                "traceback": traceback.format_exc()[-6000:],
            })
            report["stage_results"].append(stage)
            print(json.dumps(stage, indent=2))
            report["stopped_at_sequence_length"] = seq_len
            break

    changed = [
        name for name, param in adapters
        if not torch.equal(adapter_snapshot[name], param.detach().cpu())
    ]
    report["parameter_values_updated"] = bool(changed)
    report["changed_adapter_parameters"] = changed[:20]
    if changed:
        raise RuntimeError("Adapter parameter values changed; probe must not update weights.")
    if report["stage_results"] and all(x["status"] == "PASS" for x in report["stage_results"]) and len(report["stage_results"]) == len(SEQUENCE_SHAPES):
        report["decision"] = "PASS_REAL_LTX_SPATIOTEMPORAL_FORWARD_BACKWARD_NO_UPDATE"
    elif report["stage_results"] and report["stage_results"][0]["status"] == "PASS":
        report["decision"] = "PARTIAL_REAL_LTX_SPATIOTEMPORAL_PROBE_STOPPED_SAFELY"
    else:
        report["decision"] = "BLOCKED_REAL_LTX_SPATIOTEMPORAL_PROBE"

except Exception as exc:
    report.update({
        "decision": "BLOCKED_SEQUENCE_SCALING_SMOKE",
        "fatal_error": f"{type(exc).__name__}: {exc}",
        "traceback": traceback.format_exc()[-12000:],
    })
finally:
    report["weights_downloaded"] = False
    report["optimizer_created"] = False
    report["optimizer_step_executed"] = False
    report["model_training_started"] = False
    report["training_backend_certified"] = False
    if model is not None:
        for param in model.parameters():
            param.grad = None
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n========== ELLA TRUE SPATIOTEMPORAL LTX PROBE SUMMARY ==========")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Report saved:", REPORT_PATH)
    model = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

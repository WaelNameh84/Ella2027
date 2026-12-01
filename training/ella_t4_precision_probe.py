#!/usr/bin/env python3
"""No-weight T4 precision capability probe. Does not certify a trainer backend."""
from __future__ import annotations
import argparse, json, time
from pathlib import Path

def run_probe() -> dict:
    report = {
        "tool": "ella-t4-precision-probe",
        "version": "1.0.0",
        "weights_downloaded": False,
        "training_started": False,
        "trainer_backend_certified": False,
        "tests": {},
        "decision": "BLOCKED",
    }
    try:
        import torch
    except Exception as exc:
        report["error"] = f"pytorch_unavailable: {type(exc).__name__}: {exc}"
        return report

    report["torch_version"] = torch.__version__
    report["cuda_available"] = bool(torch.cuda.is_available())
    if not torch.cuda.is_available():
        report["error"] = "CUDA GPU unavailable; precision probe not run."
        return report

    device = torch.device("cuda:0")
    props = torch.cuda.get_device_properties(device)
    cc = f"{props.major}.{props.minor}"
    report["gpu"] = {
        "name": props.name,
        "compute_capability": cc,
        "vram_total_gib": round(props.total_memory / (1024 ** 3), 3),
        "native_fp8_tensor_cores_expected": (props.major, props.minor) >= (8, 9),
        "native_bf16_tensor_cores_expected": props.major >= 8,
    }
    torch.manual_seed(2027)
    torch.cuda.reset_peak_memory_stats(device)
    started = time.perf_counter()

    # Test A: FP16 matmul + backward, independent of any video model.
    try:
        a = torch.randn((256, 256), device=device, dtype=torch.float16, requires_grad=True)
        b = torch.randn((256, 256), device=device, dtype=torch.float16, requires_grad=True)
        loss = (a @ b).float().square().mean()
        loss.backward()
        torch.cuda.synchronize()
        report["tests"]["fp16_matmul_backward"] = {
            "ok": bool(torch.isfinite(loss).item() and torch.isfinite(a.grad).all().item()),
            "loss_finite": bool(torch.isfinite(loss).item()),
        }
    except Exception as exc:
        report["tests"]["fp16_matmul_backward"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # Test B: FP8 storage round-trip followed by FP16 compute/backward.
    # This is deliberately NOT called native FP8 compute or finetrainers compatibility.
    try:
        fp8_dtype = getattr(torch, "float8_e4m3fn", None)
        if fp8_dtype is None:
            raise RuntimeError("torch.float8_e4m3fn dtype is unavailable")
        x = torch.randn((256, 256), device=device, dtype=torch.float16)
        scale = x.abs().amax().clamp_min(1e-6) / 448.0
        packed = (x / scale).clamp(-448, 448).to(fp8_dtype)
        restored = packed.to(torch.float16) * scale
        w = torch.randn((256, 128), device=device, dtype=torch.float16, requires_grad=True)
        out = restored @ w
        loss = out.float().square().mean()
        loss.backward()
        torch.cuda.synchronize()
        report["tests"]["fp8_storage_roundtrip_fp16_compute_backward"] = {
            "ok": bool(torch.isfinite(loss).item() and torch.isfinite(w.grad).all().item()),
            "storage_dtype": str(packed.dtype),
            "compute_dtype": str(out.dtype),
            "loss_finite": bool(torch.isfinite(loss).item()),
            "relative_rmse": float(((restored - x).float().square().mean().sqrt() / x.float().square().mean().sqrt().clamp_min(1e-8)).item()),
            "scope": "FP8 cast/storage + FP16 compute only; not native FP8 matmul and not proof of finetrainers path",
        }
    except Exception as exc:
        report["tests"]["fp8_storage_roundtrip_fp16_compute_backward"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    torch.cuda.synchronize()
    report["elapsed_seconds"] = round(time.perf_counter() - started, 4)
    report["peak_allocated_vram_gib"] = round(torch.cuda.max_memory_allocated(device) / (1024 ** 3), 4)
    fp16_ok = report["tests"].get("fp16_matmul_backward", {}).get("ok", False)
    fp8_ok = report["tests"].get("fp8_storage_roundtrip_fp16_compute_backward", {}).get("ok", False)
    if fp16_ok and fp8_ok:
        report["decision"] = "BASIC_T4_FP16_AND_FP8_STORAGE_OPS_PASS__TRAINER_BACKEND_STILL_UNCERTIFIED"
    elif fp16_ok:
        report["decision"] = "FP16_BASIC_OPS_PASS__FP8_STORAGE_PATH_FAILED"
    else:
        report["decision"] = "BASIC_PRECISION_PROBE_FAILED"
    report["next_gate"] = "Inspect and test the exact pinned finetrainers fake-FP8 implementation and full LTX module forward/backward before any weights or training."
    return report

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=Path("ella_t4_precision_probe.json"))
    args = ap.parse_args()
    result = run_probe()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()

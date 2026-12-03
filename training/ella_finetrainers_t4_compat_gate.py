#!/usr/bin/env python3
"""No-weight compatibility gate for Finetrainers v0.2.0 on a single T4."""
from __future__ import annotations
import argparse, importlib, json, os, platform, shutil, subprocess, sys, time
from pathlib import Path

PIN = "358b616f504359458df2c56e4696959c22e00926"
URL = "https://github.com/huggingface/finetrainers.git"

def cmd(args, cwd=None, timeout=180):
    try:
        p = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=timeout)
        return {"returncode": p.returncode, "stdout": p.stdout[-5000:], "stderr": p.stderr[-3000:]}
    except Exception as e:
        return {"returncode": -1, "error": f"{type(e).__name__}: {e}"}

def run(output: Path) -> dict:
    r = {"tool":"ella-finetrainers-t4-compat-gate","version":"1.2.0",
         "pinned_release":"v0.2.0","pinned_commit":PIN,
         "weights_downloaded":False,"base_model_loaded":False,
         "model_training_started":False,"trainer_backend_certified":False,
         "synthetic_optimizer_step_executed":False,"checks":{}}
    r["python"] = platform.python_version()
    # Refuse the Kaggle base runtime: this gate must run in the isolated
    # Python 3.10.14 / PyTorch 2.5.1+cu124 environment.
    if not platform.python_version().startswith("3.10."):
        r["decision"] = "BLOCKED_WRONG_PYTHON_RUNTIME"
        r["required_runtime"] = "Python 3.10.14 with PyTorch 2.5.1+cu124"
        r["next_gate"] = "Run this script with /kaggle/working/ella-python310/bin/python; do not install packages into the Kaggle base runtime."
        return r
    try:
        import torch
        r["torch"] = torch.__version__
        if not torch.__version__.startswith("2.5.1"):
            r["decision"] = "BLOCKED_WRONG_TORCH_RUNTIME"
            r["required_torch"] = "2.5.1+cu124"
            r["next_gate"] = "Use the isolated Python 3.10 environment with the pinned PyTorch 2.5.1+cu124 stack."
            return r
        r["cuda_available"] = bool(torch.cuda.is_available())
        if not torch.cuda.is_available():
            r["decision"]="BLOCKED_NO_CUDA"; return r
        p=torch.cuda.get_device_properties(0)
        r["gpu"]={"name":p.name,"cc":f"{p.major}.{p.minor}",
                  "vram_total_gib":round(p.total_memory/1024**3,2)}
        if "T4" not in p.name or (p.major,p.minor)!=(7,5):
            r["decision"]="BLOCKED_UNEXPECTED_GPU"; return r
        free,total=torch.cuda.mem_get_info(0)
        r["gpu"]["vram_free_gib"]=round(free/1024**3,2)
    except Exception as e:
        r["decision"]="BLOCKED_TORCH_OR_CUDA_ERROR"
        r["error"]=f"{type(e).__name__}: {e}"; return r

    # Pin and fetch source only; sparse checkout avoids sample videos and all model files.
    src=Path(os.environ.get("ELLA_FINETRAINERS_SRC","/content/ella_work/finetrainers-v0.2.0"))
    src.parent.mkdir(parents=True,exist_ok=True)
    if not (src/".git").exists():
        if src.exists():
            r["checks"]["source_checkout"]={"ok":False,"error":f"Path exists but is not a Git checkout; preserved without deletion: {src}"}
            r["decision"]="BLOCKED_SOURCE_PATH_EXISTS_NOT_GIT"
            return r
        q=cmd(["git","init",str(src)])
        if q["returncode"]!=0:
            r["checks"]["source_checkout"]=q; r["decision"]="BLOCKED_GIT_INIT"; return r
        cmd(["git","-C",str(src),"remote","add","origin",URL])
    fetch=cmd(["git","-C",str(src),"fetch","--depth","1","origin",PIN],timeout=240)
    checkout=cmd(["git","-C",str(src),"checkout","--detach","FETCH_HEAD"]) if fetch["returncode"]==0 else {"returncode":-1,"stderr":"fetch failed"}
    head=cmd(["git","-C",str(src),"rev-parse","HEAD"]) if checkout["returncode"]==0 else {"returncode":-1}
    pinned=head.get("stdout","").strip()==PIN
    r["checks"]["source_checkout"]={"ok":pinned,"commit":head.get("stdout","").strip(),
                                     "fetch_error":fetch.get("stderr","")[-1000:]}
    if not pinned:
        r["decision"]="BLOCKED_PINNED_SOURCE_UNAVAILABLE"; return r

    # Static verification of the pinned LTX trainer route and T4 precision controls.
    required=[
      src/"train.py",
      src/"finetrainers/args.py",
      src/"finetrainers/models/ltx_video/base_specification.py",
      src/"examples/training/sft/ltx_video/crush_smol_lora/train.sh",
      src/"docs/environment.md",
    ]
    missing=[str(x.relative_to(src)) for x in required if not x.is_file()]
    args_text=(src/"finetrainers/args.py").read_text(errors="replace") if (src/"finetrainers/args.py").is_file() else ""
    env_text=(src/"docs/environment.md").read_text(errors="replace") if (src/"docs/environment.md").is_file() else ""
    train_text=(src/"examples/training/sft/ltx_video/crush_smol_lora/train.sh").read_text(errors="replace") if (src/"examples/training/sft/ltx_video/crush_smol_lora/train.sh").is_file() else ""
    flags={k:(k in args_text) for k in ["transformer_dtype","text_encoder_dtype","vae_dtype","layerwise_upcasting_modules"]}
    r["checks"]["pinned_ltx_source"]={"ok":not missing,"missing":missing,"precision_flags_found":flags,
       "reference_environment_mentions_python_3_10_14":"Python version: 3.10.14" in env_text,
       "reference_environment_mentions_torch_2_5_1":"2.5.1+cu124" in env_text,
       "upstream_example_uses_two_gpus":"NUM_GPUS=2" in train_text}
    if missing or not all(flags.values()):
        r["decision"]="BLOCKED_PINNED_LTX_SOURCE_OR_FLAGS_MISSING"; return r

    # Environment parity is reported explicitly; do not silently certify a different stack.
    py_ok=platform.python_version().startswith("3.10.")
    torch_ok=torch.__version__.startswith("2.5.1")
    r["checks"]["reference_environment_parity"]={
      "python_3_10":py_ok,"torch_2_5_1":torch_ok,
      "exact_reference_stack":False,
      "note":"Python 3.10.14 / PyTorch 2.5.1+cu124 match the documented core runtime, but installed dependency releases are not an exact match to upstream dev pins; upstream evidence is on A100, not T4."
    }

    # Check installed modules without installing or downloading anything.
    versions={}
    for name in ["diffusers","peft","transformers","accelerate","bitsandbytes"]:
        try:
            m=importlib.import_module(name)
            versions[name]=getattr(m,"__version__","installed")
        except Exception as e:
            versions[name]=f"MISSING_OR_IMPORT_ERROR: {type(e).__name__}: {e}"
    r["installed_packages"]=versions

    # T4 has no native FP8 tensor cores. Do NOT cast module storage to FP8 here.
    # Test the supported FP16 + PEFT LoRA + AdamW path only.
    # This synthetic test does NOT certify the full LTX trainer or memory fit.
    test={"ok":False,"scope":"synthetic FP16 linear module only; not full LTX architecture"}
    try:
        from peft import LoraConfig, get_peft_model
        from torch import nn
        class TinyBlock(nn.Module):
            def __init__(self):
                super().__init__(); self.to_q=nn.Linear(256,128,bias=False)
            def forward(self,x): return self.to_q(x)
        base=TinyBlock().to(device="cuda",dtype=torch.float16)
        for z in base.parameters(): z.requires_grad_(False)
        # PEFT's default autocast_adapter_dtype=True keeps trainable LoRA weights in FP32.
        # FP16 LoRA parameters with AdamW's default epsilon can underflow and produce NaNs on T4.
        model=get_peft_model(base,LoraConfig(r=4,lora_alpha=4,target_modules=["to_q"],
                                  lora_dropout=0.0,bias="none"))
        trainable=[z for z in model.parameters() if z.requires_grad]
        if not trainable: raise RuntimeError("PEFT produced no trainable adapter parameters")
        bad_dtypes=[str(z.dtype) for z in trainable if z.dtype != torch.float32]
        if bad_dtypes:
            raise RuntimeError(f"LoRA adapters must remain FP32 for stable AdamW updates; got {bad_dtypes}")
        opt=torch.optim.AdamW(trainable,lr=1e-4,eps=1e-8)
        torch.cuda.reset_peak_memory_stats(0)
        losses=[]
        gradient_report=[]
        for step in range(2):
            opt.zero_grad(set_to_none=True)
            x=torch.randn(2,8,256,device="cuda",dtype=torch.float16)
            y=model(x)
            loss=y.float().square().mean()
            if not torch.isfinite(loss).item():
                raise RuntimeError(f"Non-finite loss at step {step}: {loss.detach().item()}")
            loss.backward()
            missing=[name for name,z in model.named_parameters() if z.requires_grad and z.grad is None]
            nonfinite=[name for name,z in model.named_parameters()
                       if z.requires_grad and z.grad is not None and not torch.isfinite(z.grad).all().item()]
            gradient_report.append({"step":step+1,"missing_gradients":missing,
                                    "nonfinite_gradients":nonfinite})
            if missing or nonfinite:
                raise RuntimeError(f"Invalid LoRA gradients at step {step+1}: {gradient_report[-1]}")
            opt.step()
            if not all(torch.isfinite(z).all().item() for z in trainable):
                raise RuntimeError(f"Non-finite LoRA weights after optimizer step {step+1}")
            losses.append(float(loss.detach().item()))
        torch.cuda.synchronize()
        test={"ok":True,"steps":2,"trainable_parameter_count":sum(z.numel() for z in trainable),
              "losses_finite":all(__import__("math").isfinite(x) for x in losses),
              "diffusers_layerwise_casting_api_imported":False,\n              "diffusers_layerwise_casting_tested":False,
              "fp8_storage_cast_applied":False,
              "precision":"FP16 frozen base and activations; FP32 trainable LoRA adapters and loss accumulation",
              "gradient_report":gradient_report,
              "peak_allocated_vram_gib":round(torch.cuda.max_memory_allocated(0)/1024**3,4),
              "scope":"PEFT LoRA + AdamW with FP32 adapters over an FP16 synthetic linear module; Diffusers layerwise casting not tested; not full LTX transformer"}
        r["synthetic_optimizer_step_executed"]=True
        del model,base,opt
        torch.cuda.empty_cache()
    except Exception as e:
        test={"ok":False,"error":f"{type(e).__name__}: {e}",
              "scope":"synthetic FP16 PEFT integration only; no LTX weights loaded"}
    r["checks"]["synthetic_peft_optimizer"]=test

    if not test["ok"]:
        r["decision"]="BLOCKED_SYNTHETIC_FP16_PEFT_OPTIMIZER_TEST"
    elif not r["checks"]["reference_environment_parity"]["exact_reference_stack"]:
        r["decision"]="PASS_FP16_TOY_LORA_ONLY__ENVIRONMENT_NOT_UPSTREAM_CERTIFIED"
    else:
        r["decision"]="PASS_FP16_TOY_LORA_ONLY__FULL_LTX_TRANSFORMER_STILL_UNCERTIFIED"
    r["next_gate"]="Do not download weights yet. Next run a separately authorized minimal real LTX transformer/LoRA memory test in FP16. Do not use FP8 storage casting on T4. Full LTX certification requires actual base weights."
    return r

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--output",type=Path,default=Path("/content/ella_work/ella_finetrainers_t4_compat.json"))
    a=ap.parse_args()
    t=time.time(); result=run(a.output); result["elapsed_seconds"]=round(time.time()-t,2)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print(json.dumps(result,indent=2,ensure_ascii=False))
if __name__=="__main__": main()

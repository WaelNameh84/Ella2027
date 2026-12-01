#!/usr/bin/env python3
"""Backend-neutral LoRA lifecycle and training loop for Ella.

The selected model backend must supply a model, optimizer and batch->loss function.
This module does not claim that arbitrary video diffusion architectures are trainable:
architecture-specific forward/noise-conditioning remains the backend's responsibility.
"""
from __future__ import annotations
import argparse, json, math, os, random, shutil, tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

@dataclass
class RuntimeConfig:
    base_model_id: str
    base_model_revision: str | None = None
    adapter_name: str = "ella_character"
    output_dir: str = "ella_adapter"
    rank: int = 4
    alpha: int = 8
    learning_rate: float = 1e-4
    max_steps: int = 500
    gradient_accumulation_steps: int = 4
    checkpoint_every: int = 100
    precision: str = "fp16"
    seed: int = 2027
    allow_training: bool = False

    def validate(self) -> None:
        if not self.base_model_id.strip(): raise ValueError("base_model_id is required")
        if self.rank < 1 or self.alpha < 1: raise ValueError("rank and alpha must be positive")
        if self.max_steps < 1 or self.gradient_accumulation_steps < 1: raise ValueError("steps and accumulation must be positive")
        if self.precision not in {"fp32", "fp16", "bf16"}: raise ValueError("unsupported precision")
        if not math.isfinite(self.learning_rate) or self.learning_rate <= 0:
            raise ValueError("learning_rate must be finite and positive")
        if self.checkpoint_every < 0:
            raise ValueError("checkpoint_every cannot be negative")

def preflight(required_vram_gib: float, device_index: int = 0) -> dict[str, Any]:
    try:
        import torch
    except ImportError:
        return {"ok": False, "reason": "pytorch_not_installed", "cuda": False}
    if not torch.cuda.is_available():
        return {"ok": False, "reason": "cuda_unavailable", "cuda": False}
    props = torch.cuda.get_device_properties(device_index)
    free, total = torch.cuda.mem_get_info(device_index)
    free_gib, total_gib = free / 1024**3, total / 1024**3
    return {"ok": free_gib >= required_vram_gib, "cuda": True,
            "device": props.name, "total_vram_gib": round(total_gib, 2),
            "free_vram_gib": round(free_gib, 2),
            "required_free_vram_gib": required_vram_gib,
            "reason": None if free_gib >= required_vram_gib else "insufficient_free_vram"}

def attach_peft_adapter(model: Any, config: RuntimeConfig) -> Any:
    """Attach a PEFT LoRA to a model after the backend has selected target modules."""
    try:
        from peft import LoraConfig, get_peft_model
    except ImportError as exc:
        raise RuntimeError("Install a PEFT version compatible with the selected model backend") from exc
    targets = getattr(model, "ella_lora_target_modules", None)
    if not targets:
        raise RuntimeError("Backend must define model.ella_lora_target_modules after architecture inspection")
    lora = LoraConfig(r=config.rank, lora_alpha=config.alpha, target_modules=targets,
                      lora_dropout=0.05, bias="none")
    return get_peft_model(model, lora, adapter_name=config.adapter_name)

def save_checkpoint(adapter_model: Any, optimizer: Any, step: int, config: RuntimeConfig,
                    output_dir: str | Path, scheduler: Any = None,
                    sampler: Any = None) -> Path:
    root = Path(output_dir); root.mkdir(parents=True, exist_ok=True)
    target = root / f"checkpoint-{step:08d}"
    temp = Path(tempfile.mkdtemp(prefix=".ella-checkpoint-", dir=root))
    try:
        adapter_model.save_pretrained(temp / "adapter")
        import torch
        state = {"step": step, "optimizer": optimizer.state_dict(),
                 "python_rng": random.getstate(), "torch_rng": torch.get_rng_state()}
        if torch.cuda.is_available(): state["cuda_rng"] = torch.cuda.get_rng_state_all()
        if scheduler is not None: state["scheduler"] = scheduler.state_dict()
        if sampler is not None and callable(getattr(sampler, "state_dict", None)):
            state["sampler"] = sampler.state_dict()
        torch.save(state, temp / "trainer_state.pt")
        (temp / "runtime_config.json").write_text(json.dumps(asdict(config), indent=2) + "\n")
        if target.exists(): shutil.rmtree(target)
        temp.rename(target)
    except Exception:
        shutil.rmtree(temp, ignore_errors=True); raise
    latest_tmp = root / ".LATEST.tmp"
    latest_tmp.write_text(target.name + "\n")
    latest_tmp.replace(root / "LATEST")
    return target

def load_checkpoint(adapter_model: Any, optimizer: Any, output_dir: str | Path,
                    scheduler: Any = None, checkpoint: str | Path | None = None,
                    sampler: Any = None, config: RuntimeConfig | None = None) -> int:
    import torch
    root = Path(output_dir)
    if checkpoint is None:
        marker = root / "LATEST"
        if not marker.is_file(): raise FileNotFoundError("No LATEST checkpoint found")
        checkpoint = root / marker.read_text().strip()
    checkpoint = Path(checkpoint).resolve()
    root_resolved = root.resolve()
    if not checkpoint.is_relative_to(root_resolved):
        raise ValueError("Checkpoint path must stay inside output_dir")
    config_path, state_path = checkpoint / "runtime_config.json", checkpoint / "trainer_state.pt"
    if not config_path.is_file() or not state_path.is_file() or not (checkpoint / "adapter").is_dir():
        raise FileNotFoundError("Checkpoint is incomplete")
    saved_config = json.loads(config_path.read_text())
    if config is not None:
        for key in ("base_model_id", "base_model_revision", "adapter_name", "rank", "alpha"):
            if saved_config.get(key) != getattr(config, key):
                raise ValueError(f"Checkpoint configuration mismatch: {key}")
    adapter_name = saved_config.get("adapter_name") or getattr(adapter_model, "active_adapter", "default")
    adapter_model.load_adapter(str(checkpoint / "adapter"), adapter_name=adapter_name)
    state = torch.load(checkpoint / "trainer_state.pt", map_location="cpu", weights_only=False)
    optimizer.load_state_dict(state["optimizer"])
    if scheduler is not None and "scheduler" in state: scheduler.load_state_dict(state["scheduler"])
    if sampler is not None and "sampler" in state:
        load_sampler = getattr(sampler, "load_state_dict", None)
        if not callable(load_sampler):
            raise RuntimeError("Checkpoint contains sampler state but sampler cannot restore it")
        load_sampler(state["sampler"])
    random.setstate(state["python_rng"]); torch.set_rng_state(state["torch_rng"])
    if torch.cuda.is_available() and "cuda_rng" in state: torch.cuda.set_rng_state_all(state["cuda_rng"])
    return int(state["step"])

def train(adapter_model: Any, dataloader: Any, optimizer: Any,
          loss_fn: Callable[[Any, Any], Any], config: RuntimeConfig,
          scheduler: Any = None, resume: bool = False,
          required_vram_gib: float | None = None) -> dict[str, Any]:
    """Run a backend-supplied loss loop. loss_fn(model,batch) returns scalar torch loss."""
    config.validate()
    if not config.allow_training: raise RuntimeError("Training is locked: set allow_training=True only after license, backend and hardware gates pass")
    if required_vram_gib is not None:
        check = preflight(required_vram_gib)
        if not check["ok"]: raise RuntimeError("GPU preflight failed: " + json.dumps(check))
    import torch
    random.seed(config.seed); torch.manual_seed(config.seed)
    if torch.cuda.is_available(): torch.cuda.manual_seed_all(config.seed)
    sampler = getattr(dataloader, "sampler", None)
    if sampler is None:
        sampler = getattr(getattr(dataloader, "batch_sampler", None), "sampler", None)
    step = load_checkpoint(adapter_model, optimizer, config.output_dir, scheduler,
                           sampler=sampler, config=config) if resume else 0
    adapter_model.train(); optimizer.zero_grad(set_to_none=True)
    micro = 0; losses = []
    while step < config.max_steps:
        progressed = False
        for batch in dataloader:
            progressed = True; micro += 1
            loss = loss_fn(adapter_model, batch) / config.gradient_accumulation_steps
            loss.backward()
            if micro % config.gradient_accumulation_steps == 0:
                optimizer.step(); optimizer.zero_grad(set_to_none=True)
                if scheduler is not None: scheduler.step()
                step += 1; losses.append(float(loss.detach().item()) * config.gradient_accumulation_steps)
                if config.checkpoint_every and step % config.checkpoint_every == 0:
                    save_checkpoint(adapter_model, optimizer, step, config, config.output_dir,
                                    scheduler, sampler=sampler)
                if step >= config.max_steps: break
        if not progressed: raise RuntimeError("Dataloader is empty")
    path = save_checkpoint(adapter_model, optimizer, step, config, config.output_dir,
                           scheduler, sampler=sampler)
    return {"ok": True, "steps": step, "mean_recent_loss": sum(losses[-20:]) / max(1, len(losses[-20:])),
            "checkpoint": str(path), "training_executed": True}

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--check-gpu", action="store_true")
    ap.add_argument("--required-vram-gib", type=float, default=10.0)
    args = ap.parse_args()
    raw = json.loads(args.config.read_text())
    cfg = RuntimeConfig(**raw); cfg.validate()
    if args.check_gpu:
        print(json.dumps(preflight(args.required_vram_gib), indent=2)); return
    print(json.dumps({"config_valid": True, "training_started": False,
                      "reason": "Import the selected model backend and call train() with its architecture-specific loss_fn.",
                      "config": asdict(cfg)}, indent=2))

if __name__ == "__main__": main()

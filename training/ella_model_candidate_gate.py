#!/usr/bin/env python3
"""Offline hardware/model gate for candidate video LoRA training. Never downloads or trains."""
from __future__ import annotations
import argparse, json, math
from pathlib import Path
from typing import Any

CANDIDATES = {
 "ltx_video_2b_finetrainers": {
  "family":"LTX-Video legacy v0.9.x, 2B development checkpoint",
  "training_route":"Hugging Face finetrainers stable release (LTX-Video SFT LoRA)",
  "published_lora_vram_gib":5.0,
  "published_conditions":"training-only; no validation; 49x512x768; rank 128; precomputed conditions/latents; FP8 weights; gradient checkpointing",
  "extra_memory_note":"precomputation may require more memory, typically under 16 GiB; T4 has about 15 GiB and may be too tight",
  "hardware_caveat":"T4 compute capability 7.5 has no native FP8 tensor-core path; the published FP8 profile is not validated on T4. An explicitly tested emulation/FP16 path is required.",
  "status":"research_candidate_precision_blocked"
 },
 "ltx_video_trainer_official_low_vram": {
  "family":"LTX-Video legacy 2B",
  "training_route":"Lightricks/LTX-Video-Trainer low-VRAM config",
  "published_lora_vram_gib":24.0,
  "published_conditions":"official low-VRAM example is documented for 24GB GPUs; config uses BF16 and FP8-Quanto",
  "hardware_caveat":"T4 has less than 24GB and does not provide native BF16/FP8 tensor-core support",
  "status":"blocked_by_published_memory_and_precision"
 },
 "cogvideox_2b": {
  "family":"CogVideoX-2B",
  "training_route":"Diffusers LoRA",
  "published_lora_vram_gib":47.0,
  "published_conditions":"published training estimate, batch size 1",
  "hardware_caveat":"far beyond one T4",
  "status":"blocked_by_memory"
 },
 "wan22_ti2v_5b": {
  "family":"Wan 2.2 TI2V-5B",
  "training_route":"model-specific LoRA trainer not yet validated",
  "published_lora_vram_gib":None,
  "published_conditions":"no reliable supported T4 LoRA training figure",
  "hardware_caveat":"inference requirements do not prove training fit; no training recipe approved",
  "status":"not_approved"
 },
 "ltx25_22b": {
  "family":"LTX-2.5 22B",
  "training_route":"LTX-2 trainer",
  "published_lora_vram_gib":None,
  "published_conditions":"official model requirements exceed the T4 memory class",
  "hardware_caveat":"not a T4 training target",
  "status":"blocked_by_hardware"
 }
}

def evaluate(report: dict[str,Any], allow_tested_fp8_emulation: bool=False) -> dict[str,Any]:
    gpus=report.get("gpus") or []
    cards=[]
    for gpu in gpus:
        cc=str(gpu.get("cc","0.0"))
        try: major,minor=(int(x) for x in cc.split(".",1))
        except Exception: major,minor=0,0
        cards.append({"name":gpu.get("name"),"cc":cc,
                      "vram_total_gib":gpu.get("vram_total_gib"),
                      "native_fp8_tensor_cores":(major,minor)>=(8,9),
                      "native_bf16_tensor_cores":major>=8})
    candidates={k:dict(v) for k,v in CANDIDATES.items()}
    ltx=candidates["ltx_video_2b_finetrainers"]
    if not cards:
        ltx["decision"]="blocked_no_cuda_gpu"
    elif all(not x["native_fp8_tensor_cores"] for x in cards):
        ltx["decision"]="hold_no_native_fp8_on_detected_gpu"
        if allow_tested_fp8_emulation:
            ltx["decision"]="eligible_for_tiny_emulation_smoke_only"
            ltx["warning"]="This flag records an independently verified emulation path; it does not authorize full training."
    else:
        ltx["decision"]="eligible_for_precision_and_memory_smoke_only"
    official=candidates["ltx_video_trainer_official_low_vram"]
    if not cards or any((x.get("vram_total_gib") or 0)<24 for x in cards):
        official["decision"]="blocked_vram_below_24_gib"
    else:
        official["decision"]="precision_and_backend_validation_required"
    return {
      "tool":"ella-model-candidate-gate","version":"1.0.0",
      "hardware":cards,
      "candidate_order":["ltx_video_2b_finetrainers","ltx_video_trainer_official_low_vram","cogvideox_2b","wan22_ti2v_5b","ltx25_22b"],
      "candidates":candidates,
      "selected_for_next_research_step":"ltx_video_2b_finetrainers",
      "overall_decision":"NO_MODEL_DOWNLOAD_OR_TRAINING_AUTHORIZED",
      "reason":"The only low-memory published LTX-Video LoRA figure is conditional on FP8, precomputation and no validation; it is not proven on T4 CC 7.5. Verify the exact emulation/FP16 path and memory before downloading any weights.",
      "weights_downloaded":False,"training_started":False
    }

def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hardware-report",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("ella_model_candidate_gate.json"))
    ap.add_argument("--tested-fp8-emulation",action="store_true",help="Only after a separate technical test proves the exact emulation path works.")
    args=ap.parse_args()
    report=json.loads(args.hardware_report.read_text(encoding="utf-8"))
    result=evaluate(report,args.tested_fp8_emulation)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__": main()

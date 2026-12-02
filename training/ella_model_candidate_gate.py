#!/usr/bin/env python3
"""Offline hardware/model gate for candidate video LoRA training. Never downloads or trains."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

CANDIDATES = {
 "ltx_video_2b_finetrainers": {
  "family":"LTX-Video legacy 2B",
  "training_route":"Pinned Hugging Face finetrainers SFT LoRA with Diffusers layerwise casting",
  "published_lora_vram_gib":5.0,
  "published_conditions":"training-only; no validation; 49x512x768; rank 128; precomputed conditions/latents; FP8 weight storage; gradient checkpointing",
  "precision_path":"Pinned finetrainers v0.2.0 layerwise casting stores transformer weights in FP8 and upcasts for compute. LTX defaults text_encoder_dtype, transformer_dtype and vae_dtype to BF16; T4 must explicitly use FP16 for all three and layerwise_upcasting_modules=transformer. No native FP8 tensor-core compute is implied.",
  "extra_memory_note":"precomputation may require more memory, typically under 16 GiB; T4 has about 15 GiB and may be too tight",
  "hardware_caveat":"The upstream documented test environment is A100, not T4. A tiny Diffusers hook smoke test is necessary but does not certify the full LTX transformer, optimizer, dataloader, or end-to-end trainer on T4.",
  "status":"research_candidate_t4_smoke_required"
 },
 "ltx_video_trainer_official_low_vram": {
  "family":"LTX-Video legacy 2B",
  "training_route":"Lightricks/LTX-Video-Trainer low-VRAM config",
  "published_lora_vram_gib":24.0,
  "published_conditions":"official low-VRAM example is documented for 24GB GPUs; config uses BF16 and FP8-Quanto",
  "hardware_caveat":"T4 has less than 24GB; this published configuration is not a T4 fit",
  "status":"blocked_by_published_memory"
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


def merge_precision_report(report: dict[str,Any], precision: dict[str,Any]) -> dict[str,Any]:
    expected=report.get("gpus") or []
    actual=precision.get("gpu") or {}
    matches=any(g.get("name")==actual.get("name") and str(g.get("cc"))==str(actual.get("compute_capability"))
                for g in expected)
    safe=(precision.get("cuda_available") is True and precision.get("weights_downloaded") is False
          and precision.get("training_started") is False and matches)
    report["precision_probe"]={"gpu_matches_hardware":matches,"safe_probe":safe,
                               "decision":precision.get("decision")}
    report["tests"]=precision.get("tests",{}) if safe else {}
    return report


def evaluate(report: dict[str,Any]) -> dict[str,Any]:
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
    else:
        hook_test=report.get("tests",{}).get(
            "diffusers_layerwise_cast_fp8_storage_fp16_compute_backward",{})
        if report.get("precision_probe",{}).get("safe_probe") is True and hook_test.get("ok") is True:
            ltx["decision"]="tiny_diffusers_layerwise_cast_smoke_pass__full_ltx_trainer_uncertified"
        else:
            ltx["decision"]="t4_layerwise_cast_smoke_required"
    official=candidates["ltx_video_trainer_official_low_vram"]
    if not cards or any((x.get("vram_total_gib") or 0)<24 for x in cards):
        official["decision"]="blocked_vram_below_24_gib"
    else:
        official["decision"]="precision_and_backend_validation_required"
    return {
      "tool":"ella-model-candidate-gate","version":"1.1.0",
      "hardware":cards,
      "precision_probe":report.get("precision_probe",{}),
      "candidate_order":["ltx_video_2b_finetrainers","ltx_video_trainer_official_low_vram","cogvideox_2b","wan22_ti2v_5b","ltx25_22b"],
      "candidates":candidates,
      "selected_for_next_research_step":"ltx_video_2b_finetrainers",
      "overall_decision":"NO_MODEL_DOWNLOAD_OR_TRAINING_AUTHORIZED",
      "reason":"The 5GB figure is conditional and upstream hardware evidence is A100-based. T4 may store weights in FP8 and compute in FP16 through Diffusers layerwise casting, but the exact hook and then the full LTX trainer must be tested before any weights or training.",
      "weights_downloaded":False,"training_started":False
    }


def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hardware-report",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("ella_model_candidate_gate.json"))
    ap.add_argument("--precision-report",type=Path,help="Optional output from ella_t4_precision_probe.py")
    args=ap.parse_args()
    report=json.loads(args.hardware_report.read_text(encoding="utf-8"))
    if args.precision_report and args.precision_report.is_file():
        precision=json.loads(args.precision_report.read_text(encoding="utf-8"))
        report=merge_precision_report(report,precision)
    result=evaluate(report)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__": main()

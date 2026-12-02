import json
import tempfile
import unittest
from pathlib import Path
from ella_model_candidate_gate import evaluate, merge_precision_report

class ModelCandidateGateTests(unittest.TestCase):
    def t4_report(self):
        return {"gpus":[{"name":"Tesla T4","cc":"7.5","vram_total_gib":14.6}]}

    def test_t4_requires_layerwise_cast_smoke_and_blocks_official_low_vram(self):
        result=evaluate(self.t4_report())
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"t4_layerwise_cast_smoke_required")
        self.assertEqual(result["candidates"]["ltx_video_trainer_official_low_vram"]["decision"],"blocked_vram_below_24_gib")
        self.assertFalse(result["weights_downloaded"])
        self.assertFalse(result["training_started"])

    def test_no_gpu_blocks(self):
        result=evaluate({"gpus":[]})
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"blocked_no_cuda_gpu")

    def test_matching_layerwise_hook_smoke_only_advances_to_full_trainer_gate(self):
        report=self.t4_report()
        precision={"cuda_available":True,"weights_downloaded":False,"training_started":False,
          "gpu":{"name":"Tesla T4","compute_capability":"7.5"},"decision":"FP16_AND_DIFFUSERS_LAYERWISE_CAST_SMOKE_PASS__FULL_LTX_TRAINER_UNCERTIFIED",
          "tests":{"diffusers_layerwise_cast_fp8_storage_fp16_compute_backward":{"ok":True}}}
        merged=merge_precision_report(report,precision)
        result=evaluate(merged)
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],
          "tiny_diffusers_layerwise_cast_smoke_pass__full_ltx_trainer_uncertified")
        self.assertEqual(result["overall_decision"],"NO_MODEL_DOWNLOAD_OR_TRAINING_AUTHORIZED")
        self.assertFalse(result["training_started"])

    def test_precision_report_from_different_gpu_is_rejected(self):
        report=self.t4_report()
        precision={"cuda_available":True,"weights_downloaded":False,"training_started":False,
          "gpu":{"name":"A100","compute_capability":"8.0"},
          "tests":{"diffusers_layerwise_cast_fp8_storage_fp16_compute_backward":{"ok":True}}}
        result=evaluate(merge_precision_report(report,precision))
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"t4_layerwise_cast_smoke_required")
        self.assertFalse(result["precision_probe"]["gpu_matches_hardware"])

    def test_precision_report_with_unsafe_state_is_rejected(self):
        report=self.t4_report()
        precision={"cuda_available":True,"weights_downloaded":True,"training_started":False,
          "gpu":{"name":"Tesla T4","compute_capability":"7.5"},
          "tests":{"diffusers_layerwise_cast_fp8_storage_fp16_compute_backward":{"ok":True}}}
        result=evaluate(merge_precision_report(report,precision))
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"t4_layerwise_cast_smoke_required")

if __name__=="__main__": unittest.main()

import unittest
from ella_model_candidate_gate import evaluate

class ModelCandidateGateTests(unittest.TestCase):
    def test_t4_requires_layerwise_cast_smoke_and_blocks_official_low_vram(self):
        report={"gpus":[{"name":"Tesla T4","cc":"7.5","vram_total_gib":14.6}]}
        result=evaluate(report)
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"t4_layerwise_cast_smoke_required")
        self.assertEqual(result["candidates"]["ltx_video_trainer_official_low_vram"]["decision"],"blocked_vram_below_24_gib")
        self.assertFalse(result["weights_downloaded"])
        self.assertFalse(result["training_started"])

    def test_no_gpu_blocks(self):
        result=evaluate({"gpus":[]})
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"blocked_no_cuda_gpu")

    def test_layerwise_hook_smoke_only_advances_to_full_trainer_gate(self):
        report={"gpus":[{"name":"Tesla T4","cc":"7.5","vram_total_gib":14.6}],
                "tests":{"diffusers_layerwise_cast_fp8_storage_fp16_compute_backward":{"ok":True}}}
        result=evaluate(report)
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],
                         "tiny_diffusers_layerwise_cast_smoke_pass__full_ltx_trainer_uncertified")
        self.assertEqual(result["overall_decision"],"NO_MODEL_DOWNLOAD_OR_TRAINING_AUTHORIZED")
        self.assertFalse(result["training_started"])

    def test_native_fp8_gpu_still_needs_layerwise_hook_smoke(self):
        result=evaluate({"gpus":[{"name":"RTX 4090","cc":"8.9","vram_total_gib":24}]})
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"t4_layerwise_cast_smoke_required")

if __name__=="__main__": unittest.main()

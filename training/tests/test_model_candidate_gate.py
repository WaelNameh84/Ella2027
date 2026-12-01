import unittest
from ella_model_candidate_gate import evaluate

class ModelCandidateGateTests(unittest.TestCase):
    def test_t4_holds_fp8_candidate_and_blocks_official_low_vram(self):
        report={"gpus":[{"name":"Tesla T4","cc":"7.5","vram_total_gib":14.6}]}
        result=evaluate(report)
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"hold_no_native_fp8_on_detected_gpu")
        self.assertEqual(result["candidates"]["ltx_video_trainer_official_low_vram"]["decision"],"blocked_vram_below_24_gib")
        self.assertFalse(result["weights_downloaded"])
        self.assertFalse(result["training_started"])

    def test_no_gpu_blocks(self):
        result=evaluate({"gpus":[]})
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"blocked_no_cuda_gpu")

    def test_ampere_gpu_is_only_eligible_for_precision_smoke(self):
        result=evaluate({"gpus":[{"name":"A10","cc":"8.6","vram_total_gib":24}]})
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"hold_no_native_fp8_on_detected_gpu")

    def test_native_fp8_card_only_advances_to_smoke(self):
        result=evaluate({"gpus":[{"name":"RTX 4090","cc":"8.9","vram_total_gib":24}]})
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"eligible_for_precision_and_memory_smoke_only")
        self.assertFalse(result["training_started"])

    def test_emulation_flag_does_not_authorize_training(self):
        result=evaluate({"gpus":[{"name":"Tesla T4","cc":"7.5","vram_total_gib":14.6}]},True)
        self.assertEqual(result["candidates"]["ltx_video_2b_finetrainers"]["decision"],"eligible_for_tiny_emulation_smoke_only")
        self.assertEqual(result["overall_decision"],"NO_MODEL_DOWNLOAD_OR_TRAINING_AUTHORIZED")

if __name__=="__main__": unittest.main()

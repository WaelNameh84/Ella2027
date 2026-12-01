import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ella_model_gate import evaluate

class ModelGateTests(unittest.TestCase):
    def test_cogvideox_blocked_on_t4(self):
        evidence={k: True for k in (
            "license_verified","weights_provenance_verified","trainer_backend_verified",
            "hardware_fit_verified","data_rights_verified","validation_plan_verified")}
        result=evaluate("cogvideox-2b",evidence,15.0)
        self.assertFalse(result["approved"])
        self.assertIn("insufficient_vram",result["blocking_gates"])

    def test_unknown_candidate_never_auto_approved(self):
        evidence={k: True for k in (
            "license_verified","weights_provenance_verified","trainer_backend_verified",
            "hardware_fit_verified","data_rights_verified","validation_plan_verified")}
        result=evaluate("unverified-model",evidence,80.0)
        self.assertFalse(result["approved"])
        self.assertIn("training_vram_requirement_unknown",result["blocking_gates"])

    def test_missing_evidence_blocks(self):
        result=evaluate("cogvideox-2b",{},64.0)
        self.assertFalse(result["approved"])
        self.assertIn("license_verified",result["blocking_gates"])

if __name__=="__main__": unittest.main()

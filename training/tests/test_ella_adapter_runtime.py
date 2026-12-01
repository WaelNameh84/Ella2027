import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ella_adapter_runtime as rt

class RuntimeTests(unittest.TestCase):
    def test_config_validation(self):
        c = rt.RuntimeConfig(base_model_id="model")
        c.validate()
        with self.assertRaises(ValueError):
            rt.RuntimeConfig(base_model_id="", rank=0).validate()

    def test_training_is_locked_by_default(self):
        c = rt.RuntimeConfig(base_model_id="model")
        with self.assertRaisesRegex(RuntimeError, "locked"):
            rt.train(None, [], None, None, c)

    def test_preflight_cpu_safe(self):
        class FakeTorch:
            @staticmethod
            def cuda_available(): return False
        with patch.dict("sys.modules", {"torch": None}):
            result = rt.preflight(4)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "pytorch_not_installed")

    def test_checkpoint_roundtrip_with_mocks(self):
        import torch
        class Adapter:
            def save_pretrained(self, path):
                Path(path).mkdir(parents=True)
                (Path(path) / "adapter.json").write_text("{}")
            def load_adapter(self, path, adapter_name):
                self.loaded = (path, adapter_name)
        model = Adapter()
        optimizer = torch.optim.SGD([torch.nn.Parameter(torch.tensor(1.0))], lr=0.1)
        cfg = rt.RuntimeConfig(base_model_id="test", output_dir=tempfile.mkdtemp())
        saved = rt.save_checkpoint(model, optimizer, 7, cfg, cfg.output_dir)
        self.assertTrue((saved / "trainer_state.pt").is_file())
        step = rt.load_checkpoint(model, optimizer, cfg.output_dir)
        self.assertEqual(step, 7)
        self.assertEqual(model.loaded[1], "default")

if __name__ == "__main__": unittest.main()

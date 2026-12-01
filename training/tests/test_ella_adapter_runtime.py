import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ella_adapter_runtime as rt

class RuntimeTests(unittest.TestCase):
    def test_config_validation(self):
        rt.RuntimeConfig(base_model_id="model").validate()
        with self.assertRaises(ValueError): rt.RuntimeConfig(base_model_id="", rank=0).validate()

    def test_training_is_locked_by_default(self):
        with self.assertRaisesRegex(RuntimeError, "locked"):
            rt.train(None, [], None, None, rt.RuntimeConfig(base_model_id="model"))

    def test_preflight_safe_without_torch(self):
        with patch.dict("sys.modules", {"torch": None}):
            result=rt.preflight(4)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"],"pytorch_not_installed")

    def test_checkpoint_roundtrip(self):
        try: import torch
        except ImportError: self.skipTest("PyTorch unavailable")
        class Adapter:
            active_adapter="default"
            def save_pretrained(self,path):
                Path(path).mkdir(parents=True)
                (Path(path)/"adapter.json").write_text("{}")
            def load_adapter(self,path,adapter_name): self.loaded=(path,adapter_name)
        model=Adapter()
        param=torch.nn.Parameter(torch.tensor(1.0))
        optimizer=torch.optim.SGD([param],lr=0.1)
        cfg=rt.RuntimeConfig(base_model_id="test",output_dir=tempfile.mkdtemp(),adapter_name="ella_test")
        saved=rt.save_checkpoint(model,optimizer,7,cfg,cfg.output_dir)
        self.assertTrue((saved/"trainer_state.pt").is_file())
        self.assertEqual(rt.load_checkpoint(model,optimizer,cfg.output_dir),7)
        self.assertEqual(model.loaded[1],"ella_test")

if __name__=="__main__": unittest.main()

import sys, tempfile, unittest, pickle, types
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ella_adapter_runtime as rt

class RuntimeTests(unittest.TestCase):
    def test_config_validation(self):
        rt.RuntimeConfig(base_model_id="model").validate()
        with self.assertRaises(ValueError): rt.RuntimeConfig(base_model_id="", rank=0).validate()
        with self.assertRaises(ValueError): rt.RuntimeConfig(base_model_id="m", learning_rate=float("nan")).validate()
        with self.assertRaises(ValueError): rt.RuntimeConfig(base_model_id="m", checkpoint_every=-1).validate()

    def test_training_is_locked_by_default(self):
        with self.assertRaisesRegex(RuntimeError, "locked"):
            rt.train(None, [], None, None, rt.RuntimeConfig(base_model_id="model"))

    def test_preflight_safe_without_torch(self):
        with patch.dict("sys.modules", {"torch": None}):
            result=rt.preflight(4)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"],"pytorch_not_installed")

    def test_checkpoint_roundtrip(self):
        fake_torch = types.SimpleNamespace(
            get_rng_state=lambda: b"cpu-rng",
            set_rng_state=lambda state: None,
            save=lambda value, path: open(path, "wb").write(pickle.dumps(value)),
            load=lambda path, map_location=None, weights_only=False: pickle.loads(Path(path).read_bytes()),
            cuda=types.SimpleNamespace(is_available=lambda: False),
        )
        class Adapter:
            active_adapter="default"
            def save_pretrained(self,path):
                Path(path).mkdir(parents=True)
                (Path(path)/"adapter.json").write_text("{}")
            def load_adapter(self,path,adapter_name): self.loaded=(path,adapter_name)
        model=Adapter()
        class Optimizer:
            def __init__(self): self.state = {"momentum": 0.25}
            def state_dict(self): return dict(self.state)
            def load_state_dict(self, state): self.state = dict(state)
        optimizer=Optimizer()
        cfg=rt.RuntimeConfig(base_model_id="test",output_dir=tempfile.mkdtemp(),adapter_name="ella_test")
        class Sampler:
            def __init__(self): self.position = 13
            def state_dict(self): return {"position": self.position}
            def load_state_dict(self, state): self.position = state["position"]
        sampler=Sampler()
        with patch.dict("sys.modules", {"torch": fake_torch}):
            saved=rt.save_checkpoint(model,optimizer,7,cfg,cfg.output_dir,sampler=sampler)
            self.assertTrue((saved/"trainer_state.pt").is_file())
            optimizer.state = {}
            restored=Sampler(); restored.position=0
            self.assertEqual(rt.load_checkpoint(model,optimizer,cfg.output_dir,sampler=restored,config=cfg),7)
            self.assertEqual(optimizer.state,{"momentum":0.25})
            self.assertEqual(restored.position,13)
            self.assertEqual(model.loaded[1],"ella_test")
            wrong=rt.RuntimeConfig(base_model_id="different",output_dir=cfg.output_dir,adapter_name="ella_test")
            with self.assertRaisesRegex(ValueError,"configuration mismatch"):
                rt.load_checkpoint(model,optimizer,cfg.output_dir,config=wrong)
            with self.assertRaisesRegex(ValueError,"inside output_dir"):
                rt.load_checkpoint(model,optimizer,cfg.output_dir,checkpoint=Path(cfg.output_dir).parent / "escape")

if __name__=="__main__": unittest.main()

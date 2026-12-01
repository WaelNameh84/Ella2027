import unittest
from unittest.mock import patch
from ella_t4_precision_probe import run_probe

class PrecisionProbeTests(unittest.TestCase):
    def test_missing_torch_is_safe(self):
        with patch.dict("sys.modules", {"torch": None}):
            result = run_probe()
        self.assertEqual(result["decision"], "BLOCKED")
        self.assertFalse(result["weights_downloaded"])
        self.assertFalse(result["training_started"])

    def test_no_cuda_is_safe(self):
        class FakeCuda:
            @staticmethod
            def is_available():
                return False
        class FakeTorch:
            __version__ = "test"
            cuda = FakeCuda()
        with patch("builtins.__import__", side_effect=lambda name, *a, **k: FakeTorch() if name == "torch" else __import__(name, *a, **k)):
            result = run_probe()
        self.assertFalse(result["cuda_available"])
        self.assertEqual(result["decision"], "BLOCKED")
        self.assertFalse(result["trainer_backend_certified"])

if __name__ == "__main__":
    unittest.main()

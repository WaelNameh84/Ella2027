import sys
import types
import unittest
from unittest.mock import patch
from ella_t4_precision_probe import run_probe

class PrecisionProbeTests(unittest.TestCase):
    def test_missing_torch_is_safe(self):
        with patch.dict(sys.modules, {"torch": None}):
            result = run_probe()
        self.assertEqual(result["decision"], "BLOCKED")
        self.assertFalse(result["weights_downloaded"])
        self.assertFalse(result["training_started"])

    def test_no_cuda_is_safe(self):
        fake_torch = types.SimpleNamespace(
            __version__="test",
            cuda=types.SimpleNamespace(is_available=lambda: False),
        )
        with patch.dict(sys.modules, {"torch": fake_torch}):
            result = run_probe()
        self.assertFalse(result["cuda_available"])
        self.assertEqual(result["decision"], "BLOCKED")
        self.assertFalse(result["trainer_backend_certified"])

if __name__ == "__main__":
    unittest.main()

import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backends.cogvideox2b_local import CogVideoX2BLocalBackend

class CogVideoXBackendTests(unittest.TestCase):
 def test_capabilities_explicitly_exclude_audio_and_character_references(self):
  cap=CogVideoX2BLocalBackend.capabilities
  self.assertFalse(cap.supports_native_audio)
  self.assertFalse(cap.supports_lip_sync)
  self.assertFalse(cap.supports_character_reference)
  self.assertEqual(cap.supported_fps,(8,))
  self.assertEqual(cap.max_duration_seconds,6.0)
 def test_missing_local_checkpoint_fails_before_model_import_or_download(self):
  with tempfile.TemporaryDirectory() as d:
   backend=CogVideoX2BLocalBackend(Path(d)/"missing")
   with self.assertRaisesRegex(FileNotFoundError,"downloads are disabled"):
    backend.load()
   self.assertIsNone(backend.pipe)
 def test_invalid_steps_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError): CogVideoX2BLocalBackend(d,steps=0)
 def test_unsupported_long_duration_rejected_before_inference(self):
  with tempfile.TemporaryDirectory() as d:
   backend=CogVideoX2BLocalBackend(d)
   backend.pipe=object()
   with self.assertRaisesRegex(ValueError,"from 1 to 6 seconds"):
    backend.generate_shot({"english_prompt":"A cinematic shot","duration_seconds":7},Path(d)/"out.mp4")

 def test_subsecond_duration_rejected_before_inference(self):
  with tempfile.TemporaryDirectory() as d:
   backend=CogVideoX2BLocalBackend(d); backend.pipe=object()
   with self.assertRaisesRegex(ValueError,"from 1 to 6 seconds"):
    backend.generate_shot({"english_prompt":"A cinematic shot","duration_seconds":0.5},Path(d)/"out.mp4")

if __name__=="__main__": unittest.main()

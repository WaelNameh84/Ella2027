import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_backend_contract import BackendCapabilities, RenderRequirements, check_compatibility, require_compatible_backend

class BackendContractTests(unittest.TestCase):
 def setUp(self):
  self.cap=BackendCapabilities(backend_id="test",supports_text_to_video=True,
    supports_image_to_video=True,supports_character_reference=True,
    supports_negative_prompt=True,supports_native_audio=False,supports_lip_sync=False,
    max_width=1280,max_height=720,max_duration_seconds=10,supported_fps=(24,30))
 def test_supported_requirements_pass(self):
  req=RenderRequirements(needs_character_reference=True,width=832,height=480,duration_seconds=5)
  self.assertEqual(check_compatibility(self.cap,req),[])
  require_compatible_backend(self.cap,req)
 def test_unsupported_audio_and_lip_sync_are_explicit(self):
  req=RenderRequirements(needs_native_audio=True,needs_lip_sync=True)
  errors=check_compatibility(self.cap,req)
  self.assertIn("native_audio_not_supported",errors)
  self.assertIn("lip_sync_not_supported",errors)
  with self.assertRaises(ValueError): require_compatible_backend(self.cap,req)
 def test_size_duration_and_fps_limits(self):
  req=RenderRequirements(width=1920,height=1080,duration_seconds=12,fps=60)
  errors=check_compatibility(self.cap,req)
  self.assertIn("requested_width_exceeds_backend_limit",errors)
  self.assertIn("requested_height_exceeds_backend_limit",errors)
  self.assertIn("requested_duration_exceeds_backend_limit",errors)
  self.assertIn("requested_fps_not_supported",errors)
 def test_zero_dimensions_rejected(self):
  self.assertIn("invalid_render_dimensions_or_duration",
    check_compatibility(self.cap,RenderRequirements(width=0)))

if __name__=="__main__": unittest.main()

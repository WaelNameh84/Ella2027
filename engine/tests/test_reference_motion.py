import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_reference_registry import ReferenceRegistry
from ella_motion_plan import MotionPlan, build_motion_spec, motion_prompt

class ReferenceMotionTests(unittest.TestCase):
 def test_register_and_validate_reference(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); source=root/"portrait.png"; source.write_bytes(bytes.fromhex("89504e470d0a1a0a")+b"0"*32)
   reg=ReferenceRegistry(root/"project")
   entry=reg.register("hero",source,role="front",approved=True,reviewer="human")
   self.assertTrue(entry["approved"])
   self.assertEqual(reg.validate(),[])
   self.assertEqual(len(reg.approved_manifest(["hero"])["hero"]),1)
 def test_tampered_reference_is_detected(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); source=root/"portrait.jpg"; source.write_bytes(bytes.fromhex("ffd8ff")+b"0"*32)
   reg=ReferenceRegistry(root/"project"); entry=reg.register("hero",source)
   stored=root/"project"/entry["path"]; stored.write_bytes(b"tampered")
   self.assertTrue(any("hash_mismatch" in e for e in reg.validate()))
 def test_unapproved_reference_not_in_manifest(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); source=root/"portrait.webp"; source.write_bytes(b"RIFF"+b"0000"+b"WEBP"+b"0"*32)
   reg=ReferenceRegistry(root/"project"); reg.register("hero",source,approved=False)
   self.assertEqual(reg.approved_manifest(["hero"])["hero"],[])
 def test_motion_plan_creates_structured_constraints(self):
  plan=MotionPlan(action="walks toward the window",camera_motion="slow dolly in",start_pose="standing",end_pose="stops")
  spec=build_motion_spec(plan)
  self.assertIn("no face morphing",spec["negative_constraints"])
  self.assertIn("slow dolly in",motion_prompt(spec))
 def test_wrong_extension_or_non_image_bytes_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); fake=root/"fake.png"; fake.write_bytes(b"not-an-image-content")
   reg=ReferenceRegistry(root/"project")
   with self.assertRaisesRegex(ValueError,"signature"): reg.register("hero",fake)
 def test_invalid_motion_speed_rejected(self):
  with self.assertRaises(ValueError): build_motion_spec(MotionPlan(action="runs",movement_speed="impossible"))

if __name__=="__main__": unittest.main()

from ella_story_schema import story_from_dict
from ella_pipeline import prepare_project, render_project
from ella_backend_contract import BackendCapabilities
from test_offline_pipeline import SAMPLE

class ReferencePipelineIntegrationTests(unittest.TestCase):
 def test_prepare_project_exports_approved_references(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); image=root/"hero.png"; image.write_bytes(bytes.fromhex("89504e470d0a1a0a")+b"0"*32)
   registry=ReferenceRegistry(root/"project")
   registry.register("hero",image,role="front",approved=True,reviewer="reviewer")
   manifest=prepare_project(story_from_dict(SAMPLE),root/"output",registry)
   import json
   specs=json.loads((root/"output"/"shot_specs.json").read_text())
   self.assertEqual(manifest["reference_count"],1)
   self.assertTrue(specs[0]["reference_conditioning_required"])
 def test_render_refuses_backend_without_reference_support(self):
  class Backend:
   capabilities=BackendCapabilities("mock",True,supports_character_reference=False)
   def generate_shot(self,spec,path): raise AssertionError("must fail before backend call")
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); image=root/"hero.jpg"; image.write_bytes(bytes.fromhex("ffd8ff")+b"0"*32)
   registry=ReferenceRegistry(root/"project")
   registry.register("hero",image,approved=True,reviewer="reviewer")
   with self.assertRaisesRegex(ValueError,"does not declare reference-conditioning"):
    render_project(story_from_dict(SAMPLE),Backend(),root/"out",registry)

class MotionStorySchemaTests(unittest.TestCase):
 def test_optional_motion_plan_is_exported_in_shot_spec(self):
  from ella_story_schema import story_from_dict
  from ella_continuity import apply_continuity
  from test_offline_pipeline import SAMPLE
  data={**SAMPLE,"shots":[{**SAMPLE["shots"][0],"motion_plan":{"action":"walks forward","camera_motion":"slow dolly in","movement_speed":"slow"}}]}
  spec=apply_continuity(story_from_dict(data))[0]
  self.assertEqual(spec["motion_spec"]["subject_action"],"walks forward")
  self.assertIn("slow dolly in",spec["motion_prompt"])

import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_story_schema import story_from_dict
from ella_pipeline import render_project
from ella_backend_contract import BackendCapabilities, RenderRequirements
from test_offline_pipeline import SAMPLE

class FakeBackend:
    def __init__(self): self.calls=[]
    def generate_shot(self,spec,output_path):
        self.calls.append(spec["shot_id"])
        output_path.parent.mkdir(parents=True,exist_ok=True)
        output_path.write_bytes(b"fake-video-artifact-for-orchestration-test")
        return output_path

class RenderContractTests(unittest.TestCase):
    def test_backend_called_once_per_shot_in_order(self):
        story=story_from_dict(SAMPLE); backend=FakeBackend()
        with tempfile.TemporaryDirectory() as d:
            outputs=render_project(story,backend,d)
            self.assertEqual(backend.calls,["shot_001","shot_002"])
            self.assertEqual(len(outputs),2)
            self.assertTrue(all(Path(p).stat().st_size>0 for p in outputs))

    def test_backend_empty_artifact_is_rejected(self):
        class Broken:
            def generate_shot(self,spec,path):
                path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(b""); return path
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError): render_project(story_from_dict(SAMPLE),Broken(),d)

    def test_path_traversal_shot_id_rejected(self):
        bad={**SAMPLE,"shots":[{**SAMPLE["shots"][0],"shot_id":"../escape"}]}
        with self.assertRaises(ValueError): story_from_dict(bad)

    def test_non_finite_duration_rejected(self):
        bad={**SAMPLE,"shots":[{**SAMPLE["shots"][0],"duration_seconds":float("nan")}]}
        with self.assertRaises(ValueError): story_from_dict(bad)

    def test_render_project_resumes_without_regenerating_completed_shots(self):
        story=story_from_dict(SAMPLE); backend=FakeBackend()
        with tempfile.TemporaryDirectory() as d:
            first=render_project(story,backend,d)
            second=render_project(story,backend,d)
            self.assertEqual(first,second)
            self.assertEqual(backend.calls,["shot_001","shot_002"])

    def test_render_project_resumes_after_partial_failure(self):
        story=story_from_dict(SAMPLE)
        class FailsOnce(FakeBackend):
            def __init__(self): super().__init__(); self.failed=False
            def generate_shot(self,spec,output_path):
                self.calls.append(spec["shot_id"])
                if spec["shot_id"]=="shot_002" and not self.failed:
                    self.failed=True
                    raise RuntimeError("temporary")
                output_path.parent.mkdir(parents=True,exist_ok=True)
                output_path.write_bytes(b"fake-video-artifact")
                return output_path
        with tempfile.TemporaryDirectory() as d:
            backend=FailsOnce()
            with self.assertRaises(RuntimeError): render_project(story,backend,d,max_attempts=1)
            render_project(story,backend,d,max_attempts=1)
            self.assertEqual(backend.calls,["shot_001","shot_002","shot_002"])

    def test_capability_backend_requires_explicit_render_requirements(self):
        class Capable(FakeBackend):
            capabilities=BackendCapabilities(backend_id="test",supports_text_to_video=True)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"render_requirements_required"):
                render_project(story_from_dict(SAMPLE),Capable(),d)

    def test_capability_backend_checks_requested_fps_and_audio(self):
        class Capable(FakeBackend):
            capabilities=BackendCapabilities(backend_id="test",supports_text_to_video=True,
                supports_native_audio=False,supported_fps=(8,),max_width=720,max_height=480,max_duration_seconds=6)
        requirements=RenderRequirements(needs_native_audio=True,width=640,height=480,
            duration_seconds=5,fps=24)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"native_audio_not_supported"):
                render_project(story_from_dict(SAMPLE),Capable(),d,render_requirements=requirements)

    def test_capability_backend_rejects_story_fps_mismatch(self):
        class Capable(FakeBackend):
            capabilities=BackendCapabilities(backend_id="test",supports_text_to_video=True,supported_fps=(8,24))
        requirements=RenderRequirements(width=832,height=480,duration_seconds=5,fps=8)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"fps_must_match_story_fps"):
                render_project(story_from_dict(SAMPLE),Capable(),d,render_requirements=requirements)

    def test_capability_backend_rejects_duration_shorter_than_story_shot(self):
        class Capable(FakeBackend):
            capabilities=BackendCapabilities(backend_id="test",supports_text_to_video=True,supported_fps=(24,))
        requirements=RenderRequirements(width=832,height=480,duration_seconds=4,fps=24)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"duration_below_story_shot"):
                render_project(story_from_dict(SAMPLE),Capable(),d,render_requirements=requirements)

    def test_capability_backend_accepts_matching_requirements(self):
        class Capable(FakeBackend):
            capabilities=BackendCapabilities(backend_id="test",supports_text_to_video=True,
                max_width=1280,max_height=720,max_duration_seconds=10,supported_fps=(24,))
        requirements=RenderRequirements(width=832,height=480,duration_seconds=5,fps=24)
        with tempfile.TemporaryDirectory() as d:
            outputs=render_project(story_from_dict(SAMPLE),Capable(),d,render_requirements=requirements)
            self.assertEqual(len(outputs),2)

if __name__=="__main__": unittest.main()

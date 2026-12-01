import sys, tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_benchmark_runner import probe_video, run_cases

class FakeBackend:
 def generate_shot(self,spec,path):
  Path(path).write_bytes(b"fake-video-content")

class BenchmarkRunnerTests(unittest.TestCase):
 def test_probe_rejects_missing_artifact(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError): probe_video(Path(d)/"missing.mp4")
 def test_probe_parses_video_stream(self):
  payload={"streams":[{"codec_type":"video","codec_name":"h264","width":640,"height":360,
                       "avg_frame_rate":"24/1","duration":"2.5"}],"format":{"duration":"2.5"}}
  class Proc: returncode=0; stdout=json.dumps(payload); stderr=""
  with patch("ella_benchmark_runner.subprocess.run",return_value=Proc()):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"v.mp4"; p.write_bytes(b"v")
    info=probe_video(p)
    self.assertEqual(info["width"],640); self.assertEqual(info["fps"],24)
 def test_invalid_ffprobe_output_rejected(self):
  class Proc: returncode=0; stdout="{}"; stderr=""
  with patch("ella_benchmark_runner.subprocess.run",return_value=Proc()):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"v.mp4"; p.write_bytes(b"v")
    with self.assertRaises(ValueError): probe_video(p)
 def test_runner_requires_prompt_before_backend_call(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,"english_prompt"):
    run_cases(FakeBackend(),[{"case_id":"x"}],Path(d),"fake","rev",Path(d)/"b.jsonl")
 def test_runner_refuses_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d); (out/"x.mp4").write_bytes(b"old")
   with self.assertRaises(FileExistsError):
    run_cases(FakeBackend(),[{"case_id":"x","english_prompt":"A test","duration_seconds":1}],
              out,"fake","rev",out/"b.jsonl")
 def test_runner_records_verified_successful_case(self):
  with tempfile.TemporaryDirectory() as d:
   out=Path(d); ledger=out/"bench.jsonl"
   media={"duration_seconds":1.0,"width":640,"height":360,"fps":24.0,"codec":"h264","size_bytes":18}
   with patch("ella_benchmark_runner.probe_video",return_value=media), patch("ella_benchmark_runner.gpu_snapshot",return_value={"cuda_available":False,"gpu_name":None,"peak_vram_mb":None}):
    result=run_cases(FakeBackend(),[{"case_id":"x","english_prompt":"A test","duration_seconds":1}],
                     out/"videos","fake","revision-123",ledger)
   self.assertEqual(result[0]["status"],"recorded")
   record=json.loads(ledger.read_text())
   self.assertEqual(record["backend_id"],"fake")
   self.assertTrue(record["valid_video"])

if __name__=="__main__": unittest.main()

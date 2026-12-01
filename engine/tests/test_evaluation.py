import sys, tempfile, unittest, json, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_quality_eval import QUALITY_DIMENSIONS, QualityReview, validate_review, acceptance_summary
from ella_benchmark import BenchmarkRecord, record_benchmark

class EvaluationTests(unittest.TestCase):
 def make_review(self,approved=True):
  return QualityReview("sample-1","reviewer",{k:4 for k in QUALITY_DIMENSIONS},[],approved)
 def test_approved_review_valid(self): validate_review(self.make_review())
 def test_approval_with_defect_rejected(self):
  r=self.make_review(); r.defects=["face drift"]
  with self.assertRaises(ValueError): validate_review(r)
 def test_approval_below_threshold_rejected(self):
  r=self.make_review(); r.scores["motion_naturalness"]=2
  with self.assertRaises(ValueError): validate_review(r)
 def test_acceptance_requires_minimum_samples(self):
  result=acceptance_summary([self.make_review()])
  self.assertFalse(result["accepted"])
 def _record(self, output):
  digest=hashlib.sha256(output.read_bytes()).hexdigest()
  return BenchmarkRecord("mock","rev1","CPU",640,360,24,2,2,3,None,str(output),digest,True)
 def test_benchmark_ledger_records_verified_measurement(self):
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/"sample.mp4"; output.write_bytes(b"mock-video-artifact")
   p=Path(d)/"bench.jsonl"
   record_benchmark(p,self._record(output))
   self.assertEqual(json.loads(p.read_text())["backend_id"],"mock")
 def test_invalid_video_not_recorded(self):
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/"sample.mp4"; output.write_bytes(b"mock-video-artifact")
   record=self._record(output); record.valid_video=False
   with self.assertRaises(ValueError): record_benchmark(Path(d)/"x.jsonl",record)
 def test_missing_artifact_not_recorded(self):
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/"missing.mp4"
   record=BenchmarkRecord("mock","rev1","CPU",640,360,24,2,2,3,None,str(output),"0"*64,True)
   with self.assertRaises(ValueError): record_benchmark(Path(d)/"x.jsonl",record)
 def test_artifact_hash_mismatch_not_recorded(self):
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/"sample.mp4"; output.write_bytes(b"mock-video-artifact")
   record=self._record(output); record.output_sha256="0"*64
   with self.assertRaises(ValueError): record_benchmark(Path(d)/"x.jsonl",record)
 def test_non_finite_timing_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/"sample.mp4"; output.write_bytes(b"mock-video-artifact")
   record=self._record(output); record.wall_seconds=float("nan")
   with self.assertRaises(ValueError): record_benchmark(Path(d)/"x.jsonl",record)

if __name__=="__main__": unittest.main()

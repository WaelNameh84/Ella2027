import sys, tempfile, unittest, json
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
 def test_benchmark_ledger_records_valid_measurement(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"bench.jsonl"
   record=BenchmarkRecord("mock","rev1","CPU",640,360,24,2,2,3,None,"sample.mp4","abc",True)
   record_benchmark(p,record)
   self.assertEqual(json.loads(p.read_text())["backend_id"],"mock")
 def test_invalid_video_not_recorded(self):
  with tempfile.TemporaryDirectory() as d:
   record=BenchmarkRecord("mock","rev1","CPU",640,360,24,2,2,3,None,"x","abc",False)
   with self.assertRaises(ValueError): record_benchmark(Path(d)/"x.jsonl",record)

if __name__=="__main__": unittest.main()

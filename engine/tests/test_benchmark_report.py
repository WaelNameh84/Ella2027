import sys, tempfile, unittest, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_benchmark_report import load_records, summarize

def row(backend,case,revision="abc123",wall=10):
 return {"backend_id":backend,"model_revision":revision,"wall_seconds":wall,
 "requested_seconds":2,"peak_vram_mb":5000,"valid_video":True,
 "notes":json.dumps({"case_id":case})}

class BenchmarkReportTests(unittest.TestCase):
 def test_no_ranking_with_only_one_backend(self):
  result=summarize([row("a","1"),row("a","2"),row("a","3")])
  self.assertFalse(result["comparable"]); self.assertEqual(result["ranking_by_median_realtime_factor"],[])
 def test_ranking_requires_three_shared_cases_and_pinned_revisions(self):
  rows=[row("a",x,wall=10) for x in "123"]+[row("b",x,wall=5) for x in "123"]
  result=summarize(rows)
  self.assertTrue(result["comparable"]); self.assertEqual(result["ranking_by_median_realtime_factor"],["b","a"])
 def test_unpinned_revision_blocks_ranking(self):
  rows=[row("a",x) for x in "123"]+[row("b",x,"local-unpinned") for x in "123"]
  self.assertFalse(summarize(rows)["comparable"])
 def test_insufficient_shared_cases_blocks_ranking(self):
  rows=[row("a",x) for x in "123"]+[row("b",x) for x in "12"]
  self.assertFalse(summarize(rows)["comparable"])
 def test_duplicate_case_blocks_ranking(self):
  rows=[row("a",x) for x in "123"]+[row("b",x) for x in "123"]+[row("a","1")]
  self.assertFalse(summarize(rows)["comparable"])
 def test_invalid_video_rejected(self):
  r=row("a","1"); r["valid_video"]=False
  with self.assertRaises(ValueError): summarize([r])
 def test_jsonl_loader_requires_case_id(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"b.jsonl"; r=row("a","1"); r["notes"]="{}"; p.write_text(json.dumps(r))
   with self.assertRaises(ValueError): load_records(p)

if __name__=="__main__": unittest.main()

import sys, tempfile, unittest, json, hashlib
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_media_audit import inspect_video, audit_manifest

class MediaAuditTests(unittest.TestCase):
 def _mock_probe(self,payload):
  class Proc: returncode=0; stdout=json.dumps(payload); stderr=""
  return patch("ella_media_audit.subprocess.run",return_value=Proc())
 def test_inspect_video_records_hash_and_technical_metadata(self):
  payload={"streams":[{"codec_type":"video","codec_name":"h264","width":640,"height":360,
                       "avg_frame_rate":"24/1","duration":"2"}],"format":{"duration":"2"}}
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"clip.mp4"; p.write_bytes(b"video")
   with self._mock_probe(payload):
    result=inspect_video(p, ffprobe='/mock/ffprobe')
   self.assertEqual(result["width"],640)
   self.assertEqual(result["sha256"],hashlib.sha256(b"video").hexdigest())
 def test_rejects_file_without_video_stream(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"audio.mp4"; p.write_bytes(b"audio")
   with self._mock_probe({"streams":[{"codec_type":"audio"}],"format":{}}):
    with self.assertRaisesRegex(ValueError,"video_stream_missing"): inspect_video(p, ffprobe='/mock/ffprobe')
 def test_rejects_invalid_fps(self):
  payload={"streams":[{"codec_type":"video","width":640,"height":360,"avg_frame_rate":"0/0","duration":"2"}]}
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"clip.mp4"; p.write_bytes(b"video")
   with self._mock_probe(payload):
    with self.assertRaisesRegex(ValueError,"invalid_video"): inspect_video(p, ffprobe='/mock/ffprobe')
 def test_audit_marks_duplicate_content(self):
  payload={"streams":[{"codec_type":"video","width":640,"height":360,"avg_frame_rate":"24/1","duration":"2"}]}
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"clip.mp4"; p.write_bytes(b"same")
   manifest=Path(d)/"manifest.jsonl"
   manifest.write_text("\n".join(json.dumps({"video_path":str(p)}) for _ in range(2)))
   with self._mock_probe(payload):
    result=audit_manifest(manifest, ffprobe='/mock/ffprobe')
   self.assertEqual(result["row_count"],2)
   self.assertEqual(result["rejected_count"],1)
   self.assertIn("duplicate_file_content",result["results"][1]["errors"])
 def test_missing_file_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   manifest=Path(d)/"manifest.jsonl"
   manifest.write_text(json.dumps({"video_path":str(Path(d)/"missing.mp4")}))
   result=audit_manifest(manifest)
   self.assertEqual(result["rejected_count"],1)

if __name__=="__main__": unittest.main()

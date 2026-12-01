import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_job_manager import ShotJobManager

class JobManagerTests(unittest.TestCase):
 def test_completed_artifact_is_not_generated_twice(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]; m=ShotJobManager(d)
   def gen(p): calls.append(1); p.write_bytes(b"clip"); return p
   p=Path(d)/"shots/a.mp4"
   m.run_shot("a",p,gen); m.run_shot("a",p,gen)
   self.assertEqual(len(calls),1); self.assertEqual(m.summary()["completed"],1)
 def test_failed_attempt_retries_then_completes(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]
   def gen(p):
    calls.append(1)
    if len(calls)==1: raise RuntimeError("temporary")
    p.write_bytes(b"ok"); return p
   m=ShotJobManager(d,max_attempts=2,sleep=lambda _:None)
   m.run_shot("a",Path(d)/"a.mp4",gen)
   self.assertEqual(len(calls),2)
 def test_missing_or_changed_artifact_is_regenerated(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"a.mp4"; m=ShotJobManager(d); calls=[]
   def gen(out): calls.append(1); out.write_bytes(b"original"); return out
   m.run_shot("a",p,gen); p.write_bytes(b"tampered"); m.run_shot("a",p,gen)
   self.assertEqual(len(calls),2); self.assertEqual(p.read_bytes(),b"original")
 def test_interrupted_running_job_recovers_to_pending(self):
  with tempfile.TemporaryDirectory() as d:
   m=ShotJobManager(d); m.state["shots"]["a"]={"status":"running","attempts":1}; m._save()
   n=ShotJobManager(d); self.assertEqual(n.state["shots"]["a"]["status"],"pending")
 def test_retry_limit_is_bounded(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]
   def gen(p): calls.append(1); raise ValueError("no")
   m=ShotJobManager(d,max_attempts=2,sleep=lambda _:None)
   with self.assertRaises(RuntimeError): m.run_shot("a",Path(d)/"a.mp4",gen)
   self.assertEqual(len(calls),2); self.assertEqual(m.summary()["failed"],1)

 def test_failed_job_can_be_resumed_in_later_invocation(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]
   def fail(p): calls.append("fail"); raise RuntimeError("offline")
   m=ShotJobManager(d,max_attempts=1,sleep=lambda _:None)
   with self.assertRaises(RuntimeError): m.run_shot("a",Path(d)/"a.mp4",fail)
   def recover(p): calls.append("recover"); p.write_bytes(b"recovered"); return p
   n=ShotJobManager(d,max_attempts=1,sleep=lambda _:None)
   n.run_shot("a",Path(d)/"a.mp4",recover)
   self.assertEqual(calls,["fail","recover"])
   self.assertEqual(n.state["shots"]["a"]["attempts"],2)
 def test_failed_attempt_does_not_leave_partial_target(self):
  with tempfile.TemporaryDirectory() as d:
   target=Path(d)/"a.mp4"; m=ShotJobManager(d,max_attempts=1,sleep=lambda _:None)
   def partial(p): p.write_bytes(b"partial"); raise RuntimeError("interrupted")
   with self.assertRaises(RuntimeError): m.run_shot("a",target,partial)
   self.assertFalse(target.exists())
   self.assertFalse(list(Path(d).glob("*.attempt-*.mp4")))
 def test_unsafe_shot_id_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   m=ShotJobManager(d)
   with self.assertRaises(ValueError): m.run_shot("../escape",Path(d)/"x.mp4",lambda p:p)

 def test_backend_cannot_reuse_stale_existing_output(self):
  import os
  with tempfile.TemporaryDirectory() as d:
   target=Path(d)/"a.mp4"; target.write_bytes(b"old")
   os.utime(target,ns=(1,1))
   m=ShotJobManager(d,max_attempts=1,sleep=lambda _:None)
   with self.assertRaises(RuntimeError):
    m.run_shot("a",target,lambda p:target)
   self.assertEqual(m.summary()["failed"],1)

if __name__=="__main__": unittest.main()

import json
import tempfile
import unittest
from pathlib import Path
from ella_training_preflight import run

class TrainingPreflightTests(unittest.TestCase):
    def make_pack(self, root: Path, groups_per_split=(10,3,3)):
        pack=root/"pack"
        for split,count in zip(("train","validation","test"),groups_per_split):
            folder=pack/"character"; folder.mkdir(parents=True,exist_ok=True)
            rows=[]
            for i in range(count):
                seq=f"{split}-{i}"
                rows.append({"video_path":str(root/f"{seq}.mp4"),"sequence_id":seq,
                    "caption":"A person walks","character_id":"hero","source":"owned",
                    "license":"owner permission","permission_for_training":True,
                    "review_status":"approved"})
            (folder/f"{split}.jsonl").write_text("".join(json.dumps(x)+"\n" for x in rows))
        return pack

    def test_ready_pack_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); pack=self.make_pack(root)
            paths=[]
            for split,count in zip(("train","validation","test"),(10,3,3)):
                for i in range(count): paths.append(root/f"{split}-{i}.mp4")
            audit={"rejected_count":0,"results":[{"video_path":str(p),"ok":True,"errors":[]} for p in paths]}
            audit_path=root/"audit.json"; audit_path.write_text(json.dumps(audit))
            report=run(pack,audit_path,["character"],{"train":10,"validation":3,"test":3})
            self.assertTrue(report["all_ready_for_backend_review"])

    def test_split_group_leakage_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); pack=self.make_pack(root)
            path=pack/"character"/"validation.jsonl"
            rows=[json.loads(x) for x in path.read_text().splitlines()]
            rows[0]["sequence_id"]="train-0"
            path.write_text("".join(json.dumps(x)+"\n" for x in rows))
            audit={"rejected_count":0,"results":[]}
            audit_path=root/"audit.json"; audit_path.write_text(json.dumps(audit))
            report=run(pack,audit_path,["character"],{"train":10,"validation":3,"test":3})
            self.assertFalse(report["all_ready_for_backend_review"])
            self.assertTrue(any(x.startswith("group_leakage:") for x in report["profiles"]["character"]["blockers"]))

    def test_missing_audit_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); pack=self.make_pack(root)
            report=run(pack,root/"missing.json",["character"],{"train":10,"validation":3,"test":3})
            self.assertIn("media_audit_report_missing",report["profiles"]["character"]["blockers"])

if __name__=="__main__": unittest.main()

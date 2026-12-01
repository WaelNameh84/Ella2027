import json
import tempfile
import unittest
from pathlib import Path
from ella_ltx_metadata_export import export

class LtxMetadataExportTests(unittest.TestCase):
    def make_inputs(self,root):
        pack=root/"pack"; folder=pack/"character"; folder.mkdir(parents=True)
        for split in ("train","validation","test"):
            video=root/f"{split}.mp4"; video.write_bytes(b"fake-video")
            row={"video_path":str(video),"caption_en":"A person walks naturally",
                 "permission_for_training":True,"review_status":"approved"}
            (folder/f"{split}.jsonl").write_text(json.dumps(row)+"\n")
        preflight={"training_started":False,"weights_downloaded":False,
                   "profiles":{"character":{"ready_for_backend_review":True}}}
        pf=root/"preflight.json"; pf.write_text(json.dumps(preflight))
        return pack,pf

    def test_exports_metadata_without_copying_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); pack,pf=self.make_inputs(root)
            out=root/"export"
            result=export(pack,pf,"character",out)
            self.assertEqual(result["counts"],{"train":1,"validation":1,"test":1})
            data=json.loads((out/"train.json").read_text())
            self.assertEqual(set(data[0]),{"caption","media_path"})
            self.assertEqual(Path(data[0]["media_path"]), (root/"train.mp4").resolve())
            self.assertFalse(result["media_copied"])

    def test_not_ready_profile_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); pack,pf=self.make_inputs(root)
            gate=json.loads(pf.read_text()); gate["profiles"]["character"]["ready_for_backend_review"]=False
            pf.write_text(json.dumps(gate))
            with self.assertRaisesRegex(ValueError,"profile_not_ready"):
                export(pack,pf,"character",root/"out")

    def test_missing_english_caption_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); pack,pf=self.make_inputs(root)
            path=pack/"character"/"train.jsonl"
            row=json.loads(path.read_text()); row["caption_en"]=""
            path.write_text(json.dumps(row)+"\n")
            with self.assertRaisesRegex(ValueError,"caption_en_required"):
                export(pack,pf,"character",root/"out")

if __name__=="__main__":unittest.main()

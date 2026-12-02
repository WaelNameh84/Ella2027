import json
import tempfile
import unittest
from pathlib import Path
from ella_finetrainers_dataset_export import export

class FinetrainersDatasetExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.pack=self.root/"pack"
        folder=self.pack/"motion"
        folder.mkdir(parents=True)
        for split in ("train","validation","test"):
            video=self.root/f"{split}.mp4"
            video.write_bytes(b"fixture")
            row={"video_path":str(video),"caption":"وصف عربي","caption_en":"A person walks naturally.",
                 "permission_for_training":True,"review_status":"approved"}
            (folder/f"{split}.jsonl").write_text(json.dumps(row)+"\n",encoding="utf-8")
        self.preflight=self.root/"preflight.json"
        self.preflight.write_text(json.dumps({"training_started":False,"weights_downloaded":False,
            "profiles":{"motion":{"ready_for_backend_review":True}}}),encoding="utf-8")

    def test_exports_exact_video_list_format_without_copying_media(self):
        out=self.root/"export"
        report=export(self.pack,self.preflight,"motion",out)
        train=out/"motion"/"train"
        self.assertTrue((train/"prompts.txt").is_file())
        self.assertTrue((train/"videos.txt").is_file())
        self.assertEqual((train/"prompts.txt").read_text().strip(),"A person walks naturally.")
        self.assertEqual(Path((train/"videos.txt").read_text().strip()),self.root/"train.mp4")
        config=json.loads(Path(report["training_config"]).read_text())
        self.assertEqual(config["datasets"][0]["dataset_type"],"video")
        self.assertEqual(config["datasets"][0]["video_resolution_buckets"],[[49,512,768]])
        self.assertEqual(report["training_uses_only"],"train")
        self.assertFalse(report["media_copied"])

    def test_missing_english_caption_is_blocked(self):
        path=self.pack/"motion"/"validation.jsonl"
        row=json.loads(path.read_text())
        row["caption_en"]=""
        path.write_text(json.dumps(row)+"\n")
        with self.assertRaisesRegex(ValueError,"caption_en_required"):
            export(self.pack,self.preflight,"motion",self.root/"out")

    def test_unapproved_preflight_is_blocked(self):
        self.preflight.write_text(json.dumps({"profiles":{"motion":{"ready_for_backend_review":False}}}))
        with self.assertRaisesRegex(ValueError,"profile_not_ready"):
            export(self.pack,self.preflight,"motion",self.root/"out")

    def test_invalid_temporal_frame_count_is_blocked(self):
        with self.assertRaisesRegex(ValueError,"8k\+1"):
            export(self.pack,self.preflight,"motion",self.root/"out",frames=48)

if __name__=="__main__": unittest.main()

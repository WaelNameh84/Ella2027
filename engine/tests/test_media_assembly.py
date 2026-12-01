import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import ella_media_assembly as media

class MediaAssemblyTests(unittest.TestCase):
 def test_subtitles_are_burned_in_a_separate_ffmpeg_pass(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); clip=root/"clip.mp4"; clip.write_bytes(b"clip")
   srt=root/"captions.srt"; srt.write_text("1\\n00:00:00,000 --> 00:00:01,000\\nHello\\n")
   commands=[]
   def fake_run(cmd,**kwargs):
    commands.append(cmd); Path(cmd[-1]).write_bytes(b"encoded")
   with patch.object(media,"ffmpeg_available",return_value=True), \
        patch.object(media,"probe_video",return_value={"width":640,"height":360,"duration":1,"codec":"h264"}), \
        patch.object(media.subprocess,"run",side_effect=fake_run):
    out=media.assemble_clips([clip],root/"out.mp4",subtitles=srt)
   self.assertEqual(out.read_bytes(),b"encoded")
   self.assertEqual(len(commands),2)
   self.assertIn("-filter_complex",commands[0])
   self.assertNotIn("-vf",commands[0])
   self.assertIn("-vf",commands[1])
 def test_empty_clip_list_rejected_before_ffmpeg(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,"No clips"):
    media.assemble_clips([],Path(d)/"out.mp4")
 def test_invalid_fps_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,"fps"):
    media.assemble_clips(["unused.mp4"],Path(d)/"out.mp4",fps=0)

if __name__=="__main__": unittest.main()

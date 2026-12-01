import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ella_story_schema import story_from_dict
from ella_continuity import build_continuity_bible, apply_continuity
from ella_audio_timeline import build_dialogue_timeline, to_srt
from ella_pipeline import prepare_project

SAMPLE={
 "title":"Ella Test Story","style":"cinematic realistic",
 "characters":[{"character_id":"hero","name":"ليلى","visual_description":"young woman, short black hair, green coat","voice_description":"warm Arabic female voice","wardrobe_lock":"same green coat"}],
 "shots":[
  {"shot_id":"shot_001","scene_id":"scene_001","duration_seconds":4,"prompt":"She enters the old library.","camera":"wide establishing shot","action":"walks slowly","character_ids":["hero"],"dialogue":[{"character_id":"hero","text":"أين أنت؟","language":"ar","emotion":"worried"}]},
  {"shot_id":"shot_002","scene_id":"scene_001","duration_seconds":5,"prompt":"She looks toward the window.","camera":"close-up","action":"turns her head","character_ids":["hero"],"dialogue":[]}
 ]
}

class OfflinePipelineTests(unittest.TestCase):
 def test_story_validation_and_duration(self):
  story=story_from_dict(SAMPLE)
  self.assertEqual(story.total_duration_seconds,9)
 def test_unknown_character_rejected(self):
  bad={**SAMPLE,"shots":[{**SAMPLE["shots"][0],"character_ids":["ghost"]}]}
  with self.assertRaises(ValueError): story_from_dict(bad)
 def test_continuity_lock_reused(self):
  story=story_from_dict(SAMPLE); bible=build_continuity_bible(story)
  self.assertEqual(len(bible["shots"]),2)
  specs=apply_continuity(story)
  self.assertIn("Same recurring character ليلى",specs[0]["positive_prompt"])
  self.assertIn("Same recurring character ليلى",specs[1]["positive_prompt"])
 def test_dialogue_timeline_and_srt(self):
  story=story_from_dict(SAMPLE); timeline=build_dialogue_timeline(story)
  self.assertEqual(timeline[0]["start_seconds"],0)
  self.assertEqual(timeline[0]["end_seconds"],4)
  self.assertIn("أين أنت؟",to_srt(timeline))
 def test_project_preparation_writes_contracts(self):
  story=story_from_dict(SAMPLE)
  with tempfile.TemporaryDirectory() as d:
   result=prepare_project(story,d)
   self.assertEqual(result["status"],"prepared_waiting_for_video_backend")
   for name in result["artifacts"]: self.assertTrue((Path(d)/name).is_file())

 def test_dialogue_timing_can_be_aligned_to_real_tts_durations(self):
  from ella_audio_timeline import align_dialogue_timeline_to_audio
  story=story_from_dict(SAMPLE); timeline=build_dialogue_timeline(story)
  aligned=align_dialogue_timeline_to_audio(timeline,{"shot_001:0":"voice.wav"},lambda _:1.75)
  self.assertEqual(aligned[0]["start_seconds"],0)
  self.assertEqual(aligned[0]["end_seconds"],1.75)
  self.assertEqual(aligned[0]["timing_status"],"measured_from_tts_audio")
 def test_audio_alignment_requires_each_utterance_file(self):
  from ella_audio_timeline import align_dialogue_timeline_to_audio
  timeline=build_dialogue_timeline(story_from_dict(SAMPLE))
  with self.assertRaisesRegex(ValueError,"missing_audio_for_utterance"):
   align_dialogue_timeline_to_audio(timeline,{},lambda _:1.0)

 def test_tts_audio_cannot_overflow_shot_duration(self):
  from ella_audio_timeline import align_dialogue_timeline_to_audio
  timeline=build_dialogue_timeline(story_from_dict(SAMPLE))
  with self.assertRaisesRegex(ValueError,"exceeds_shot_duration"):
   align_dialogue_timeline_to_audio(timeline,{"shot_001:0":"long.wav"},lambda _:4.5)

 def test_explicit_english_prompt_is_preserved_for_backend(self):
  data={**SAMPLE,"shots":[{**SAMPLE["shots"][0],"english_prompt":"A young woman enters an old library."}]}
  spec=apply_continuity(story_from_dict(data))[0]
  self.assertEqual(spec["english_prompt"],"A young woman enters an old library.")
 def test_empty_english_prompt_is_rejected(self):
  bad={**SAMPLE,"shots":[{**SAMPLE["shots"][0],"english_prompt":"  "}]}
  with self.assertRaisesRegex(ValueError,"english_prompt cannot be empty"): story_from_dict(bad)

if __name__=="__main__": unittest.main()

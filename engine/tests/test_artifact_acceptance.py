import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ella_artifact_acceptance import inspect_artifact


class ArtifactAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.video = Path(self.tmp.name) / "sample.mp4"
        self.video.write_bytes(b"fixture")

    def probe(self, *, audio=True, width=1280, height=720, fps="24/1",
              duration="5.0", vstart="0.0", astart="0.0"):
        streams = [{"codec_type": "video", "width": width, "height": height,
                    "avg_frame_rate": fps, "duration": duration, "start_time": vstart,
                    "codec_name": "h264"}]
        if audio:
            streams.append({"codec_type": "audio", "start_time": astart, "codec_name": "aac"})
        return {"streams": streams, "format": {"duration": duration}}

    def run_probe(self, payload, **kwargs):
        class Result:
            stdout = json.dumps(payload)
            stderr = ""
            returncode = 0
        with patch("ella_artifact_acceptance.shutil.which", return_value="/usr/bin/ffprobe"), \
             patch("ella_artifact_acceptance.subprocess.run", return_value=Result()):
            return inspect_artifact(self.video, **kwargs)

    def test_valid_video_and_audio_pass(self):
        result = self.run_probe(self.probe(), expected_width=1280, expected_height=720,
                                expected_fps=24, expected_duration=5, require_audio=True)
        self.assertTrue(result["passed"])
        self.assertTrue(result["media"]["audio_present"])

    def test_missing_audio_is_blocked_when_required(self):
        result = self.run_probe(self.probe(audio=False), require_audio=True)
        self.assertIn("audio_stream_missing", result["blockers"])

    def test_resolution_and_fps_mismatch_are_blocked(self):
        result = self.run_probe(self.probe(width=640, fps="8/1"),
                                expected_width=1280, expected_fps=24)
        self.assertTrue(any(x.startswith("width_mismatch") for x in result["blockers"]))
        self.assertTrue(any(x.startswith("fps_mismatch") for x in result["blockers"]))

    def test_audio_video_start_offset_is_blocked(self):
        result = self.run_probe(self.probe(astart="0.5"), require_audio=True)
        self.assertTrue(any(x.startswith("audio_video_start_offset_exceeded") for x in result["blockers"]))

    def test_missing_file_is_blocked(self):
        self.video.unlink()
        result = inspect_artifact(self.video)
        self.assertIn("video_file_missing_or_empty", result["blockers"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Offline Ella production planner and backend adapter contract."""
from __future__ import annotations
from pathlib import Path
from typing import Any, Protocol
import json
from ella_story_schema import Story, story_from_dict
from ella_continuity import build_continuity_bible, apply_continuity
from ella_audio_timeline import build_dialogue_timeline, to_srt

class VideoBackend(Protocol):
    def generate_shot(self, shot_spec: dict[str,Any], output_path: Path) -> Path: ...

def prepare_project(story: Story, output_dir: str|Path) -> dict[str,Any]:
    story.validate()
    root=Path(output_dir); root.mkdir(parents=True,exist_ok=True)
    (root/"shots").mkdir(exist_ok=True)
    bible=build_continuity_bible(story)
    shot_specs=apply_continuity(story)
    timeline=build_dialogue_timeline(story)
    (root/"story.json").write_text(story.to_json()+"\n",encoding="utf-8")
    (root/"continuity_bible.json").write_text(json.dumps(bible,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (root/"shot_specs.json").write_text(json.dumps(shot_specs,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (root/"dialogue_timeline.json").write_text(json.dumps(timeline,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (root/"subtitles.srt").write_text(to_srt(timeline),encoding="utf-8")
    manifest={"project_title":story.title,"shot_count":len(story.shots),
              "total_duration_seconds":story.total_duration_seconds,
              "fps":story.fps,"aspect_ratio":story.aspect_ratio,
              "status":"prepared_waiting_for_video_backend",
              "video_generated":False,"audio_generated":False,
              "artifacts":["story.json","continuity_bible.json","shot_specs.json","dialogue_timeline.json","subtitles.srt"]}
    (root/"project_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return manifest

def render_project(story: Story, backend: VideoBackend, output_dir: str|Path) -> list[str]:
    """Calls an explicitly supplied backend; no fake generation or hidden provider choice."""
    root=Path(output_dir); (root/"shots").mkdir(parents=True,exist_ok=True)
    specs=apply_continuity(story); outputs=[]
    for spec in specs:
        target=root/"shots"/f"{spec['shot_id']}.mp4"
        result=Path(backend.generate_shot(spec,target))
        if not result.is_file() or result.stat().st_size==0:
            raise RuntimeError(f"Backend did not produce a valid artifact for {spec['shot_id']}")
        outputs.append(str(result))
    return outputs

def load_story(path: str|Path) -> Story:
    return story_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

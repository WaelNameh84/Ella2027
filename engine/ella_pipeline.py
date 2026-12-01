#!/usr/bin/env python3
"""Offline Ella production planner and backend adapter contract."""
from __future__ import annotations
from pathlib import Path
from typing import Any, Protocol
import json
from ella_story_schema import Story, story_from_dict
from ella_continuity import build_continuity_bible, apply_continuity
from ella_audio_timeline import build_dialogue_timeline, to_srt
from ella_reference_registry import ReferenceRegistry

class VideoBackend(Protocol):
    def generate_shot(self, shot_spec: dict[str,Any], output_path: Path) -> Path: ...

def _attach_references(specs: list[dict[str,Any]], registry: ReferenceRegistry|None,
                       backend_supports_references: bool) -> list[dict[str,Any]]:
    if registry is None: return specs
    character_ids=sorted({cid for spec in specs for cid in spec["character_ids"]})
    manifest=registry.approved_manifest(character_ids)
    has_refs=any(manifest.values())
    if has_refs and not backend_supports_references:
        raise ValueError("Approved character references exist, but the selected backend does not declare reference-conditioning support")
    for spec in specs:
        spec["character_references"]={cid:manifest.get(cid,[]) for cid in spec["character_ids"]}
        spec["reference_conditioning_required"]=bool(spec["character_references"] and any(spec["character_references"].values()))
    return specs

def prepare_project(story: Story, output_dir: str|Path,
                    reference_registry: ReferenceRegistry|None=None) -> dict[str,Any]:
    story.validate()
    root=Path(output_dir); root.mkdir(parents=True,exist_ok=True)
    (root/"shots").mkdir(exist_ok=True)
    bible=build_continuity_bible(story)
    shot_specs=apply_continuity(story)
    shot_specs=_attach_references(shot_specs,reference_registry,True)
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
              "reference_count":sum(len(v) for v in (reference_registry.approved_manifest(
                  sorted({cid for s in shot_specs for cid in s["character_ids"]})).values()) if reference_registry else []),
              "artifacts":["story.json","continuity_bible.json","shot_specs.json","dialogue_timeline.json","subtitles.srt"]}
    (root/"project_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return manifest

def render_project(story: Story, backend: VideoBackend, output_dir: str|Path,
                   reference_registry: ReferenceRegistry|None=None) -> list[str]:
    """Calls an explicitly supplied backend; no fake generation or hidden provider choice."""
    root=Path(output_dir); (root/"shots").mkdir(parents=True,exist_ok=True)
    specs=apply_continuity(story)
    capabilities=getattr(backend,"capabilities",None)
    supports_refs=bool(getattr(capabilities,"supports_character_reference",False))
    specs=_attach_references(specs,reference_registry,supports_refs)
    outputs=[]
    for spec in specs:
        target=root/"shots"/f"{spec['shot_id']}.mp4"
        result=Path(backend.generate_shot(spec,target))
        if not result.is_file() or result.stat().st_size==0:
            raise RuntimeError(f"Backend did not produce a valid artifact for {spec['shot_id']}")
        outputs.append(str(result))
    return outputs

def load_story(path: str|Path) -> Story:
    return story_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

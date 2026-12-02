#!/usr/bin/env python3
"""Offline Ella production planner and resumable backend adapter."""
from __future__ import annotations
from pathlib import Path
from typing import Any, Protocol
import json
from ella_story_schema import Story, story_from_dict
from ella_continuity import build_continuity_bible, apply_continuity
from ella_audio_timeline import build_dialogue_timeline, to_srt
from ella_reference_registry import ReferenceRegistry
from ella_job_manager import ShotJobManager
from ella_backend_contract import RenderRequirements, require_compatible_backend
class VideoBackend(Protocol):
 def generate_shot(self,shot_spec:dict[str,Any],output_path:Path)->Path: ...
def _attach_references(specs:list[dict[str,Any]],registry:ReferenceRegistry|None,backend_supports_references:bool)->list[dict[str,Any]]:
 if registry is None:return specs
 character_ids=sorted({cid for spec in specs for cid in spec["character_ids"]}); manifest=registry.approved_manifest(character_ids)
 has_refs=any(manifest.values())
 if has_refs and not backend_supports_references: raise ValueError("Approved character references exist, but the selected backend does not declare reference-conditioning support")
 for spec in specs:
  spec["character_references"]={cid:manifest.get(cid,[]) for cid in spec["character_ids"]}
  spec["reference_conditioning_required"]=bool(spec["character_references"] and any(spec["character_references"].values()))
 return specs
def prepare_project(story:Story,output_dir:str|Path,reference_registry:ReferenceRegistry|None=None)->dict[str,Any]:
 story.validate(); root=Path(output_dir); root.mkdir(parents=True,exist_ok=True); (root/"shots").mkdir(exist_ok=True)
 bible=build_continuity_bible(story); shot_specs=_attach_references(apply_continuity(story),reference_registry,True)
 timeline=build_dialogue_timeline(story)
 for name,data in (("story.json",story.to_json()),("continuity_bible.json",json.dumps(bible,ensure_ascii=False,indent=2)),
  ("shot_specs.json",json.dumps(shot_specs,ensure_ascii=False,indent=2)),("dialogue_timeline.json",json.dumps(timeline,ensure_ascii=False,indent=2)),
  ("subtitles.srt",to_srt(timeline))): (root/name).write_text(data+"\n",encoding="utf-8")
 approved=reference_registry.approved_manifest(sorted({cid for s in shot_specs for cid in s["character_ids"]})) if reference_registry else {}
 manifest={"project_title":story.title,"shot_count":len(story.shots),"total_duration_seconds":story.total_duration_seconds,
  "fps":story.fps,"aspect_ratio":story.aspect_ratio,"status":"prepared_waiting_for_video_backend",
  "video_generated":False,"audio_generated":False,"reference_count":sum(len(v) for v in approved.values()),
  "artifacts":["story.json","continuity_bible.json","shot_specs.json","dialogue_timeline.json","subtitles.srt"]}
 (root/"project_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 return manifest
def render_project(story:Story,backend:VideoBackend,output_dir:str|Path,reference_registry:ReferenceRegistry|None=None,
                   max_attempts:int=2,sleep=None,backoff=None,
                   render_requirements:RenderRequirements|None=None)->list[str]:
 """Render/resume shots; successful checksum-valid artifacts are never generated again."""
 story.validate(); root=Path(output_dir); (root/"shots").mkdir(parents=True,exist_ok=True)
 capabilities=getattr(backend,"capabilities",None)
 if capabilities is not None:
  if render_requirements is None:
   raise ValueError("render_requirements_required_for_capability_backend")
  if render_requirements.fps != story.fps:
   raise ValueError("render_requirements_fps_must_match_story_fps")
  longest_shot=max(float(shot.duration_seconds) for shot in story.shots)
  if render_requirements.duration_seconds+1e-9 < longest_shot:
   raise ValueError("render_requirements_duration_below_story_shot")
  require_compatible_backend(capabilities,render_requirements)
 specs=_attach_references(apply_continuity(story),reference_registry,bool(getattr(capabilities,"supports_character_reference",False)))
 manager=ShotJobManager(root,max_attempts=max_attempts,**({"sleep":sleep} if sleep else {}),**({"backoff":backoff} if backoff else {}))
 outputs=[]
 for spec in specs:
  target=root/"shots"/f"{spec['shot_id']}.mp4"
  outputs.append(manager.run_shot(spec["shot_id"],target,lambda path,s=spec:backend.generate_shot(s,path)))
 return outputs
def load_story(path:str|Path)->Story:return story_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

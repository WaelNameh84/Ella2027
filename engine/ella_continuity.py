#!/usr/bin/env python3
"""Character and visual continuity controls; deterministic, model-independent."""
from __future__ import annotations
from typing import Any
from ella_story_schema import Story
from ella_motion_plan import MotionPlan, build_motion_spec

def build_continuity_bible(story: Story) -> dict[str,Any]:
    story.validate()
    characters={}
    for c in story.characters:
        characters[c.character_id]={"name":c.name,"immutable_visual_identity":c.visual_description.strip(),
          "wardrobe_lock":c.wardrobe_lock.strip(),"voice_identity":c.voice_description.strip(),
          "do_not_change":["face identity","hair and distinctive features","body proportions","voice identity"]}
    shots=[]
    for i,s in enumerate(story.shots,1):
        ids=s.character_ids or []
        shots.append({"shot_id":s.shot_id,"scene_id":s.scene_id,"sequence_index":i,
          "character_locks":{cid:characters[cid] for cid in ids},"continuity_notes":s.continuity_notes,
          "prompt_prefix":continuity_prompt(story,ids),
          "motion_spec":build_motion_spec(MotionPlan(**s.motion_plan)) if s.motion_plan else None})
    return {"story_title":story.title,"style_lock":story.style,"characters":characters,"shots":shots}

def continuity_prompt(story: Story, character_ids: list[str]) -> str:
    by_id={c.character_id:c for c in story.characters}
    blocks=[f"Visual style continuity: {story.style}."]
    for cid in character_ids:
        c=by_id[cid]; blocks.append(f"Same recurring character {c.name} ({cid}); preserve exactly: {c.visual_description}.")
        if c.wardrobe_lock: blocks.append(f"Wardrobe continuity: {c.wardrobe_lock}.")
    blocks.append("Do not redesign, replace, age-shift, or alter recurring character identity between shots.")
    return " ".join(blocks)

def apply_continuity(story: Story) -> list[dict[str,Any]]:
    story.validate(); out=[]
    for s in story.shots:
        motion=build_motion_spec(MotionPlan(**s.motion_plan)) if s.motion_plan else None
        out.append({"shot_id":s.shot_id,"scene_id":s.scene_id,"duration_seconds":s.duration_seconds,
          "positive_prompt":continuity_prompt(story,s.character_ids or [])+" "+s.prompt,\n          "english_prompt":s.english_prompt,
          "camera":s.camera,"action":s.action,"dialogue":[d.__dict__ for d in (s.dialogue or [])],
          "character_ids":s.character_ids or [],"continuity_notes":s.continuity_notes,
          "motion_spec":motion,
          "motion_prompt":__import__("ella_motion_plan").motion_prompt(motion) if motion else "",
          "reference_policy":"Reuse approved reference images/embeddings for the same character when the selected backend supports conditioning; prompt-only continuity is not a guarantee."})
    return out

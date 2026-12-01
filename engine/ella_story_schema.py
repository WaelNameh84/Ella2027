#!/usr/bin/env python3
"""Validated story/shot contract for Ella Cinematic Engine (stdlib only)."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any
import json, math, re

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")

@dataclass
class Character:
    character_id: str
    name: str
    visual_description: str
    voice_description: str = ""
    wardrobe_lock: str = ""

@dataclass
class Dialogue:
    character_id: str
    text: str
    language: str = "ar"
    emotion: str = "neutral"

@dataclass
class Shot:
    shot_id: str
    scene_id: str
    duration_seconds: float
    prompt: str
    camera: str = "medium shot, stable camera"
    action: str = ""
    dialogue: list[Dialogue] | None = None
    character_ids: list[str] | None = None
    continuity_notes: str = ""

@dataclass
class Story:
    title: str
    style: str
    characters: list[Character]
    shots: list[Shot]
    aspect_ratio: str = "16:9"
    fps: int = 24

    def validate(self) -> None:
        errors=[]
        if not isinstance(self.title,str) or not self.title.strip(): errors.append("title is required")
        if not isinstance(self.shots,list) or not self.shots: errors.append("at least one shot is required")
        ids=[c.character_id for c in self.characters]
        if len(ids)!=len(set(ids)): errors.append("duplicate character_id")
        for c in self.characters:
            if not _SAFE_ID.fullmatch(c.character_id or ""): errors.append(f"unsafe character_id: {c.character_id!r}")
            if not c.name.strip(): errors.append(f"{c.character_id}: character name is required")
            if not c.visual_description.strip(): errors.append(f"{c.character_id}: visual_description is required")
        known=set(ids); shot_ids=set()
        for s in self.shots:
            if not _SAFE_ID.fullmatch(s.shot_id or ""): errors.append(f"unsafe shot_id: {s.shot_id!r}")
            if not _SAFE_ID.fullmatch(s.scene_id or ""): errors.append(f"{s.shot_id}: unsafe scene_id")
            if s.shot_id in shot_ids: errors.append(f"duplicate shot_id: {s.shot_id}")
            shot_ids.add(s.shot_id)
            try: duration=float(s.duration_seconds)
            except (TypeError,ValueError): duration=float("nan")
            if not math.isfinite(duration) or duration<=0: errors.append(f"{s.shot_id}: duration must be finite and positive")
            if not isinstance(s.prompt,str) or not s.prompt.strip(): errors.append(f"{s.shot_id}: prompt is required")
            unknown=set(s.character_ids or [])-known
            if unknown: errors.append(f"{s.shot_id}: unknown characters {sorted(unknown)}")
            for d in s.dialogue or []:
                if d.character_id not in known: errors.append(f"{s.shot_id}: dialogue references unknown character {d.character_id}")
                if not isinstance(d.text,str) or not d.text.strip(): errors.append(f"{s.shot_id}: dialogue text cannot be empty")
        if self.fps not in (12,15,20,24,25,30,48,50,60): errors.append("unsupported fps")
        if self.aspect_ratio not in ("16:9","9:16","1:1","4:3","21:9"): errors.append("unsupported aspect_ratio")
        if errors: raise ValueError("; ".join(errors))

    @property
    def total_duration_seconds(self) -> float:
        return round(sum(float(s.duration_seconds) for s in self.shots),3)

    def to_dict(self) -> dict[str,Any]:
        self.validate()
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(),ensure_ascii=False,indent=2)

def story_from_dict(data: dict[str,Any]) -> Story:
    chars=[Character(**c) for c in data.get("characters",[])]
    shots=[]
    for raw in data.get("shots",[]):
        item=dict(raw)
        item["dialogue"]=[Dialogue(**d) for d in item.get("dialogue",[])]
        shots.append(Shot(**item))
    story=Story(title=data.get("title",""),style=data.get("style","cinematic"),
                characters=chars,shots=shots,aspect_ratio=data.get("aspect_ratio","16:9"),
                fps=int(data.get("fps",24)))
    story.validate()
    return story

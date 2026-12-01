#!/usr/bin/env python3
"""Dialogue timeline, subtitle generation and timing validation (stdlib only)."""
from __future__ import annotations
from typing import Any
from ella_story_schema import Story

def _stamp(seconds: float) -> str:
    ms=max(0,round(seconds*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def build_dialogue_timeline(story: Story) -> list[dict[str,Any]]:
    story.validate(); cursor=0.0; rows=[]
    for shot in story.shots:
        lines=shot.dialogue or []
        if lines:
            # Until generated speech durations are available, allocate equal windows within the shot.
            window=shot.duration_seconds/len(lines)
            for i,line in enumerate(lines):
                start=cursor+i*window; end=cursor+(i+1)*window
                rows.append({"shot_id":shot.shot_id,"character_id":line.character_id,
                             "text":line.text,"language":line.language,"emotion":line.emotion,
                             "start_seconds":round(start,3),"end_seconds":round(end,3),
                             "timing_status":"estimated_until_tts_alignment"})
        cursor+=shot.duration_seconds
    return rows

def to_srt(timeline: list[dict[str,Any]]) -> str:
    chunks=[]
    for i,row in enumerate(timeline,1):
        chunks.append(f"{i}\n{_stamp(row['start_seconds'])} --> {_stamp(row['end_seconds'])}\n{row['text']}\n")
    return "\n".join(chunks)

def validate_audio_assets(timeline: list[dict[str,Any]], audio_by_shot: dict[str,str]) -> list[str]:
    errors=[]
    for row in timeline:
        path=audio_by_shot.get(row["shot_id"])
        if not path: errors.append(f"missing_audio_for_shot:{row['shot_id']}")
    return errors

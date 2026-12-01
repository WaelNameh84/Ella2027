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
                rows.append({"shot_id":shot.shot_id,"utterance_index":i,"character_id":line.character_id,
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



def align_dialogue_timeline_to_audio(timeline: list[dict[str,Any]],
                                     audio_by_utterance: dict[str,str],
                                     duration_probe=None) -> list[dict[str,Any]]:
    """Replace estimated equal windows with measured per-utterance audio durations.

    Keys are '<shot_id>:<utterance_index>'. duration_probe(path) must return seconds;
    callers may inject ffprobe or a deterministic test double.
    """
    if duration_probe is None:
        def duration_probe(path):
            import shutil, subprocess
            ffprobe=shutil.which("ffprobe")
            if not ffprobe:
                raise RuntimeError("ffprobe is required for measured audio alignment")
            result=subprocess.run([ffprobe,"-v","error","-show_entries","format=duration",
                "-of","default=noprint_wrappers=1:nokey=1",str(path)],
                capture_output=True,text=True,check=True)
            return float(result.stdout.strip())
    shot_ends={}
    for row in timeline:
        shot_ends[row["shot_id"]]=max(shot_ends.get(row["shot_id"],0.0),float(row["end_seconds"]))
    aligned=[]; cursor_by_shot={}
    for row in timeline:
        key=f"{row['shot_id']}:{row.get('utterance_index',0)}"
        path=audio_by_utterance.get(key)
        if not path:
            raise ValueError(f"missing_audio_for_utterance:{key}")
        duration=float(duration_probe(path))
        import math
        if not math.isfinite(duration) or duration<=0:
            raise ValueError(f"invalid_audio_duration:{key}")
        start=cursor_by_shot.get(row["shot_id"],float(row["start_seconds"]))
        end=start+duration
        if end > shot_ends[row["shot_id"]]+0.001:
            raise ValueError(f"tts_audio_exceeds_shot_duration:{key}")
        aligned.append({**row,"audio_path":str(path),"start_seconds":round(start,3),
            "end_seconds":round(end,3),"audio_duration_seconds":round(duration,3),
            "timing_status":"measured_from_tts_audio"})
        cursor_by_shot[row["shot_id"]]=end
    return aligned

#!/usr/bin/env python3
"""Safe FFmpeg assembly helpers for completed clips; no model inference."""
from __future__ import annotations
import json, shutil, subprocess
from pathlib import Path
from typing import Any

def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None

def probe_video(path: str|Path) -> dict[str,Any]:
    ffprobe=shutil.which("ffprobe")
    if not ffprobe: raise RuntimeError("ffprobe is required to validate generated video artifacts")
    p=subprocess.run([ffprobe,"-v","error","-show_streams","-show_format","-of","json",str(path)],
                     capture_output=True,text=True,check=True)
    data=json.loads(p.stdout)
    videos=[s for s in data.get("streams",[]) if s.get("codec_type")=="video"]
    if not videos: raise ValueError(f"No video stream: {path}")
    return {"duration":float(data["format"].get("duration",0)),
            "width":videos[0].get("width"),"height":videos[0].get("height"),
            "codec":videos[0].get("codec_name")}

def assemble_clips(clips: list[str|Path], output: str|Path, fps: int=24,
                   audio_file: str|Path|None=None, subtitles: str|Path|None=None) -> Path:
    if not clips: raise ValueError("No clips supplied")
    if not ffmpeg_available(): raise RuntimeError("FFmpeg is not installed")
    out=Path(output); out.parent.mkdir(parents=True,exist_ok=True)
    work=out.parent/".ella_concat_list.txt"
    # concat demuxer paths are escaped conservatively; generated clips must be validated first.
    for clip in clips: probe_video(clip)
    lines=[]
    for clip in clips:
        p=str(Path(clip).resolve()).replace("'","'\\''")
        lines.append(f"file '{p}'")
    work.write_text("\n".join(lines)+"\n",encoding="utf-8")
    cmd=["ffmpeg","-hide_banner","-y","-f","concat","-safe","0","-i",str(work)]
    if audio_file:
        cmd += ["-i",str(audio_file),"-map","0:v:0","-map","1:a:0","-shortest"]
    else: cmd += ["-map","0:v:0","-an"]
    vf=f"fps={int(fps)}"
    if subtitles: vf += f",subtitles='{Path(subtitles).resolve()}'"
    cmd += ["-vf",vf,"-c:v","libx264","-pix_fmt","yuv420p","-preset","medium","-crf","18","-movflags","+faststart",str(out)]
    subprocess.run(cmd,check=True,capture_output=True,text=True)
    if not out.is_file() or out.stat().st_size==0: raise RuntimeError("FFmpeg produced an empty output")
    probe_video(out)
    return out

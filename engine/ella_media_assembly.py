#!/usr/bin/env python3
"""FFmpeg assembly helpers for completed clips; no model inference."""
from __future__ import annotations
import json, shutil, subprocess
from pathlib import Path
from typing import Any
def ffmpeg_available()->bool:return shutil.which("ffmpeg") is not None
def probe_video(path:str|Path)->dict[str,Any]:
 ffprobe=shutil.which("ffprobe")
 if not ffprobe:raise RuntimeError("ffprobe is required to validate generated video artifacts")
 p=subprocess.run([ffprobe,"-v","error","-show_streams","-show_format","-of","json",str(path)],capture_output=True,text=True,check=True)
 data=json.loads(p.stdout); videos=[s for s in data.get("streams",[]) if s.get("codec_type")=="video"]
 if not videos:raise ValueError(f"No video stream: {path}")
 return {"duration":float(data["format"].get("duration",0)),"width":int(videos[0].get("width",0)),
  "height":int(videos[0].get("height",0)),"codec":videos[0].get("codec_name")}
def assemble_clips(clips:list[str|Path],output:str|Path,fps:int=24,audio_file:str|Path|None=None,
                   subtitles:str|Path|None=None,width:int|None=None,height:int|None=None)->Path:
 if not clips:raise ValueError("No clips supplied")
 if fps<1:raise ValueError("fps must be positive")
 if not ffmpeg_available():raise RuntimeError("FFmpeg is not installed")
 out=Path(output); out.parent.mkdir(parents=True,exist_ok=True); metadata=[probe_video(c) for c in clips]
 w=width or metadata[0]["width"]; h=height or metadata[0]["height"]
 if not w or not h:raise ValueError("Could not determine output dimensions")
 cmd=["ffmpeg","-hide_banner","-y"]
 for clip in clips:cmd += ["-i",str(Path(clip).resolve())]
 audio_index=None
 if audio_file:audio_index=len(clips); cmd += ["-i",str(Path(audio_file).resolve())]
 filters=[]; labels=[]
 for i in range(len(clips)):
  label=f"v{i}"; labels.append(f"[{label}]")
  filters.append(f"[{i}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={fps},setsar=1,format=yuv420p[{label}]")
 filters.append("".join(labels)+f"concat=n={len(clips)}:v=1:a=0[vout]")
 cmd += ["-filter_complex",";".join(filters),"-map","[vout]"]
 if audio_index is not None:cmd += ["-map",f"{audio_index}:a:0","-shortest"]
 else:cmd += ["-an"]
 cmd += ["-c:v","libx264","-pix_fmt","yuv420p","-preset","medium","-crf","18","-movflags","+faststart",str(out)]
 subprocess.run(cmd,check=True,capture_output=True,text=True)
 if not out.is_file() or out.stat().st_size==0:raise RuntimeError("FFmpeg produced an empty output")
 probe_video(out)
 if subtitles:
  # Burn subtitles in a separate pass: avoids mixing -vf with the prior -filter_complex graph.
  sub=Path(subtitles).resolve(); escaped=str(sub).replace("\\","/").replace(":","\\:").replace("'","\\'")
  temp=out.with_name(out.stem+".subtitled"+out.suffix)
  subprocess.run(["ffmpeg","-hide_banner","-y","-i",str(out),"-vf",f"subtitles='{escaped}'",
    "-c:v","libx264","-pix_fmt","yuv420p","-preset","medium","-crf","18","-c:a","copy","-movflags","+faststart",str(temp)],
    check=True,capture_output=True,text=True)
  if not temp.is_file() or temp.stat().st_size==0:raise RuntimeError("Subtitle pass produced an empty output")
  temp.replace(out); probe_video(out)
 return out

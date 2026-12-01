#!/usr/bin/env python3
"""Verify training-manifest video files without uploading or modifying them."""
from __future__ import annotations
import argparse, hashlib, json, math, shutil, subprocess
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest=hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()


def inspect_video(path: str|Path, ffprobe: str="ffprobe") -> dict[str,Any]:
    target=Path(path).expanduser()
    if not target.is_file() or target.stat().st_size<=0:
        raise ValueError("video_file_missing_or_empty")
    executable=shutil.which(ffprobe) if "/" not in ffprobe else ffprobe
    if not executable: raise RuntimeError("ffprobe_unavailable")
    proc=subprocess.run([executable,"-v","error","-show_streams","-show_format","-of","json",str(target)],
                        capture_output=True,text=True,timeout=30)
    if proc.returncode: raise ValueError("ffprobe_rejected_media: "+proc.stderr[-500:])
    try: payload=json.loads(proc.stdout)
    except json.JSONDecodeError as exc: raise ValueError("ffprobe_invalid_json") from exc
    streams=[s for s in payload.get("streams",[]) if s.get("codec_type")=="video"]
    if not streams: raise ValueError("video_stream_missing")
    stream=streams[0]
    duration=float(stream.get("duration") or payload.get("format",{}).get("duration") or 0)
    width=int(stream.get("width") or 0); height=int(stream.get("height") or 0)
    rate=stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "0/1"
    try:
        numerator,denominator=rate.split("/",1); fps=float(numerator)/float(denominator)
    except (ValueError,ZeroDivisionError): fps=0.0
    if not math.isfinite(duration) or duration<=0 or width<=0 or height<=0 or not math.isfinite(fps) or fps<=0:
        raise ValueError("invalid_video_duration_dimensions_or_fps")
    return {"video_path":str(target.resolve()),"size_bytes":target.stat().st_size,
            "sha256":sha256_file(target),"duration_seconds":duration,
            "width":width,"height":height,"fps":round(fps,4),
            "codec":stream.get("codec_name")}


def audit_manifest(manifest: str|Path, ffprobe: str="ffprobe") -> dict[str,Any]:
    source=Path(manifest); rows=[]; seen=set()
    for line_no,line in enumerate(source.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        try: row=json.loads(line)
        except json.JSONDecodeError as exc: raise ValueError(f"invalid JSON at line {line_no}") from exc
        if not isinstance(row,dict): raise ValueError(f"manifest row {line_no} is not an object")
        item={"line":line_no,"video_path":row.get("video_path"),"ok":False,"errors":[]}
        try:
            media=inspect_video(str(row.get("video_path") or ""),ffprobe)
            item.update(media); item["ok"]=True
            if media["sha256"] in seen: item["errors"].append("duplicate_file_content")
            seen.add(media["sha256"])
        except (ValueError,RuntimeError,OSError,subprocess.TimeoutExpired) as exc:
            item["errors"].append(str(exc))
        rows.append(item)
    return {"manifest":str(source.resolve()),"row_count":len(rows),
            "valid_count":sum(1 for r in rows if r["ok"] and not r["errors"]),
            "rejected_count":sum(1 for r in rows if not r["ok"] or r["errors"]),
            "results":rows}


def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("ella_media_audit.json"))
    ap.add_argument("--ffprobe",default="ffprobe")
    args=ap.parse_args()
    report=audit_manifest(args.manifest,args.ffprobe)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False,indent=2))
    if report["rejected_count"]: raise SystemExit(2)


if __name__=="__main__": main()

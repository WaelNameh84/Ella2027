#!/usr/bin/env python3
"""Machine-check generated video artifacts; visual identity/quality still needs human review."""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _fraction(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        a, b = value.split("/", 1)
        return float(a) / float(b)
    except (ValueError, ZeroDivisionError):
        return 0.0


def inspect_artifact(path: str | Path, *, expected_width: int | None = None,
                     expected_height: int | None = None, expected_fps: float | None = None,
                     expected_duration: float | None = None, duration_tolerance: float = 0.75,
                     fps_tolerance: float = 0.15, require_audio: bool = False,
                     av_start_tolerance: float = 0.10, scan_visual_artifacts: bool = False,
                     max_black_seconds: float = 0.25, max_freeze_seconds: float = 1.0,
                     ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg") -> dict[str, Any]:
    target = Path(path).expanduser()
    report: dict[str, Any] = {"path": str(target.resolve()), "passed": False, "blockers": [],
                              "warnings": [], "human_review_required": True}
    if not target.is_file() or target.stat().st_size <= 0:
        report["blockers"].append("video_file_missing_or_empty")
        return report
    probe_bin = shutil.which(ffprobe) if "/" not in ffprobe else ffprobe
    if not probe_bin:
        report["blockers"].append("ffprobe_unavailable")
        return report
    try:
        proc = subprocess.run([probe_bin, "-v", "error", "-show_streams", "-show_format",
                               "-of", "json", str(target)], capture_output=True, text=True,
                              timeout=60, check=True)
        payload = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        report["blockers"].append(f"ffprobe_failed:{type(exc).__name__}:{exc}")
        return report

    streams = payload.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video"]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if not videos:
        report["blockers"].append("video_stream_missing")
        return report
    video = videos[0]
    duration = float(video.get("duration") or payload.get("format", {}).get("duration") or 0)
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    fps = _fraction(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    vstart = float(video.get("start_time") or 0)
    astart = float(audios[0].get("start_time") or 0) if audios else None
    report["media"] = {"duration_seconds": duration, "width": width, "height": height,
                       "fps": round(fps, 4), "video_codec": video.get("codec_name"),
                       "audio_present": bool(audios), "audio_codec": audios[0].get("codec_name") if audios else None,
                       "video_start_seconds": vstart, "audio_start_seconds": astart,
                       "size_bytes": target.stat().st_size}
    if not math.isfinite(duration) or duration <= 0:
        report["blockers"].append("invalid_video_duration")
    if width <= 0 or height <= 0:
        report["blockers"].append("invalid_video_dimensions")
    if fps <= 0 or not math.isfinite(fps):
        report["blockers"].append("invalid_video_fps")
    if expected_width is not None and width != expected_width:
        report["blockers"].append(f"width_mismatch:{width}!={expected_width}")
    if expected_height is not None and height != expected_height:
        report["blockers"].append(f"height_mismatch:{height}!={expected_height}")
    if expected_fps is not None and abs(fps - expected_fps) > fps_tolerance:
        report["blockers"].append(f"fps_mismatch:{fps:.4f}!={expected_fps}")
    if expected_duration is not None and abs(duration - expected_duration) > duration_tolerance:
        report["blockers"].append(f"duration_mismatch:{duration:.3f}!={expected_duration}")
    if require_audio and not audios:
        report["blockers"].append("audio_stream_missing")
    if audios and abs(vstart - float(astart or 0)) > av_start_tolerance:
        report["blockers"].append(f"audio_video_start_offset_exceeded:{abs(vstart-float(astart or 0)):.3f}s")

    if scan_visual_artifacts:
        ffmpeg_bin = shutil.which(ffmpeg) if "/" not in ffmpeg else ffmpeg
        if not ffmpeg_bin:
            report["blockers"].append("ffmpeg_unavailable_for_visual_scan")
        else:
            for label, filt, pattern, limit in (
                ("black", "blackdetect=d=0.10:pix_th=0.10", r"black_duration:([0-9.]+)", max_black_seconds),
                ("freeze", "freezedetect=n=-50dB:d=0.50", r"freeze_duration:([0-9.]+)", max_freeze_seconds),
            ):
                try:
                    scan = subprocess.run([ffmpeg_bin, "-hide_banner", "-i", str(target), "-vf", filt,
                                           "-an", "-f", "null", "-"], capture_output=True, text=True,
                                          timeout=180)
                    if scan.returncode != 0:
                        report["blockers"].append(f"{label}_scan_failed")
                        continue
                    durations = [float(x) for x in re.findall(pattern, scan.stderr)]
                    total = sum(durations)
                    report.setdefault("visual_scan", {})[f"{label}_seconds"] = round(total, 3)
                    if total > limit:
                        report["blockers"].append(f"{label}_duration_exceeded:{total:.3f}s>{limit}s")
                except (OSError, subprocess.SubprocessError) as exc:
                    report["blockers"].append(f"{label}_scan_failed:{type(exc).__name__}")

    report["passed"] = not report["blockers"]
    report["scope_note"] = ("Automated metadata/black/freeze checks only. They do not prove cinematic quality, "
                            "correct anatomy, character identity, object interaction, speech quality or lip-sync.")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("video", type=Path)
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    ap.add_argument("--fps", type=float)
    ap.add_argument("--duration", type=float)
    ap.add_argument("--duration-tolerance", type=float, default=0.75)
    ap.add_argument("--require-audio", action="store_true")
    ap.add_argument("--scan-visual-artifacts", action="store_true")
    ap.add_argument("--output", type=Path, default=Path("ella_artifact_acceptance.json"))
    args = ap.parse_args()
    result = inspect_artifact(args.video, expected_width=args.width, expected_height=args.height,
                              expected_fps=args.fps, expected_duration=args.duration,
                              duration_tolerance=args.duration_tolerance, require_audio=args.require_audio,
                              scan_visual_artifacts=args.scan_visual_artifacts)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["passed"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()

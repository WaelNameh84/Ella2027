#!/usr/bin/env python3
"""Back up a generated Ella MP4 and its JSON report into this Git branch.

Requires ELLA_GITHUB_TOKEN (or GITHUB_TOKEN) with contents:write access.
The token is read from the environment and is never printed or written to disk.
"""
from __future__ import annotations
import argparse, os, shutil, subprocess
from pathlib import Path

REPO = Path("/kaggle/working/ella-engine-source")
BRANCH = "feature/ella-cinematic-engine-lab"

def run(args: list[str], *, env=None) -> str:
    p = subprocess.run(args, cwd=REPO, env=env, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-2500:])
    return p.stdout.strip()

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, default=Path("/kaggle/working/ella_generated/ella_video.mp4"))
    ap.add_argument("--report", type=Path, default=Path("/kaggle/working/ella_generated/ella_video.json"))
    args = ap.parse_args()

    token = os.environ.get("ELLA_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("Missing ELLA_GITHUB_TOKEN. Add a GitHub PAT as a Kaggle Secret with repo contents write access.")
    if not args.video.is_file() or args.video.stat().st_size < 10_000:
        raise SystemExit(f"Generated MP4 missing or too small: {args.video}")
    if not args.report.is_file():
        raise SystemExit(f"Generation report missing: {args.report}")
    if args.video.stat().st_size > 50 * 1024 * 1024:
        raise SystemExit("Refusing to commit a video larger than 50 MiB; use Git LFS or external object storage.")

    dest = REPO / "artifacts" / "generated"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.video, dest / "ella_video.mp4")
    shutil.copy2(args.report, dest / "ella_video.json")

    # Use a temporary authenticated push URL; never persist it in .git/config.
    remote = "https://github.com/WaelNameh84/Ella2027.git"
    auth_remote = remote.replace("https://", f"https://x-access-token:{token}@")
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    run(["git", "add", "artifacts/generated/ella_video.mp4", "artifacts/generated/ella_video.json"])
    status = run(["git", "status", "--porcelain"])
    if not status:
        print("BACKUP_ALREADY_CURRENT")
        return
    run(["git", "-c", f"remote.origin.url={auth_remote}", "commit", "-m", "Back up successful Ella generated video"])
    run(["git", "-c", f"remote.origin.url={auth_remote}", "push", "origin", f"HEAD:{BRANCH}"], env=env)
    print("GITHUB_BACKUP_OK")
    print("FILES: artifacts/generated/ella_video.mp4, artifacts/generated/ella_video.json")
    print("BRANCH:", BRANCH)

if __name__ == "__main__":
    main()

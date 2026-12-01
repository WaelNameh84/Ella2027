#!/usr/bin/env python3
"""Crash-tolerant per-shot state, checksum validation, resume and bounded retries."""
from __future__ import annotations
import hashlib, json, os, time
from pathlib import Path
from typing import Callable, Any

class ShotJobManager:
    def __init__(self, project_dir: str|Path, max_attempts: int=2,
                 sleep: Callable[[float],None]=time.sleep,
                 backoff: Callable[[int],float]|None=None):
        if max_attempts < 1: raise ValueError("max_attempts must be >= 1")
        self.root=Path(project_dir); self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/"shot_jobs.json"
        self.max_attempts=max_attempts; self.sleep=sleep
        self.backoff=backoff or (lambda attempt: min(2 ** (attempt-1), 8))
        self.state=self._load()

    def _load(self):
        if not self.path.exists(): return {"version":1,"shots":{}}
        data=json.loads(self.path.read_text(encoding="utf-8"))
        if data.get("version") != 1 or not isinstance(data.get("shots"),dict):
            raise ValueError("Invalid shot job manifest")
        for job in data["shots"].values():
            if job.get("status")=="running": job["status"]="pending"; job["recovered_after_interruption"]=True
        return data

    def _save(self):
        tmp=self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        os.replace(tmp,self.path)

    @staticmethod
    def _digest(path: Path):
        h=hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
        return h.hexdigest()

    def _valid(self, job):
        p=Path(job.get("artifact_path",""))
        return bool(p.is_file() and p.stat().st_size>0 and self._digest(p)==job.get("sha256"))

    def run_shot(self, shot_id: str, target: str|Path, generate: Callable[[Path],Any]):
        target=Path(target); job=self.state["shots"].setdefault(shot_id,{"status":"pending","attempts":0})
        if job.get("status")=="completed" and self._valid(job): return str(Path(job["artifact_path"]))
        if job.get("status")=="completed": job.update(status="pending",error="artifact_missing_or_checksum_mismatch")
        last_error=None
        while job["attempts"] < self.max_attempts:
            job.update(status="running",started_at=time.time(),error=None)
            job["attempts"]+=1; self._save()
            try:
                target.parent.mkdir(parents=True,exist_ok=True)
                result=generate(target)
                artifact=Path(result if result is not None else target)
                if not artifact.is_file() or artifact.stat().st_size==0:
                    raise RuntimeError("Backend produced no non-empty artifact")
                digest=self._digest(artifact)
                job.update(status="completed",completed_at=time.time(),artifact_path=str(artifact.resolve()),
                           size_bytes=artifact.stat().st_size,sha256=digest,error=None)
                self._save(); return str(artifact)
            except Exception as exc:
                last_error=f"{type(exc).__name__}: {exc}"
                job.update(status="failed",failed_at=time.time(),error=last_error)
                self._save()
                if job["attempts"] < self.max_attempts: self.sleep(max(0,float(self.backoff(job["attempts"]))))
        raise RuntimeError(f"Shot {shot_id} failed after {job['attempts']} attempts: {last_error}")

    def summary(self):
        counts={k:0 for k in ("pending","running","completed","failed")}
        for j in self.state["shots"].values():
            if j.get("status") in counts: counts[j["status"]]+=1
        return counts

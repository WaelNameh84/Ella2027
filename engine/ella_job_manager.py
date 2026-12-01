#!/usr/bin/env python3
"""Crash-tolerant per-shot state, checksum validation, resume and bounded retries."""
from __future__ import annotations
import hashlib, json, os, re, time
from pathlib import Path
from typing import Callable, Any

_SAFE_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")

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
            if job.get("status")=="running":
                job["status"]="pending"; job["recovered_after_interruption"]=True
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
        try: return p.is_file() and p.stat().st_size>0 and self._digest(p)==job.get("sha256")
        except OSError: return False

    def run_shot(self, shot_id: str, target: str|Path, generate: Callable[[Path],Any]):
        if not _SAFE_ID.fullmatch(shot_id or ""): raise ValueError("unsafe shot_id")
        target=Path(target)
        job=self.state["shots"].setdefault(shot_id,{"status":"pending","attempts":0})
        if job.get("status")=="completed" and self._valid(job): return str(Path(job["artifact_path"]))
        if job.get("status")=="completed": job.update(status="pending",error="artifact_missing_or_checksum_mismatch")
        attempts_this_run=0; last_error=job.get("error")
        # Retry budget applies to this invocation; a later resume can retry a previously exhausted job.
        while attempts_this_run < self.max_attempts:
            attempts_this_run+=1; job["attempts"]=int(job.get("attempts",0))+1
            attempt_path=target.with_name(f"{target.stem}.attempt-{job['attempts']}{target.suffix}")
            attempt_started_ns=time.time_ns(); job.update(status="running",started_at=time.time(),error=None,last_attempt_path=str(attempt_path))
            self._save()
            try:
                target.parent.mkdir(parents=True,exist_ok=True)
                if attempt_path.exists(): attempt_path.unlink()
                result=generate(attempt_path)
                artifact=Path(result if result is not None else attempt_path)
                if not artifact.is_file() or artifact.stat().st_size==0:
                    raise RuntimeError("Backend produced no non-empty artifact")
                if artifact.stat().st_mtime_ns < attempt_started_ns:
                    raise RuntimeError("Backend returned a stale artifact from before this attempt")
                digest=self._digest(artifact); size=artifact.stat().st_size
                target.parent.mkdir(parents=True,exist_ok=True)
                if artifact.resolve()!=target.resolve(): os.replace(artifact,target)
                job.update(status="completed",completed_at=time.time(),artifact_path=str(target.resolve()),
                           size_bytes=size,sha256=digest,error=None,last_attempt_path=None)
                self._save(); return str(target)
            except Exception as exc:
                last_error=f"{type(exc).__name__}: {exc}"
                try:
                    if attempt_path.exists(): attempt_path.unlink()
                except OSError: pass
                job.update(status="failed",failed_at=time.time(),error=last_error)
                self._save()
                if attempts_this_run < self.max_attempts:
                    self.sleep(max(0,float(self.backoff(attempts_this_run))))
        raise RuntimeError(f"Shot {shot_id} failed after {job['attempts']} total attempts: {last_error}")

    def summary(self):
        counts={k:0 for k in ("pending","running","completed","failed")}
        for j in self.state["shots"].values():
            if j.get("status") in counts: counts[j["status"]]+=1
        return counts

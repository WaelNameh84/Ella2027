#!/usr/bin/env python3
"""Local reference-image registry for recurring characters; stdlib only."""
from __future__ import annotations
from pathlib import Path
from typing import Any
import hashlib, json, re

_SAFE_ID=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")
_ALLOWED={".png",".jpg",".jpeg",".webp"}

def _validate_image_signature(path: Path) -> None:
    """Reject mislabeled/non-image files before storing them as character references."""
    with path.open("rb") as f:
        head=f.read(12)
    suffix=path.suffix.lower()
    valid = ((suffix == ".png" and head.startswith(bytes.fromhex("89504e470d0a1a0a")))
             or (suffix in (".jpg", ".jpeg") and head.startswith(bytes.fromhex("ffd8ff")))
             or (suffix == ".webp" and len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"))
    if not valid:
        raise ValueError("file extension does not match a supported PNG/JPEG/WEBP image signature")
    if path.stat().st_size < 12:
        raise ValueError("reference image file is too small")

def _sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def _inside(root: Path, candidate: Path) -> Path:
    resolved=candidate.resolve()
    try: resolved.relative_to(root.resolve())
    except ValueError: raise ValueError("reference path must stay inside the project reference directory")
    return resolved

class ReferenceRegistry:
    """Manages user-supplied reference files; never generates or uploads images."""
    def __init__(self, project_dir: str|Path):
        self.project=Path(project_dir).resolve()
        self.root=self.project/"references"
        self.root.mkdir(parents=True,exist_ok=True)
        self.index=self.root/"registry.json"

    def _load(self) -> dict[str,Any]:
        if not self.index.exists(): return {"version":1,"characters":{}}
        data=json.loads(self.index.read_text(encoding="utf-8"))
        if data.get("version")!=1 or not isinstance(data.get("characters"),dict):
            raise ValueError("invalid reference registry format")
        return data

    def register(self, character_id: str, image_path: str|Path, role: str="identity",
                 approved: bool=False, reviewer: str="") -> dict[str,Any]:
        if not _SAFE_ID.fullmatch(character_id or ""): raise ValueError("unsafe character_id")
        if role not in ("identity","front","profile","three_quarter","full_body","expression"):
            raise ValueError("unsupported reference role")
        src=Path(image_path).resolve()
        if not src.is_file(): raise FileNotFoundError(src)
        if src.suffix.lower() not in _ALLOWED: raise ValueError("reference must be PNG, JPG, JPEG, or WEBP")
        _validate_image_signature(src)
        digest=_sha256(src)
        # Store a managed copy so later source-file moves do not break a project.
        target_dir=self.root/character_id
        target_dir.mkdir(parents=True,exist_ok=True)
        target=target_dir/f"{digest[:16]}{src.suffix.lower()}"
        if not target.exists():
            target.write_bytes(src.read_bytes())
        target=_inside(self.root,target)
        rel=target.relative_to(self.project).as_posix()
        data=self._load()
        entries=data["characters"].setdefault(character_id,[])
        entry={"role":role,"path":rel,"sha256":digest,"approved":bool(approved),
               "reviewer":reviewer.strip() if approved else "",
               "file_size_bytes":target.stat().st_size}
        entries[:]=[e for e in entries if e.get("role")!=role]
        entries.append(entry)
        self.index.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        return entry

    def list_character(self, character_id: str, approved_only: bool=False) -> list[dict[str,Any]]:
        if not _SAFE_ID.fullmatch(character_id or ""): raise ValueError("unsafe character_id")
        entries=self._load()["characters"].get(character_id,[])
        return [dict(e) for e in entries if (e.get("approved") or not approved_only)]

    def validate(self) -> list[str]:
        errors=[]; data=self._load()
        for cid,entries in data["characters"].items():
            if not _SAFE_ID.fullmatch(cid): errors.append(f"unsafe_character_id:{cid}")
            seen=set()
            for e in entries:
                role=e.get("role")
                if role in seen: errors.append(f"duplicate_role:{cid}:{role}")
                seen.add(role)
                try: path=_inside(self.project,self.project/e["path"])
                except (ValueError,KeyError): errors.append(f"unsafe_path:{cid}:{role}"); continue
                try:
                    if not path.is_file(): errors.append(f"missing_file:{cid}:{role}")
                    elif _sha256(path)!=e.get("sha256"): errors.append(f"hash_mismatch:{cid}:{role}")
                except OSError: errors.append(f"unreadable_file:{cid}:{role}")
        return errors

    def approved_manifest(self, character_ids: list[str]) -> dict[str,list[dict[str,Any]]]:
        errors=self.validate()
        if errors: raise ValueError("reference registry invalid: "+", ".join(errors))
        result={}
        for cid in character_ids:
            result[cid]=self.list_character(cid,approved_only=True)
        return result

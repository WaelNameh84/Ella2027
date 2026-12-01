#!/usr/bin/env python3
"""Summarize only artifact-verified benchmark records; avoid unsupported model rankings."""
from __future__ import annotations
import argparse, json, math, statistics
from pathlib import Path
from typing import Any

UNPINNED_MARKERS=("unknown","unpinned","latest","main","master","local")


def load_records(path: str | Path) -> list[dict[str, Any]]:
    rows=[]
    for number,line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        try: row=json.loads(line)
        except json.JSONDecodeError as exc: raise ValueError(f"invalid JSONL at line {number}") from exc
        required=("backend_id","model_revision","wall_seconds","requested_seconds","peak_vram_mb","valid_video","notes")
        missing=[key for key in required if key not in row]
        if missing: raise ValueError(f"line {number} missing fields: {missing}")
        if row["valid_video"] is not True: raise ValueError(f"line {number} is not a validated video record")
        try: notes=json.loads(row["notes"]) if isinstance(row["notes"],str) else row["notes"]
        except json.JSONDecodeError as exc: raise ValueError(f"line {number} notes are not JSON") from exc
        row["_case_id"]=str(notes.get("case_id",""))
        if not row["_case_id"]: raise ValueError(f"line {number} has no case_id in notes")
        if float(row["wall_seconds"])<=0 or float(row["requested_seconds"])<=0:
            raise ValueError(f"line {number} has invalid timing")
        rows.append(row)
    if not rows: raise ValueError("benchmark ledger is empty")
    return rows


def summarize(rows: list[dict[str, Any]], minimum_common_cases: int=3) -> dict[str, Any]:
    if minimum_common_cases < 1:
        raise ValueError("minimum_common_cases must be positive")
    grouped: dict[str,list[dict[str,Any]]]={}
    for index, original in enumerate(rows, 1):
        row = dict(original)
        required = ("backend_id", "model_revision", "wall_seconds",
                    "requested_seconds", "peak_vram_mb", "valid_video", "notes")
        missing = [key for key in required if key not in row]
        if missing:
            raise ValueError(f"record {index} missing fields: {missing}")
        if row["valid_video"] is not True:
            raise ValueError(f"record {index} is not a validated video record")
        notes = row["notes"]
        if isinstance(notes, str):
            try: notes = json.loads(notes)
            except json.JSONDecodeError as exc:
                raise ValueError(f"record {index} notes are not JSON") from exc
        if not isinstance(notes, dict):
            raise ValueError(f"record {index} notes must be a JSON object")
        case_id = str(row.get("_case_id") or notes.get("case_id", "")).strip()
        if not case_id:
            raise ValueError(f"record {index} has no case_id")
        row["_case_id"] = case_id
        if not str(row["backend_id"]).strip() or not str(row["model_revision"]).strip():
            raise ValueError(f"record {index} has empty backend_id or model_revision")
        for key in ("wall_seconds", "requested_seconds"):
            try: value = float(row[key])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"record {index} has invalid {key}") from exc
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"record {index} has invalid {key}")
        if row["peak_vram_mb"] is not None:
            try: vram = float(row["peak_vram_mb"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"record {index} has invalid peak_vram_mb") from exc
            if not math.isfinite(vram) or vram < 0:
                raise ValueError(f"record {index} has invalid peak_vram_mb")
        grouped.setdefault(str(row["backend_id"]), []).append(row)
    case_sets={name:{r["_case_id"] for r in items} for name,items in grouped.items()}
    common=set.intersection(*case_sets.values()) if case_sets else set()
    duplicate_cases={}
    for name,items in grouped.items():
        ids=[r["_case_id"] for r in items]
        if len(ids)!=len(set(ids)): duplicate_cases[name]=sorted({x for x in ids if ids.count(x)>1})
    models={}
    for name,items in grouped.items():
        revisions=sorted({str(r["model_revision"]) for r in items})
        pinned=len(revisions)==1 and not any(mark in revisions[0].lower() for mark in UNPINNED_MARKERS)
        walls=[float(r["wall_seconds"]) for r in items]
        rtf=[float(r["wall_seconds"])/float(r["requested_seconds"]) for r in items]
        vrams=[float(r["peak_vram_mb"]) for r in items if r["peak_vram_mb"] is not None]
        models[name]={
            "model_revisions":revisions,"sample_count":len(items),
            "case_ids":sorted(case_sets[name]),
            "median_wall_seconds":round(statistics.median(walls),3),
            "median_realtime_factor":round(statistics.median(rtf),3),
            "median_peak_vram_mb":round(statistics.median(vrams),1) if vrams else None,
            "revision_pinned":pinned,
        }
    comparable=(len(grouped)>=2 and len(common)>=minimum_common_cases
                and not duplicate_cases and all(m["revision_pinned"] for m in models.values()))
    ranking=sorted(models,key=lambda k:models[k]["median_realtime_factor"]) if comparable else []
    return {"model_count":len(grouped),"common_case_ids":sorted(common),
            "minimum_common_cases":minimum_common_cases,"duplicate_case_ids":duplicate_cases,
            "comparable":comparable,"ranking_by_median_realtime_factor":ranking,
            "models":models,
            "warning":None if comparable else "No ranking: need at least two backends, enough shared cases, unique case records, and one pinned revision per backend."}


def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ledger",type=Path)
    ap.add_argument("--minimum-common-cases",type=int,default=3)
    args=ap.parse_args()
    if args.minimum_common_cases<1: raise SystemExit("--minimum-common-cases must be positive")
    print(json.dumps(summarize(load_records(args.ledger),args.minimum_common_cases),ensure_ascii=False,indent=2))


if __name__=="__main__": main()

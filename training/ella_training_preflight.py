#!/usr/bin/env python3
"""Strict readiness gate for Ella's reviewed video-training packs.

This validates data and split hygiene only. It never downloads weights or trains.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

PROFILE_FIELDS = {
    "character": ("caption", "character_id", "source", "license", "permission_for_training"),
    "motion": ("caption", "action", "source", "license", "permission_for_training"),
    "cinematic": ("caption", "shot_type", "lighting", "camera_motion", "source", "license", "permission_for_training"),
}

def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows=[]
    if not path.is_file():
        return rows
    for line_no,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        row=json.loads(line)
        if not isinstance(row,dict):
            raise ValueError(f"{path}:{line_no}: expected JSON object")
        rows.append(row)
    return rows

def group_key(row: dict[str, Any]) -> str:
    return str(row.get("sequence_id") or row.get("source_asset_id") or row.get("group_id") or row.get("video_path") or "")

def check_profile(pack_dir: Path, profile: str, audit: dict[str, Any],
                  minimums: dict[str,int]) -> dict[str,Any]:
    root=pack_dir/profile
    splits={name:load_jsonl(root/f"{name}.jsonl") for name in ("train","validation","test")}
    blockers=[]; warnings=[]
    fields=PROFILE_FIELDS[profile]
    group_sets={}
    row_counts={}
    for split,rows in splits.items():
        row_counts[split]=len(rows)
        groups={group_key(r) for r in rows if group_key(r)}
        group_sets[split]=groups
        if not rows: blockers.append(f"{split}_split_empty")
        if len(groups)<minimums[split]:
            blockers.append(f"{split}_independent_groups_below_minimum:{len(groups)}<{minimums[split]}")
        for idx,row in enumerate(rows,1):
            for field in fields:
                if field=="permission_for_training":
                    if row.get(field) is not True: blockers.append(f"{split}_row_{idx}_permission_missing")
                elif row.get(field) in (None,"",[]):
                    blockers.append(f"{split}_row_{idx}_missing_{field}")
            if row.get("review_status") not in ("approved","human_reviewed","verified"):
                blockers.append(f"{split}_row_{idx}_human_review_missing")
    names=("train","validation","test")
    for i,left in enumerate(names):
        for right in names[i+1:]:
            overlap=group_sets[left]&group_sets[right]
            if overlap: blockers.append(f"group_leakage:{left}:{right}:{len(overlap)}")
    if audit:
        if audit.get("rejected_count",0)!=0:
            blockers.append(f"media_audit_rejected:{audit.get('rejected_count')}")
        audit_by_path={str(Path(str(x.get("video_path",""))).resolve()):x for x in audit.get("results",[])}
        for split,rows in splits.items():
            for row in rows:
                path=str(Path(str(row.get("video_path",""))).expanduser().resolve())
                result=audit_by_path.get(path)
                if not result or not result.get("ok") or result.get("errors"):
                    blockers.append(f"{split}_media_not_verified:{Path(path).name}")
    else:
        blockers.append("media_audit_report_missing")
    if row_counts["train"]<100:
        warnings.append("small_training_set:quality_and_generalization_may_be_limited")
    return {"profile":profile,"ready_for_backend_review":not blockers,
            "training_started":False,"weights_downloaded":False,
            "row_counts":row_counts,"independent_group_counts":{k:len(v) for k,v in group_sets.items()},
            "blockers":sorted(set(blockers)),"warnings":warnings}

def run(pack_dir: Path, audit_path: Path, profiles: list[str],
        minimums: dict[str,int]) -> dict[str,Any]:
    audit=json.loads(audit_path.read_text(encoding="utf-8")) if audit_path.is_file() else {}
    results={}
    for profile in profiles:
        results[profile]=check_profile(pack_dir,profile,audit,minimums)
    return {"tool":"ella-training-preflight","version":"1.0.0",
            "pack_dir":str(pack_dir.resolve()),"media_audit":str(audit_path.resolve()),
            "all_ready_for_backend_review":all(x["ready_for_backend_review"] for x in results.values()),
            "training_started":False,"weights_downloaded":False,"profiles":results,
            "next_gate":"Select and pin an exact base checkpoint, license, architecture-specific trainer, and measured GPU memory before enabling training."}

def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack-dir",type=Path,required=True)
    ap.add_argument("--media-audit",type=Path,required=True)
    ap.add_argument("--profiles",nargs="+",choices=sorted(PROFILE_FIELDS),default=list(PROFILE_FIELDS))
    ap.add_argument("--min-train-groups",type=int,default=10)
    ap.add_argument("--min-validation-groups",type=int,default=3)
    ap.add_argument("--min-test-groups",type=int,default=3)
    ap.add_argument("--output",type=Path,default=Path("ella_training_preflight.json"))
    args=ap.parse_args()
    minimums={"train":args.min_train_groups,"validation":args.min_validation_groups,"test":args.min_test_groups}
    if any(v<1 for v in minimums.values()): raise SystemExit("Minimum independent-group counts must be >= 1")
    report=run(args.pack_dir,args.media_audit,args.profiles,minimums)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not report["all_ready_for_backend_review"]: raise SystemExit(2)

if __name__=="__main__":
    main()

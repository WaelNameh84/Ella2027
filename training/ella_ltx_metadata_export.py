#!/usr/bin/env python3
"""Export a reviewed Ella profile into LTX-Video-Trainer metadata JSON.

No media is copied, uploaded, downloaded, or transcoded. This only emits metadata
for the official LTX-Video-Trainer preprocessing stage.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

PROFILES=("character","motion","cinematic")
SPLITS=("train","validation","test")

def read_jsonl(path:Path)->list[dict[str,Any]]:
    rows=[]
    for n,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        row=json.loads(line)
        if not isinstance(row,dict): raise ValueError(f"{path}:{n}: expected object")
        rows.append(row)
    return rows

def export(pack_dir:Path, preflight_path:Path, profile:str, output_dir:Path)->dict[str,Any]:
    gate=json.loads(preflight_path.read_text(encoding="utf-8"))
    item=gate.get("profiles",{}).get(profile)
    if not item or item.get("ready_for_backend_review") is not True:
        raise ValueError("profile_not_ready_in_preflight")
    if gate.get("training_started") is not False or gate.get("weights_downloaded") is not False:
        raise ValueError("unexpected_preflight_state")
    results={}
    for split in SPLITS:
        source=pack_dir/profile/f"{split}.jsonl"
        rows=read_jsonl(source)
        exported=[]
        for i,row in enumerate(rows,1):
            video=Path(str(row.get("video_path",""))).expanduser()
            if not video.is_file() or video.stat().st_size<=0:
                raise ValueError(f"{split}_row_{i}_video_missing")
            caption=str(row.get("caption_en") or "").strip()
            if not caption:
                raise ValueError(f"{split}_row_{i}_caption_en_required")
            if row.get("permission_for_training") is not True or row.get("review_status") not in ("approved","human_reviewed","verified"):
                raise ValueError(f"{split}_row_{i}_rights_or_review_gate_failed")
            exported.append({"caption":caption,"media_path":str(video.resolve())})
        if not exported: raise ValueError(f"{split}_split_empty")
        results[split]=exported
    output_dir.mkdir(parents=True,exist_ok=True)
    for split,rows in results.items():
        (output_dir/f"{split}.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    report={"tool":"ella-ltx-metadata-export","profile":profile,
            "output_dir":str(output_dir.resolve()),
            "counts":{k:len(v) for k,v in results.items()},
            "metadata_format":"LTX-Video-Trainer dataset JSON: caption + media_path",
            "media_copied":False,"training_started":False,"weights_downloaded":False,
            "note":"Run the model-specific preprocessing stage only after the hardware/precision gate approves the selected backend."}
    (output_dir/"export_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report

def main()->None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack-dir",type=Path,required=True)
    ap.add_argument("--preflight",type=Path,required=True)
    ap.add_argument("--profile",choices=PROFILES,required=True)
    ap.add_argument("--output-dir",type=Path,required=True)
    args=ap.parse_args()
    result=export(args.pack_dir,args.preflight,args.profile,args.output_dir)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":main()

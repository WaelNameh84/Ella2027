#!/usr/bin/env python3
"""Export reviewed Ella splits into the pinned finetrainers local video-list format."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any

PROFILES=("character","motion","cinematic")
SPLITS=("train","validation","test")

def read_jsonl(path: Path) -> list[dict[str,Any]]:
    rows=[]
    for line_no,line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if not line.strip(): continue
        row=json.loads(line)
        if not isinstance(row,dict): raise ValueError(f"{path}:{line_no}: expected JSON object")
        rows.append(row)
    return rows

def export(pack_dir: Path, preflight_path: Path, profile: str, output_dir: Path,
           frames: int=49, height: int=512, width: int=768, id_token: str="ELLA") -> dict[str,Any]:
    if profile not in PROFILES: raise ValueError(f"unsupported profile: {profile}")
    if frames<9 or (frames-1)%8: raise ValueError("frames must be 8k+1 and at least 9 for LTX-Video")
    if height<32 or width<32 or height%32 or width%32:
        raise ValueError("height and width must be positive multiples of 32")
    if not id_token.strip(): raise ValueError("id_token cannot be empty")
    gate=json.loads(preflight_path.read_text(encoding="utf-8"))
    item=gate.get("profiles",{}).get(profile)
    if not item or item.get("ready_for_backend_review") is not True:
        raise ValueError("profile_not_ready_in_preflight")
    if gate.get("training_started") is not False or gate.get("weights_downloaded") is not False:
        raise ValueError("unexpected_preflight_state")

    counts={}
    for split in SPLITS:
        rows=read_jsonl(pack_dir/profile/f"{split}.jsonl")
        if not rows: raise ValueError(f"{split}_split_empty")
        videos=[]; captions=[]
        for index,row in enumerate(rows,1):
            video=Path(str(row.get("video_path") or "")).expanduser()
            if not video.is_file() or video.stat().st_size<=0:
                raise ValueError(f"{split}_row_{index}_video_missing")
            caption=" ".join(str(row.get("caption_en") or "").split())
            if not caption: raise ValueError(f"{split}_row_{index}_caption_en_required")
            if row.get("permission_for_training") is not True or row.get("review_status") not in ("approved","human_reviewed","verified"):
                raise ValueError(f"{split}_row_{index}_rights_or_review_gate_failed")
            videos.append(str(video.resolve()))
            captions.append(caption)
        split_dir=output_dir/profile/split
        split_dir.mkdir(parents=True,exist_ok=True)
        (split_dir/"prompts.txt").write_text("\n".join(captions)+"\n",encoding="utf-8")
        (split_dir/"videos.txt").write_text("\n".join(videos)+"\n",encoding="utf-8")
        counts[split]=len(rows)

    train_root=(output_dir/profile/"train").resolve()
    config={"datasets":[{"data_root":str(train_root),"dataset_type":"video","id_token":id_token,
                         "video_resolution_buckets":[[frames,height,width]],"reshape_mode":"bicubic"}]}
    config_path=output_dir/profile/"dataset_config.json"
    config_path.parent.mkdir(parents=True,exist_ok=True)
    config_path.write_text(json.dumps(config,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    report={"tool":"ella-finetrainers-dataset-export","profile":profile,
            "upstream":"huggingface/finetrainers@358b616f504359458df2c56e4696959c22e00926",
            "dataset_format":"VideoFileCaptionFileListDataset: prompts.txt + videos.txt",
            "split_counts":counts,"training_config":str(config_path.resolve()),
            "training_uses_only":"train","validation_and_test_used_for_training":False,
            "media_copied":False,"weights_downloaded":False,"training_started":False,
            "resolution_bucket":{"frames":frames,"height":height,"width":width},
            "note":"Paths are absolute and point to the reviewed original files. Keep validation/test outside the training config."}
    report_path=output_dir/profile/"export_report.json"
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report

def main() -> None:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack-dir",type=Path,required=True)
    ap.add_argument("--preflight",type=Path,required=True)
    ap.add_argument("--profile",choices=PROFILES,required=True)
    ap.add_argument("--output-dir",type=Path,required=True)
    ap.add_argument("--frames",type=int,default=49)
    ap.add_argument("--height",type=int,default=512)
    ap.add_argument("--width",type=int,default=768)
    ap.add_argument("--id-token",default="ELLA")
    args=ap.parse_args()
    result=export(args.pack_dir,args.preflight,args.profile,args.output_dir,args.frames,args.height,args.width,args.id_token)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__": main()

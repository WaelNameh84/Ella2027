#!/usr/bin/env python3
"""Download only the missing LTX components at the exact transformer revision.

The existing transformer directory is never modified. The script checks remote
component sizes and local free space before downloading, then verifies every file.
"""
import json
import shutil
import sys
import traceback
from pathlib import Path

REPO_ID = "a-r-r-o-w/LTX-Video-diffusers"
REVISION = "a63a6c341a49eff591bc4d2a8bfaef8c498c6129"
ROOT = Path("/kaggle/working/ella_ltx_transformer_only")
COMPONENT_ROOT = Path("/tmp/ella_ltx_missing_components")
REPORT = Path("/kaggle/working/ella_ltx_missing_components_download.json")
ALLOW = ["vae/**", "tokenizer/**", "text_encoder/**"]

def main():
    out = {
        "probe": "ella_download_ltx_missing_components",
        "repo_id": REPO_ID,
        "revision": REVISION,
        "network_access_requested": True,
        "download_started": False,
        "weights_downloaded": False,
        "transformer_modified": False,
    }
    try:
        from huggingface_hub import HfApi, snapshot_download
        from huggingface_hub.utils import get_token

        if not (ROOT / "transformer" / "config.json").is_file():
            raise RuntimeError("Existing local transformer config is missing; refusing to proceed.")
        transformer_index = ROOT / "transformer" / "diffusion_pytorch_model.safetensors.index.json"
        if not transformer_index.is_file():
            raise RuntimeError("Existing local transformer shard index is missing; refusing to proceed.")
        transformer_before = {
            p.name: p.stat().st_size
            for p in (ROOT / "transformer").glob("*")
            if p.is_file()
        }

        api = HfApi()
        info = api.model_info(REPO_ID, revision=REVISION, files_metadata=True)
        if info.sha != REVISION:
            raise RuntimeError(f"Hub revision mismatch: expected {REVISION}, got {info.sha}")

        selected = [
            s for s in (info.siblings or [])
            if any(s.rfilename.startswith(prefix[:-3]) for prefix in ALLOW)
        ]
        if not selected:
            raise RuntimeError("No matching VAE/tokenizer/text_encoder files found at pinned revision.")

        sizes = {}
        unknown = []
        for s in selected:
            size = getattr(s, "size", None)
            if size is None and getattr(s, "lfs", None):
                size = getattr(s.lfs, "size", None)
            if size is None:
                unknown.append(s.rfilename)
            else:
                sizes[s.rfilename] = int(size)

        known_bytes = sum(sizes.values())
        COMPONENT_ROOT.mkdir(parents=True, exist_ok=True)
        free_bytes = shutil.disk_usage(COMPONENT_ROOT).free
        # Reserve 1 GiB for filesystem/cache overhead. If remote metadata omits
        # sizes, require a conservative 21 GiB free before attempting the download.
        reserve = 1 * 1024**3
        required = known_bytes + reserve if not unknown else 21 * 1024**3
        out.update({
            "remote_file_count": len(selected),
            "remote_known_bytes": known_bytes,
            "remote_known_gib": round(known_bytes / 1024**3, 3),
            "remote_unknown_size_files": unknown,
            "free_disk_bytes_before": free_bytes,
            "free_disk_gib_before": round(free_bytes / 1024**3, 3),
            "required_free_gib_with_reserve": round(required / 1024**3, 3),
        })
        if free_bytes < required:
            raise RuntimeError(
                "Insufficient disk space; no component download was started. "
                f"Need {required / 1024**3:.2f} GiB free, have {free_bytes / 1024**3:.2f} GiB."
            )

        out["download_started"] = True
        snapshot_download(
            repo_id=REPO_ID,
            revision=REVISION,
            local_dir=str(COMPONENT_ROOT),
            allow_patterns=ALLOW,
            token=get_token(),
        )

        vae_ok = (
            (COMPONENT_ROOT / "vae" / "config.json").is_file()
            and (COMPONENT_ROOT / "vae" / "diffusion_pytorch_model.safetensors").is_file()
        )
        tokenizer_files = [
            "added_tokens.json", "special_tokens_map.json",
            "spiece.model", "tokenizer_config.json"
        ]
        tokenizer_missing = [
            name for name in tokenizer_files
            if not (COMPONENT_ROOT / "tokenizer" / name).is_file()
        ]
        te_index_path = COMPONENT_ROOT / "text_encoder" / "model.safetensors.index.json"
        te_config_ok = (COMPONENT_ROOT / "text_encoder" / "config.json").is_file()
        te_missing = []
        if te_index_path.is_file():
            te_index = json.loads(te_index_path.read_text(encoding="utf-8"))
            te_shards = sorted(set(te_index.get("weight_map", {}).values()))
            te_missing = [
                name for name in te_shards
                if not (COMPONENT_ROOT / "text_encoder" / name).is_file()
            ]
        else:
            te_shards = []

        transformer_after = {
            p.name: p.stat().st_size
            for p in (ROOT / "transformer").glob("*")
            if p.is_file()
        }
        transformer_unchanged = transformer_before == transformer_after
        out.update({
            "vae_ready": vae_ok,
            "tokenizer_ready": not tokenizer_missing,
            "tokenizer_missing_files": tokenizer_missing,
            "text_encoder_config_ready": te_config_ok,
            "text_encoder_shards_expected": len(te_shards),
            "text_encoder_shards_missing": te_missing,
            "text_encoder_ready": te_config_ok and bool(te_shards) and not te_missing,
            "transformer_unchanged": transformer_unchanged,
            "components_directory": str(COMPONENT_ROOT),
            "free_disk_gib_after": round(shutil.disk_usage(COMPONENT_ROOT).free / 1024**3, 3),
        })
        ready = vae_ok and not tokenizer_missing and out["text_encoder_ready"] and transformer_unchanged
        out["weights_downloaded"] = bool(out["download_started"] and ready)
        out["decision"] = (
            "PASS_MISSING_LTX_COMPONENTS_DOWNLOADED_AND_VERIFIED"
            if ready else "BLOCKED_COMPONENT_DOWNLOAD_OR_VERIFICATION_INCOMPLETE"
        )
        if not transformer_unchanged:
            raise RuntimeError("Transformer directory changed unexpectedly during component download.")
    except Exception as exc:
        out["decision"] = "BLOCKED_LTX_COMPONENT_DOWNLOAD"
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["traceback"] = traceback.format_exc()
    finally:
        REPORT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(out, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()

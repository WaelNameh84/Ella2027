# ============================================================
# Ella2027 — Wan2.2 TI2V-5B Turbo GGUF + Turbo LoRA (v23)
# Single Kaggle cell. Static fixes applied; Kaggle execution is still required.
# Package constraints preserve the Kaggle Torch/CUDA stack; not every dependency is exact-pinned.
# ============================================================

import os, sys, json, time, shutil, subprocess, hashlib, urllib.request, urllib.error
import importlib, collections, threading, math, traceback
from pathlib import Path

WORK = Path("/kaggle/working")
COMFY_DIR = WORK / "ComfyUI"
OUTPUT_DIR = WORK / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

LORA_PATH = WORK / "Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors"
LORA_SIZE = 332_348_584
LORA_SHA  = "0ace5244e3d1256f884662c261b017249796cf5b95f05d5ed93cc02a478967b8"
LORA_URL  = "https://huggingface.co/Kijai/WanVideo_comfy/resolve/main/LoRAs/Wan22-Turbo/Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors"

GGUF_NAME = "Wan2_2-TI2V-5B-Turbo-Q4_K_M.gguf"
GGUF_URL  = "https://huggingface.co/hum-ma/Wan2.2-TI2V-5B-Turbo-GGUF/resolve/main/Wan2_2-TI2V-5B-Turbo-Q4_K_M.gguf"
GGUF_SIZE = 3_437_927_136
GGUF_SHA  = "13b3bee8fcafd9f9a3778ed1a0ca973f4a7d152094ea305f8384b0abd7e1ad51"

VAE_NAME = "wan2.2_vae.safetensors"
VAE_URL  = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors"
VAE_API  = "https://huggingface.co/api/models/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/tree/1e4e0f0a984ebe36b4497bb03d0cd1623dd2b177/split_files/vae"
VAE_SHA  = "e40321bd36b9709991dae2530eb4ac303dd168276980d3e9bc4b6e2b75fed156"

TE_NAME = "umt5-xxl-encoder-Q4_K_M.gguf"
TE_URL  = "https://huggingface.co/city96/umt5-xxl-encoder-gguf/resolve/main/umt5-xxl-encoder-Q4_K_M.gguf"
TE_SIZE = 3_655_145_312
TE_SHA  = "17cf97a5bbbc60a646d6105b832b6f657ce904a8a1ad970e4b59df0c67584a40"

REF_IMG_URL = "https://images.unsplash.com/photo-1484406566174-9da000fda645?w=512"
REF_IMG_NAME = "deer_reference.jpg"

SHA_COMFY = "0eb821a7b6612af0fa3aaa8302739788a4bd629e"
SHA_GGUF  = "f083506720f2f049631ed6b6e937440f5579f6c7"
SHA_VHS   = "4ee72c065db22c9d96c2427954dc69e7b908444b"

BASE_PREFIX = "ella_baseline_v22"
LORA_PREFIX = "ella_with_lora_v22"

def abort(msg):
    raise RuntimeError("[ABORT] " + str(msg))

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def verified(path, size, sha=None):
    p = Path(path)
    if not p.is_file() or p.stat().st_size != size:
        return False
    return sha is None or sha256_file(p) == sha

def vram_all_gpus():
    try:
        raw = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,name,memory.free,memory.used",
             "--format=csv,noheader,nounits"], text=True
        ).strip()
        out = {}
        for line in raw.splitlines():
            idx, name, free, used = [x.strip() for x in line.split(",", 3)]
            out[int(idx)] = {"name": name, "free_mb": int(free), "used_mb": int(used)}
        return out
    except Exception as e:
        print("[VRAM READ ERROR]", e)
        return {}

print("=" * 70)
print("[1/16] GPU and disk preflight")
gpu_text = subprocess.check_output(
    ["nvidia-smi", "--query-gpu=index,name,memory.total,memory.free",
     "--format=csv,noheader"], text=True
).strip()
print(gpu_text)
if not vram_all_gpus():
    abort("No readable NVIDIA GPU.")
total, used, free = shutil.disk_usage(WORK)
print(f"Disk free initially: {free/1e9:.2f} GB")
# This is only an early safety floor for package installation and the small LoRA.
# The exact model-storage requirement is calculated later, after checking verified reuse.
if free < 4_000_000_000:
    abort(f"Need at least 4 GB for setup; found {free/1e9:.2f} GB. The later model preflight calculates the exact remaining requirement.")

print("\n[2/16] Protect existing Torch/CUDA environment")
import torch
TORCH_BEFORE = torch.__version__
CUDA_BEFORE  = torch.version.cuda
try:
    import torchvision, torchaudio
except Exception as e:
    abort(f"torchvision/torchaudio import failed: {e}")
TV_BEFORE, TA_BEFORE = torchvision.__version__, torchaudio.__version__

def pip_list():
    raw = subprocess.check_output(
        [sys.executable, "-m", "pip", "list", "--format=json"], text=True
    )
    return {x["name"].lower(): x["version"] for x in json.loads(raw)}

CRITICAL_PREFIXES = (
    "torch", "torchvision", "torchaudio", "torchsde", "xformers", "triton",
    "pytorch-triton", "cuda", "nvidia", "cupy"
)
def is_critical(name):
    n = name.lower().replace("_", "-")
    return any(n.startswith(p) for p in CRITICAL_PREFIXES)

def package_diff(before, after, label):
    added = set(after) - set(before)
    removed = set(before) - set(after)
    changed = {k for k in set(before) & set(after) if before[k] != after[k]}
    print(f"[PACKAGE DIFF {label}] added={len(added)} removed={len(removed)} changed={len(changed)}")
    if added: print("  added:", sorted(added)[:20])
    if changed: print("  changed:", {k:(before[k],after[k]) for k in sorted(changed)[:20]})
    critical = sorted(n for n in added | removed | changed if is_critical(n))
    if critical:
        abort(f"critical package mutation at {label}: {critical}")

PIP_INITIAL = pip_list()
PIP_CHECK_INITIAL = subprocess.run(
    [sys.executable, "-m", "pip", "check"], capture_output=True, text=True
).stdout.splitlines()
print(f"torch={TORCH_BEFORE} cuda={CUDA_BEFORE} tv={TV_BEFORE} ta={TA_BEFORE}")
print(f"Installed packages: {len(PIP_INITIAL)}")

print("\n[3/16] Ensure Turbo LoRA exists and is SHA256-verified")
if not verified(LORA_PATH, LORA_SIZE, LORA_SHA):
    LORA_PART = LORA_PATH.with_name(LORA_PATH.name + ".part")
    LORA_PART.unlink(missing_ok=True)
    print(f"[download] Turbo LoRA -> {LORA_PATH}")
    req = urllib.request.Request(LORA_URL, headers={"User-Agent": "Ella2027-Kaggle/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=300) as response, open(LORA_PART, "wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        got_size = LORA_PART.stat().st_size
        got_sha = sha256_file(LORA_PART)
        if got_size != LORA_SIZE or got_sha != LORA_SHA:
            LORA_PART.unlink(missing_ok=True)
            abort(f"Downloaded LoRA failed verification: size={got_size} sha256={got_sha}")
        os.replace(LORA_PART, LORA_PATH)
    except Exception:
        LORA_PART.unlink(missing_ok=True)
        raise
else:
    print("[reuse] Existing Turbo LoRA passed size+SHA256.")
if not verified(LORA_PATH, LORA_SIZE, LORA_SHA):
    abort(f"LoRA verification failed after download/reuse: {LORA_PATH}")
print("[OK] Turbo LoRA verified; safe to copy into ComfyUI.")

print("\n[4/16] Inspect LoRA tensor pairs (structural only)")
from safetensors import safe_open
down, up = collections.defaultdict(list), collections.defaultdict(list)
alpha_keys, other_keys = [], []
with safe_open(str(LORA_PATH), framework="pt", device="cpu") as sf:
    lora_keys = list(sf.keys())
    shapes = {k: tuple(sf.get_slice(k).get_shape()) for k in lora_keys}
for key in lora_keys:
    low = key.lower()
    if low.endswith((".lora_down.weight", ".lora_a.weight")):
        down[key.rsplit(".", 2)[0]].append((key, shapes[key]))
    elif low.endswith((".lora_up.weight", ".lora_b.weight")):
        up[key.rsplit(".", 2)[0]].append((key, shapes[key]))
    elif low.endswith(".alpha"):
        alpha_keys.append(key)
    else:
        other_keys.append(key)
targets = sorted(set(down) | set(up))
valid_pairs, bad_pairs = [], []
for target in targets:
    ds, us = down.get(target, []), up.get(target, [])
    if len(ds) != 1 or len(us) != 1:
        bad_pairs.append((target, "missing or duplicate down/up")); continue
    dshape, ushape = ds[0][1], us[0][1]
    if len(dshape) != 2 or len(ushape) != 2 or ushape[1] != dshape[0]:
        bad_pairs.append((target, dshape, ushape)); continue
    valid_pairs.append((target, dshape, ushape, dshape[0]))
print(f"keys={len(lora_keys)} valid_pairs={len(valid_pairs)} bad={len(bad_pairs)} alpha={len(alpha_keys)} other={len(other_keys)}")
if bad_pairs or not valid_pairs:
    abort(f"LoRA structural check failed: {bad_pairs[:5]}")
print("[OK] LoRA structural pairs valid (unique, matching shapes). This does NOT prove GGUF application.")

print("\n[5/16] Resolve exact VAE size from Hugging Face API")
def get_hf_size(api_url, filename):
    req = urllib.request.Request(api_url, headers={"User-Agent": "ella-kaggle/22"})
    with urllib.request.urlopen(req, timeout=40) as response:
        tree = json.loads(response.read())
    for item in tree:
        if item.get("path", "").endswith(filename):
            return int(item["size"])
    return None
try:
    VAE_SIZE = get_hf_size(VAE_API, VAE_NAME)
except Exception as e:
    abort(f"Could not resolve VAE size: {e}")
if not VAE_SIZE:
    abort("VAE exact size unavailable.")
print(f"[OK] VAE exact size: {VAE_SIZE:,} bytes; SHA256 pinned.")

print("\n[6/16] Install only required Python packages (exact versions from pinned commits)")
# Verified from raw.githubusercontent at the exact commits:
# ComfyUI 0eb821a7b6: comfyui-frontend-package==1.25.11, comfyui-workflow-templates==0.1.68,
#   comfyui-embedded-docs==0.2.6, torch, torchsde, torchvision, torchaudio, numpy>=1.25.0,
#   einops, transformers>=4.37.2, tokenizers>=0.13.3, sentencepiece, safetensors>=0.4.2,
#   aiohttp>=3.11.8, yarl>=1.18.0, pyyaml, Pillow, scipy, tqdm, psutil, alembic, SQLAlchemy,
#   av>=14.2.0, kornia>=0.7.1, spandrel, soundfile, pydantic~=2.0, pydantic-settings~=2.0.
# ComfyUI-GGUF f0835067: gguf>=0.13.0, sentencepiece, protobuf.
# VideoHelperSuite 4ee72c06: opencv-python, imageio-ffmpeg.
# NOT required by these commits: comfy-aimdo, comfy-kitchen, simpleeval, blake3, filelock.

PROJECT_PACKAGES = [
    "comfyui-frontend-package==1.25.11",
    "comfyui-workflow-templates==0.1.68",
    "comfyui-embedded-docs==0.2.6",
    "torchsde",
    "numpy>=1.25.0",
    "einops",
    "transformers>=4.37.2",
    "tokenizers>=0.13.3",
    "sentencepiece",
    "safetensors>=0.4.2",
    "aiohttp>=3.11.8",
    "yarl>=1.18.0",
    "pyyaml",
    "Pillow",
    "scipy",
    "tqdm",
    "psutil",
    "alembic",
    "SQLAlchemy",
    "av>=14.2.0",
    "kornia>=0.7.1",
    "spandrel",
    "soundfile",
    "pydantic~=2.0",
    "pydantic-settings~=2.0",
    "requests",
    "gguf>=0.13.0",
    "protobuf",
    "opencv-python",
    "imageio-ffmpeg",
]

# Names we care about when diagnosing pip conflicts.
PROJECT_NAMES = {
    "comfyui-frontend-package", "comfyui-workflow-templates", "comfyui-embedded-docs",
    "torchsde", "numpy", "einops", "transformers", "tokenizers", "sentencepiece",
    "safetensors", "aiohttp", "yarl", "pyyaml", "pillow", "scipy", "tqdm",
    "psutil", "alembic", "sqlalchemy", "av", "kornia", "spandrel", "soundfile",
    "pydantic", "pydantic-settings", "requests", "gguf", "protobuf",
    "opencv-python", "imageio-ffmpeg",
}

KAGGLE_PREEXISTING = (
    "bigframes", "google-colab", "dopamine-rl", "moviepy", "ydata-profiling",
    "gradio", "mkl-", "numba", "datasets", "plotnine", "imbalanced-learn",
    "libcugraph", "libraft", "rich", "pandas", "notebook", "tornado",
    "gymnasium", "ipykernel", "jupyter-server", "pyarrow", "scikit-learn",
)

CONSTRAINTS = WORK / "constraints_v22.txt"
constraint_lines = [
    f"torch=={TORCH_BEFORE}",
    f"torchvision=={TV_BEFORE}",
    f"torchaudio=={TA_BEFORE}",
]
for name, version in PIP_INITIAL.items():
    if is_critical(name):
        constraint_lines.append(f"{name}=={version}")
CONSTRAINTS.write_text("\n".join(sorted(set(constraint_lines))))
print(f"[constraints] {len(set(constraint_lines))} pins")

cmd = [sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir",
       "-c", str(CONSTRAINTS), "--no-input",
       "--upgrade-strategy", "only-if-needed"] + PROJECT_PACKAGES
r = subprocess.run(cmd, capture_output=True, text=True)
if r.returncode != 0:
    print(r.stdout[-3000:]); print(r.stderr[-3000:])
    abort("pip install of project packages failed")

# Verify imports
IMPORT_CHECKS = {
    "aiohttp": "aiohttp", "yarl": "yarl", "yaml": "pyyaml", "tqdm": "tqdm",
    "psutil": "psutil", "alembic": "alembic", "sqlalchemy": "SQLAlchemy",
    "safetensors": "safetensors", "einops": "einops", "transformers": "transformers",
    "tokenizers": "tokenizers", "sentencepiece": "sentencepiece",
    "google.protobuf": "protobuf", "scipy": "scipy", "kornia": "kornia",
    "spandrel": "spandrel", "soundfile": "soundfile", "av": "av",
    "gguf": "gguf", "cv2": "opencv-python", "imageio_ffmpeg": "imageio-ffmpeg",
    "PIL": "Pillow", "torchsde": "torchsde", "numpy": "numpy",
    "torch": "torch", "torchvision": "torchvision", "torchaudio": "torchaudio",
}
for module, pkg in IMPORT_CHECKS.items():
    try:
        importlib.import_module(module)
        print(f"  [import OK] {module}")
    except Exception as e:
        if module == "cv2":
            print(f"[warn] cv2 import failed ({e}); installing opencv-python-headless")
            subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--no-deps",
                                   "opencv-python-headless"])
            try:
                importlib.import_module("cv2")
                print("  [import OK after headless] cv2")
            except Exception as e2:
                abort(f"cv2 still fails after headless: {e2}")
        else:
            abort(f"Required module {module} (pip: {pkg}) failed to import: {e}")

# Verify torch stack unchanged
import torch as torch_after
import torchvision as tv_after
import torchaudio as ta_after
if (torch_after.__version__ != TORCH_BEFORE or torch_after.version.cuda != CUDA_BEFORE
    or tv_after.__version__ != TV_BEFORE or ta_after.__version__ != TA_BEFORE):
    abort("torch/CUDA/torchvision/torchaudio changed during install.")
print("[OK] torch stack unchanged; all required modules import.")

print("\n[7/16] Filtered pip check (project conflicts fail; Kaggle pre-existing ignored)")
def pip_check_filtered():
    r = subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True, text=True)
    after = [ln.strip() for ln in (r.stdout or "").splitlines()
             if ln.strip() and "no broken requirements found" not in ln.lower()]
    before = {ln.strip() for ln in PIP_CHECK_INITIAL
              if ln.strip() and "no broken requirements found" not in ln.lower()}
    new_conflicts = [ln for ln in after if ln not in before]
    if before:
        print(f"[pip check] {len(before)} pre-existing conflicts recorded before installation.")
    if new_conflicts:
        for ln in new_conflicts:
            print("[pip check NEW]", ln)
        abort("pip installation introduced new dependency conflicts.")
    print("[pip check] no new dependency conflicts introduced.")

pip_check_filtered()

print("\n[8/16] Ensure ffmpeg and ffprobe exist")
ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
if not ffmpeg or not ffprobe:
    subprocess.run(["apt-get", "update", "-qq"], check=True, timeout=120)
    subprocess.run(["apt-get", "install", "-y", "-qq", "ffmpeg"], check=True, timeout=240)
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
if not ffmpeg or not ffprobe:
    abort("ffmpeg/ffprobe unavailable.")
print(f"[OK] ffmpeg={ffmpeg} ffprobe={ffprobe}")

print("\n[9/16] Clone/checkout pinned ComfyUI repositories by exact SHA")
def _git(args, cwd, check=True):
    r = subprocess.run(["git"] + args, cwd=str(cwd), text=True, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed rc={r.returncode}\n{r.stderr}")
    return r

def _sha_exists(repo_path, sha):
    r = _git(["cat-file", "-e", f"{sha}^{{commit}}"], repo_path, check=False)
    return r.returncode == 0

def ensure_repo_exact_sha(path, url, sha, label, sanity_files=()):
    path = Path(path)
    if not path.exists():
        print(f"[{label}] cloning {url}")
        subprocess.check_call(["git", "clone", url, str(path)])
    if not (path / ".git").exists():
        abort(f"{label}: path exists but is not a git repository: {path}. "
              f"Move it aside manually; this cell will not delete user files.")
    # Ensure origin points to the expected upstream.
    rc = _git(["remote", "get-url", "origin"], path, check=False)
    if rc.returncode != 0:
        print(f"[{label}] adding missing origin remote")
        _git(["remote", "add", "origin", url], path)
    else:
        actual_origin = rc.stdout.strip().rstrip("/")
        expected_origin = url.rstrip("/")
        if actual_origin not in (expected_origin, expected_origin + ".git"):
            abort(f"{label}: origin mismatch: expected {expected_origin}, found {actual_origin}")
    if not _sha_exists(path, sha):
        print(f"[{label}] SHA {sha[:12]} not local; fetch attempt 1 (direct)")
        _git(["fetch", "origin", sha], path, check=False)
    if not _sha_exists(path, sha):
        print(f"[{label}] fetch attempt 2 (unshallow + tags)")
        _git(["fetch", "--unshallow"], path, check=False)
        _git(["fetch", "--all", "--tags", "--prune"], path, check=False)
    if not _sha_exists(path, sha):
        print(f"[{label}] fetch attempt 3 (all refs)")
        _git(["fetch", "origin", "+refs/heads/*:refs/remotes/origin/*"], path, check=False)
        _git(["fetch", "origin", "+refs/tags/*:refs/tags/*"], path, check=False)
    if not _sha_exists(path, sha):
        abort(f"{label}: commit {sha} not found in {url} after all fetch attempts.")
    _git(["checkout", "--detach", sha], path)
    head = _git(["rev-parse", "HEAD"], path).stdout.strip()
    if head != sha:
        abort(f"{label}: HEAD={head} != {sha}")
    for f in sanity_files:
        if not (path / f).exists():
            abort(f"{label}: sanity file missing after checkout: {f}")
    print(f"[{label}] PINNED {sha}")

ensure_repo_exact_sha(COMFY_DIR, "https://github.com/comfyanonymous/ComfyUI.git", SHA_COMFY, "ComfyUI",
                      sanity_files=("main.py",))
ensure_repo_exact_sha(COMFY_DIR/"custom_nodes"/"ComfyUI-GGUF",
                      "https://github.com/city96/ComfyUI-GGUF.git", SHA_GGUF, "ComfyUI-GGUF",
                      sanity_files=("nodes.py",))
ensure_repo_exact_sha(COMFY_DIR/"custom_nodes"/"ComfyUI-VideoHelperSuite",
                      "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git", SHA_VHS, "VideoHelperSuite",
                      sanity_files=("__init__.py", "videohelpersuite/nodes.py", "videohelpersuite/server.py", "videohelpersuite/documentation.py", "videohelpersuite/latent_preview.py"))

# PATCH: pinned ComfyUI-GGUF f0835067 returns (state_dict, arch, metadata)
# when return_arch=True, but its gguf_clip_loader unpacks only two values.
# Apply one exact, guarded compatibility fix; never silently patch changed source.
GGUF_LOADER = COMFY_DIR / "custom_nodes" / "ComfyUI-GGUF" / "loader.py"
if not GGUF_LOADER.is_file():
    abort("ComfyUI-GGUF loader.py missing; cannot apply verified return-arity fix.")
_gguf_loader_text = GGUF_LOADER.read_text(encoding="utf-8")
_gguf_old = "    sd, arch = gguf_sd_loader(path, return_arch=True, is_text_model=True)"
_gguf_new = "    sd, arch, _metadata = gguf_sd_loader(path, return_arch=True, is_text_model=True)"
if _gguf_loader_text.count(_gguf_old) == 1:
    _gguf_loader_text = _gguf_loader_text.replace(_gguf_old, _gguf_new, 1)
    GGUF_LOADER.write_text(_gguf_loader_text, encoding="utf-8")
elif _gguf_loader_text.count(_gguf_new) == 1:
    print("[OK] ComfyUI-GGUF return-arity fix already present.")
else:
    abort("ComfyUI-GGUF loader.py does not match the pinned source signature; refusing an unsafe patch.")
if _gguf_loader_text.count(_gguf_new) != 1 or _gguf_old in _gguf_loader_text:
    abort("ComfyUI-GGUF return-arity patch verification failed.")
print("[OK] ComfyUI-GGUF gguf_clip_loader now unpacks all three return values.")

MODELS = COMFY_DIR / "models"
UNET_DIR, LORA_DIR = MODELS/"unet", MODELS/"loras"
VAE_DIR, CLIP_DIR = MODELS/"vae", MODELS/"clip"
TEXT_ENCODER_DIR = MODELS/"text_encoders"
IN_DIR = COMFY_DIR / "input"
for folder in (UNET_DIR, LORA_DIR, VAE_DIR, CLIP_DIR, TEXT_ENCODER_DIR, IN_DIR):
    folder.mkdir(parents=True, exist_ok=True)
LORA_MODEL_PATH = LORA_DIR/LORA_PATH.name
if LORA_MODEL_PATH.exists():
    if not verified(LORA_MODEL_PATH, LORA_SIZE, LORA_SHA):
        abort(f"Existing ComfyUI LoRA path is present but invalid; refusing to overwrite: {LORA_MODEL_PATH}")
    print("[reuse] ComfyUI LoRA path already verified.")
else:
    try:
        os.link(LORA_PATH, LORA_MODEL_PATH)
        print("[hardlink] LoRA shared with ComfyUI without duplicating 332 MB.")
    except OSError as e:
        abort(f"Could not hardlink LoRA on the Kaggle working filesystem; refusing an unbudgeted duplicate copy: {e}")

print("\n[10/16] Aggregate disk check before downloads")
specs = [
    (UNET_DIR/GGUF_NAME, GGUF_SIZE, GGUF_SHA, GGUF_URL, "Turbo GGUF"),
    (VAE_DIR/VAE_NAME, VAE_SIZE, VAE_SHA, VAE_URL, "Wan VAE"),
    (CLIP_DIR/TE_NAME, TE_SIZE, TE_SHA, TE_URL, "UMT5 GGUF"),
]
pending = []
for path, size, sha, url, label in specs:
    if verified(path, size, sha):
        print(f"[verified reuse] {label}")
    else:
        if path.exists():
            print(f"[redownload required] {label}: failed size/SHA; old file kept until .part verified")
        pending.append((path, size, sha, url, label))

existing_pending = sum(p.stat().st_size for p, *_ in pending if p.exists())
new_downloads    = sum(size for _, size, _, _, _ in pending)
largest_part     = max((size for _, size, _, _, _ in pending), default=0)
reserve          = 3_000_000_000
_, _, free_now   = shutil.disk_usage(WORK)
# UMT5 is exposed in both ComfyUI search folders through a hardlink, not a second 3.66 GB copy.
te_alias = TEXT_ENCODER_DIR/TE_NAME
if te_alias.exists() and not verified(te_alias, TE_SIZE, TE_SHA):
    abort(f"Existing text_encoders UMT5 file is invalid; refusing to overwrite: {te_alias}")
extra_copy = 0
peak_a = existing_pending + largest_part + extra_copy
peak_b = new_downloads + extra_copy
need   = max(peak_a, peak_b) + reserve
print(f"free={free_now/1e9:.2f}GB existing={existing_pending/1e9:.2f}GB "
      f"new={new_downloads/1e9:.2f}GB largest_part={largest_part/1e9:.2f}GB "
      f"required_peak={need/1e9:.2f}GB")
if free_now < need:
    abort(f"Insufficient aggregate disk: need {need/1e9:.2f}GB, have {free_now/1e9:.2f}GB")

print("\n[11/16] Download and verify model files")
def safe_download(url, dest, size, sha, label):
    dest = Path(dest)
    if verified(dest, size, sha):
        print(f"[reuse verified] {label}")
        return "reused"
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    part.unlink(missing_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ella-kaggle/22"})
    written = 0
    try:
        with urllib.request.urlopen(request, timeout=240) as response, open(part, "wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk: break
                written += len(chunk)
                if written > size:
                    abort(f"{label} exceeded expected size")
                out.write(chunk)
        if written != size:
            abort(f"{label} size mismatch: expected {size}, got {written}")
        if sha and sha256_file(part) != sha:
            abort(f"{label} SHA256 mismatch")
        part.replace(dest)
        print(f"[download OK] {label}: {written:,} bytes")
        return "downloaded"
    except Exception:
        part.unlink(missing_ok=True)
        raise

download_report = {}
for path, size, sha, url, label in specs:
    download_report[label] = safe_download(url, path, size, sha, label)

# Expose UMT5 in both ComfyUI search folders without duplicating its 3.66 GB payload.
te_source = CLIP_DIR/TE_NAME
te_alias = TEXT_ENCODER_DIR/TE_NAME
if verified(te_source, TE_SIZE, TE_SHA) and not te_alias.exists():
    try:
        os.link(te_source, te_alias)
        print(f"[hardlink] {TE_NAME} also visible in text_encoders/ (no second payload).")
    except OSError as e:
        abort(f"Could not hardlink UMT5 into text_encoders; refusing an unbudgeted 3.66 GB copy: {e}")
elif not verified(te_alias, TE_SIZE, TE_SHA):
    abort("UMT5 text_encoders alias missing or invalid after model download.")

print("\n[12/16] Download and validate reference image (deer smoke test)")
from PIL import Image
ref_tmp = WORK / "ella_reference_v22.tmp"
request = urllib.request.Request(REF_IMG_URL, headers={"User-Agent": "ella-kaggle/22"})
with urllib.request.urlopen(request, timeout=60) as response, open(ref_tmp, "wb") as out:
    shutil.copyfileobj(response, out)
try:
    with Image.open(ref_tmp) as im:
        im.verify()
    with Image.open(ref_tmp) as im:
        rw, rh = im.size
    if rw < 64 or rh < 64:
        abort("Reference image too small")
except Exception as e:
    abort(f"Reference image invalid: {e}")
ref_path = IN_DIR / REF_IMG_NAME
ref_tmp.replace(ref_path)
print(f"[OK] reference image {rw}x{rh}. NOTE: deer image is pipeline smoke test only; not Ella identity validation.")

print("\n[13/16] Descriptive LoRA tensor-name comparison vs GGUF (not a compatibility proof)")
import gguf
reader = gguf.GGUFReader(str(UNET_DIR/GGUF_NAME))
gguf_tensor_names = {t.name for t in reader.tensors}
def normalize_lora_target(t):
    return t[len("diffusion_model."):] if t.startswith("diffusion_model.") else t
matches = sum(1 for t, *_ in valid_pairs if normalize_lora_target(t) + ".weight" in gguf_tensor_names)
match_ratio = matches / len(valid_pairs) if valid_pairs else 0.0
print(f"[INFO] heuristic tensor-name matches={matches}/{len(valid_pairs)} ({match_ratio:.1%}); descriptive only.")

print("\n[14/16] ComfyUI workflow validation and generation")
def resolve_type(spec):
    if not isinstance(spec, list) or not spec:
        return "UNKNOWN", None
    head = spec[0]
    if isinstance(head, list):
        return ("COMBO_OPTIONS", head) if head else ("COMBO_UNCHECKED", None)
    if head == "COMBO":
        if len(spec) > 1 and isinstance(spec[1], dict) and isinstance(spec[1].get("options"), list) and spec[1]["options"]:
            return "COMBO_OPTIONS", spec[1]["options"]
        return "COMBO_UNCHECKED", None
    if head in ("INT", "FLOAT", "STRING", "BOOLEAN"):
        return head, spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
    if isinstance(head, str) and head.isupper():
        return "NODE_LINK", head
    return "UNKNOWN", None

self_tests = [
    ([["euler", "heun"]], "COMBO_OPTIONS"),
    (["COMBO", {"options": ["euler"]}], "COMBO_OPTIONS"),
    (["COMBO"], "COMBO_UNCHECKED"),
    (["INT", {}], "INT"), (["FLOAT", {}], "FLOAT"),
    (["STRING", {}], "STRING"), (["BOOLEAN", {}], "BOOLEAN"),
    (["MODEL"], "NODE_LINK"), ([], "UNKNOWN"), ("x", "UNKNOWN")
]
for sample, expected in self_tests:
    actual, _ = resolve_type(sample)
    if actual != expected:
        abort(f"resolve_type self-test failed for {sample!r}: {actual} != {expected}")
print(f"[OK] resolve_type self-test: {len(self_tests)} cases")

def build_workflow(use_lora, prefix):
    wf = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": GGUF_NAME}},
        "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": TE_NAME, "type": "wan"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_NAME}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {
            "clip": ["2", 0],
            "text": "a deer standing in a forest, gentle head movement, natural blinking, soft wind, cinematic lighting, high quality"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {
            "clip": ["2", 0],
            "text": "static, blurry, distorted, deformed, extra limbs, low quality, jittery"}},
        "6": {"class_type": "LoadImage", "inputs": {"image": REF_IMG_NAME}},
        "7": {"class_type": "WanImageToVideo", "inputs": {
            "positive": ["4", 0], "negative": ["5", 0], "vae": ["3", 0],
            "start_image": ["6", 0], "width": 480, "height": 832, "length": 49, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {
            "model": None, "positive": ["7", 0], "negative": ["7", 1], "latent_image": ["7", 2],
            "seed": 42, "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "VHS_VideoCombine", "inputs": {
            "images": ["9", 0], "frame_rate": 16, "loop_count": 0,
            "filename_prefix": prefix, "format": "video/h264-mp4",
            "pingpong": False, "save_output": True}}
    }
    if use_lora:
        wf["11"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": ["1", 0], "lora_name": LORA_PATH.name, "strength_model": 0.6}}
        wf["12"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": ["11", 0], "shift": 8.0}}
    else:
        wf["12"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8.0}}
    wf["8"]["inputs"]["model"] = ["12", 0]
    return wf

comfy_log_path = WORK / "comfyui_v22.log"
proc = None
validation_report, vram_report = {}, {}
baseline_path = lora_path = None
lora_warnings = []
try:
    with open(comfy_log_path, "w") as log:
        proc = subprocess.Popen(
            [sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8188",
             "--lowvram", "--dont-print-server"],
            cwd=str(COMFY_DIR), stdout=log, stderr=subprocess.STDOUT, text=True
        )

        def wait_api(timeout=240):
            deadline = time.time() + timeout
            while time.time() < deadline:
                if proc.poll() is not None:
                    abort("ComfyUI exited during startup; inspect comfyui_v22.log.")
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5) as r:
                        json.loads(r.read())
                    return
                except Exception:
                    time.sleep(4)
            abort("ComfyUI API startup timeout.")
        wait_api()

        with urllib.request.urlopen("http://127.0.0.1:8188/object_info", timeout=40) as r:
            object_info = json.loads(r.read())

        required_nodes = [
            "UnetLoaderGGUF", "CLIPLoaderGGUF", "LoraLoaderModelOnly", "WanImageToVideo",
            "VHS_VideoCombine", "VAELoader", "ModelSamplingSD3", "KSampler",
            "VAEDecode", "CLIPTextEncode", "LoadImage"
        ]
        missing = [n for n in required_nodes if n not in object_info]
        if missing: abort(f"Missing ComfyUI nodes: {missing}")

        def get_spec(node, name):
            inp = object_info.get(node, {}).get("input", {})
            for section in ("required", "optional"):
                val = inp.get(section, {}).get(name)
                if val is not None: return val
            return None

        def get_required_inputs(node):
            spec = object_info.get(node, {}).get("input", {})
            return set(spec.get("required", {}).keys())

        def validate_workflow(wf, label):
            counts = collections.Counter()
            unchecked = []
            link_total = link_pass = 0
            link_errors = []
            for node_id, node in wf.items():
                class_name = node["class_type"]
                required = get_required_inputs(class_name)
                provided = set(node.get("inputs", {}).keys())
                missing = required - provided
                if missing:
                    abort(f"{label}: {class_name} missing required inputs: {sorted(missing)}")
                for input_name, value in node.get("inputs", {}).items():
                    spec = get_spec(class_name, input_name)
                    if spec is None:
                        abort(f"{label}: input missing from object_info: {class_name}.{input_name}")
                    kind, extra = resolve_type(spec)
                    is_link = (isinstance(value, list) and len(value) == 2
                               and isinstance(value[0], str) and type(value[1]) is int)
                    if kind == "COMBO_OPTIONS":
                        counts["COMBO"] += 1
                        if is_link or value not in extra:
                            abort(f"{label}: invalid COMBO {class_name}.{input_name}={value!r}")
                    elif kind == "COMBO_UNCHECKED":
                        unchecked.append((class_name, input_name, "COMBO options unavailable"))
                    elif kind == "INT":
                        counts["INT"] += 1
                        if is_link or type(value) is not int:
                            abort(f"{label}: invalid INT {class_name}.{input_name}")
                    elif kind == "FLOAT":
                        counts["FLOAT"] += 1
                        if is_link or type(value) not in (int, float):
                            abort(f"{label}: invalid FLOAT {class_name}.{input_name}")
                    elif kind == "STRING":
                        counts["STRING"] += 1
                        if is_link or not isinstance(value, str):
                            abort(f"{label}: invalid STRING {class_name}.{input_name}")
                    elif kind == "BOOLEAN":
                        counts["BOOLEAN"] += 1
                        if is_link or type(value) is not bool:
                            abort(f"{label}: invalid BOOLEAN {class_name}.{input_name}")
                    elif kind == "NODE_LINK":
                        counts["NODE_LINK"] += 1
                        link_total += 1
                        if not is_link:
                            link_errors.append((node_id, input_name, "link shape invalid"))
                            continue
                        src_id, src_idx = value
                        if src_id not in wf:
                            link_errors.append((node_id, input_name, f"source node {src_id} missing"))
                            continue
                        source_outputs = object_info.get(wf[src_id]["class_type"], {}).get("output", [])
                        if not isinstance(source_outputs, list) or src_idx < 0 or src_idx >= len(source_outputs):
                            link_errors.append((node_id, input_name, f"source output index {src_idx} invalid"))
                            continue
                        source_type = source_outputs[src_idx]
                        if not isinstance(source_type, str) or not isinstance(extra, str):
                            unchecked.append((class_name, input_name, "link type unresolved"))
                            continue
                        if source_type != extra and source_type != "*" and extra != "*":
                            link_errors.append((node_id, input_name, f"type mismatch {extra} <- {source_type}"))
                            continue
                        link_pass += 1
                    else:
                        unchecked.append((class_name, input_name, f"unknown type {kind}"))
            if unchecked:
                abort(f"{label}: {len(unchecked)} inputs not fully checked; examples={unchecked[:10]}")
            if link_errors:
                abort(f"{label}: link errors; examples={link_errors[:10]}")
            print(f"[{label}] names=OK value_types={dict(counts)} links={link_pass}/{link_total} OK")
            validation_report[label] = {"input_names": "OK", "value_types": dict(counts),
                                        "links_passed": link_pass, "links_total": link_total}

        base_wf = build_workflow(False, BASE_PREFIX)
        lora_wf = build_workflow(True, LORA_PREFIX)
        validate_workflow(base_wf, "baseline")
        validate_workflow(lora_wf, "with_lora")

        class VRAMMonitor:
            def __init__(self, interval=2):
                self.interval = interval
                self.stop_event = threading.Event()
                self.samples = []
                self.thread = None
            def start(self):
                self.stop_event.clear()
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            def _loop(self):
                while not self.stop_event.is_set():
                    snap = vram_all_gpus()
                    if snap: self.samples.append((time.time(), snap))
                    self.stop_event.wait(self.interval)
            def stop(self):
                self.stop_event.set()
                if self.thread: self.thread.join(timeout=self.interval + 3)
            def summary(self):
                ids = sorted({i for _, s in self.samples for i in s})
                per_gpu = {}
                for i in ids:
                    vals = [s[i] for _, s in self.samples if i in s]
                    per_gpu[i] = {
                        "name": vals[0]["name"], "samples": len(vals),
                        "min_free_mb": min(v["free_mb"] for v in vals),
                        "max_used_mb": max(v["used_mb"] for v in vals),
                        "start_free_mb": vals[0]["free_mb"],
                        "end_free_mb": vals[-1]["free_mb"]
                    }
                return {"sample_count": len(self.samples), "per_gpu": per_gpu}

        def safe_output_path(filename, subfolder, filetype):
            if filetype not in ("output", "temp"): return None
            if (not isinstance(filename, str) or not filename or
                "/" in filename or "\\" in filename or ".." in filename): return None
            if (not isinstance(subfolder, str) or ".." in subfolder or
                subfolder.startswith(("/", "\\")) or "\\" in subfolder): return None
            base = (COMFY_DIR / filetype).resolve()
            candidate = (base / subfolder / filename).resolve()
            try: candidate.relative_to(base)
            except ValueError: return None
            return candidate

        def unique_destination(filename):
            cand = OUTPUT_DIR / filename
            if not cand.exists(): return cand
            stem, suffix = cand.stem, cand.suffix
            i = 1
            while True:
                alt = OUTPUT_DIR / f"{stem}__{i}{suffix}"
                if not alt.exists(): return alt
                i += 1

        def submit_and_check_immediately(workflow, prefix):
            payload = json.dumps({"prompt": workflow}).encode()
            request = urllib.request.Request(
                "http://127.0.0.1:8188/prompt", data=payload,
                headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=40) as response:
                    response_data = json.loads(response.read())
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")
                abort(f"{prefix}: ComfyUI rejected /prompt HTTP {e.code}. Body:\n{body[:2000]}")
            if "node_errors" in response_data and response_data["node_errors"]:
                abort(f"{prefix}: /prompt returned node_errors:\n"
                      f"{json.dumps(response_data['node_errors'], indent=2)[:3000]}")
            if "error" in response_data and response_data["error"]:
                abort(f"{prefix}: /prompt returned error:\n"
                      f"{json.dumps(response_data['error'], indent=2)[:3000]}")
            prompt_id = response_data.get("prompt_id")
            if not prompt_id:
                abort(f"{prefix}: no prompt_id in /prompt response: {response_data}")
            return prompt_id

        def run_prompt(workflow, prefix, timeout=1200):
            print(f"\n[GENERATE] {prefix}")
            monitor = VRAMMonitor(2)
            pre = vram_all_gpus()
            print("[VRAM pre-submit]", pre)
            monitor.start()
            entry = None
            timed_out = False
            prompt_id = None
            try:
                prompt_id = submit_and_check_immediately(workflow, prefix)
                print(f"[{prefix}] prompt_id={prompt_id}")
                deadline = time.time() + timeout
                while time.time() < deadline:
                    time.sleep(5)
                    try:
                        with urllib.request.urlopen(
                            f"http://127.0.0.1:8188/history/{prompt_id}", timeout=12
                        ) as response:
                            history = json.loads(response.read())
                        if prompt_id in history:
                            entry = history[prompt_id]
                            status = entry.get("status", {})
                            if status.get("completed", False):
                                print(f"[{prefix}] status.completed=True"); break
                            if status.get("status_str") in ("error", "cancelled"):
                                abort(f"{prefix}: generation status {status}")
                    except urllib.error.HTTPError:
                        raise
                    except RuntimeError:
                        raise
                    except Exception as poll_error:
                        print(f"[{prefix}] transient history poll error: {poll_error}")
                        continue
                else:
                    timed_out = True
            finally:
                monitor.stop()
            post = vram_all_gpus()
            vram = {"pre_submit": pre, "during": monitor.summary(), "post_complete": post}
            print(f"[VRAM {prefix}]", vram)
            vram_report[prefix] = vram
            if timed_out or entry is None:
                abort(f"{prefix}: timeout or missing history")
            if not entry.get("status", {}).get("completed", False):
                abort(f"{prefix}: history did not confirm completed=True")

            candidates = []
            for output in entry.get("outputs", {}).values():
                for key in ("gifs", "videos", "images", "filenames"):
                    for item in output.get(key, []) or []:
                        if isinstance(item, dict) and str(item.get("filename", "")).lower().endswith(".mp4"):
                            candidates.append(item)
                        elif isinstance(item, str) and item.lower().endswith(".mp4"):
                            candidates.append({"filename": item, "subfolder": "", "type": "output"})
            final_path = None
            for item in candidates:
                source = safe_output_path(item.get("filename"), item.get("subfolder", "") or "",
                                          item.get("type", "output") or "output")
                if source is None:
                    print("[reject unsafe output]", item); continue
                if source.is_file():
                    final_path = unique_destination(source.name)
                    shutil.move(str(source), str(final_path))
                    print(f"[moved final] {final_path} ({final_path.stat().st_size:,} bytes)")
                    break
            if final_path is None:
                abort(f"{prefix}: no MP4 output found on disk")
            return final_path

        baseline_path = run_prompt(base_wf, BASE_PREFIX)
        lora_path = run_prompt(lora_wf, LORA_PREFIX)

finally:
    if proc is not None:
        proc.terminate()
        try: proc.wait(timeout=12)
        except Exception: proc.kill()

lora_warnings = []
if comfy_log_path.exists():
    try:
        log_text = comfy_log_path.read_text(errors="replace")
        for ln in log_text.splitlines():
            low = ln.lower()
            if "lora key not loaded" in low or ("lora" in low and "not loaded" in low):
                lora_warnings.append(ln)
    except Exception as e:
        print("[warn] failed to read comfyui log:", e)

print(f"\n[LoRA diagnostics] 'lora key not loaded' lines: {len(lora_warnings)}")
for ln in lora_warnings[:20]:
    print("  ", ln)
if not lora_warnings:
    print("  NOTE: absence of warnings is NOT proof that diff_b/diff were applied.")

print("\n[15/16] Verify final MP4s: ffprobe + full FFmpeg decode + visual check")

def probe_video(path):
    raw = subprocess.check_output(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=codec_name,width,height,r_frame_rate,avg_frame_rate,nb_read_frames",
         "-show_entries", "format=duration", "-count_frames", "-of", "json", str(path)],
        text=True)
    data = json.loads(raw)
    streams = data.get("streams", [])
    if not streams: return None
    s = streams[0]
    def parse_rate(v):
        if not v or v == "0/0": return None
        a, b = v.split("/"); return float(a)/float(b) if float(b) else None
    frames = s.get("nb_read_frames")
    return {"codec": s.get("codec_name"), "width": s.get("width"), "height": s.get("height"),
            "r_fps": parse_rate(s.get("r_frame_rate")),
            "avg_fps": parse_rate(s.get("avg_frame_rate")),
            "frames": int(frames) if frames and frames != "N/A" else None,
            "duration": float(data.get("format", {}).get("duration", 0))}

def full_decode(path):
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-xerror", "-i", str(path),
         "-map", "0:v:0", "-f", "null", "-"],
        capture_output=True, text=True, timeout=300)
    stderr = (r.stderr or "").strip()
    if r.returncode != 0:
        return False, f"ffmpeg rc={r.returncode}: {stderr[:1200]}"
    if stderr:
        return False, f"ffmpeg stderr: {stderr[:1200]}"
    return True, "full decode clean"

def extract_frames(path, out_dir, n_frames=8):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    info = probe_video(path)
    if not info or not info["frames"] or not info["duration"]:
        return []
    duration = info["duration"]
    timestamps = [duration * (i + 0.5) / n_frames for i in range(n_frames)]
    paths = []
    for idx, ts in enumerate(timestamps):
        out_path = out_dir / f"frame_{idx:04d}_{ts:.2f}s.png"
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-v", "error",
             "-ss", f"{ts:.3f}", "-i", str(path),
             "-frames:v", "1", "-y", str(out_path)],
            capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            print(f"[frame extract failed] index={idx} rc={result.returncode} "
                  f"stderr={(result.stderr or '')[:500]}")
            continue
        if out_path.is_file() and out_path.stat().st_size > 0:
            try:
                with Image.open(out_path) as frame:
                    frame.verify()
                paths.append(out_path)
            except Exception as frame_error:
                print(f"[invalid extracted frame] {out_path}: {frame_error}")
    if len(paths) != n_frames:
        print(f"[frame validation] expected {n_frames}, extracted {len(paths)}")
        return []
    return paths

def analyze_frames(frame_paths):
    import numpy as np
    from PIL import Image
    if not frame_paths:
        return {"ok": False, "reason": "no frames extracted"}
    arrs = []
    for p in frame_paths:
        with Image.open(p) as im:
            arrs.append(np.asarray(im.convert("RGB"), dtype=np.float32))
    stack = np.stack(arrs)
    per_frame_mean = stack.reshape(len(arrs), -1).mean(axis=1)
    per_frame_std = stack.reshape(len(arrs), -1).std(axis=1)
    mean_brightness = float(per_frame_mean.mean())
    std_brightness = float(per_frame_std.mean())
    diffs = [float(np.abs(arrs[i] - arrs[i-1]).mean()) for i in range(1, len(arrs))]
    avg_diff = float(np.mean(diffs)) if diffs else 0.0
    max_diff = float(np.max(diffs)) if diffs else 0.0
    real_motion_count = sum(1 for d in diffs if d > 0.2)
    min_frame_mean = float(per_frame_mean.min())
    black_frame = min_frame_mean < 3.0
    too_dark = mean_brightness < 8.0
    too_flat = std_brightness < 4.0
    too_static = avg_diff < 0.2 and max_diff < 0.5
    ok = not (black_frame or too_dark or too_flat or too_static)
    return {
        "ok": ok,
        "mean_brightness": round(mean_brightness, 2),
        "std_brightness": round(std_brightness, 2),
        "min_frame_mean": round(min_frame_mean, 2),
        "per_frame_mean_range": [round(float(per_frame_mean.min()), 2), round(float(per_frame_mean.max()), 2)],
        "per_frame_std_range": [round(float(per_frame_std.min()), 2), round(float(per_frame_std.max()), 2)],
        "avg_frame_diff": round(avg_diff, 3),
        "max_frame_diff": round(max_diff, 3),
        "real_motion_transitions": real_motion_count,
        "black_frame": black_frame,
        "too_dark": too_dark,
        "too_flat": too_flat,
        "too_static": too_static,
        "reason": None if ok else "failed visual sanity check",
    }

def verify_mp4(path, frames_dir):
    path = Path(path)
    if not path.is_file(): return {"ok": False, "reason": "missing output"}
    root = OUTPUT_DIR.resolve(); real = path.resolve()
    try: real.relative_to(root)
    except ValueError: return {"ok": False, "reason": "outside outputs"}
    if real.stat().st_size < 50_000: return {"ok": False, "reason": "too small"}
    try:
        info = probe_video(real)
        if not info: return {"ok": False, "reason": "no video stream"}
        decode_ok, decode_reason = full_decode(real)
        frames = extract_frames(real, frames_dir, n_frames=8)
        visual = analyze_frames(frames)
        checks = {
            "codec_h264": info["codec"] == "h264",
            "dimensions": info["width"] == 480 and info["height"] == 832,
            "frame_count": info["frames"] == 49,
            "r_fps": info["r_fps"] is not None and abs(info["r_fps"] - 16) < 0.5,
            "avg_fps": info["avg_fps"] is not None and abs(info["avg_fps"] - 16) < 0.5,
            "duration": abs(info["duration"] - 49/16) < 0.4,
            "full_decode": decode_ok,
            "visual_ok": visual["ok"],
        }
        return {"ok": all(checks.values()), "path": str(real), "bytes": real.stat().st_size,
                "probe": info, "checks": checks, "decode_detail": decode_reason,
                "visual": visual, "frames": [str(p) for p in frames]}
    except Exception as e:
        return {"ok": False, "reason": f"verify exception: {e}"}

baseline_check = verify_mp4(baseline_path, OUTPUT_DIR / "frames_baseline")
lora_check = verify_mp4(lora_path, OUTPUT_DIR / "frames_with_lora")
print("BASELINE:", json.dumps(baseline_check, ensure_ascii=False, indent=2))
print("WITH LORA:", json.dumps(lora_check, ensure_ascii=False, indent=2))
if not baseline_check.get("ok") or not lora_check.get("ok"):
    abort("At least one final MP4 failed ffprobe/full-decode/visual validation")

print("\n[16/16] Final evidence report")
print("GPU:", gpu_text)
print("Pinned commits:", {"ComfyUI": SHA_COMFY, "ComfyUI-GGUF": SHA_GGUF, "VideoHelperSuite": SHA_VHS})
print("Download/reuse report:", download_report)
print("Workflow validation:", json.dumps(validation_report, ensure_ascii=False))
print("VRAM per-GPU:", json.dumps(vram_report, ensure_ascii=False))
print("MP4 verification:", json.dumps({"baseline": baseline_check, "with_lora": lora_check}, ensure_ascii=False))
print("LoRA warnings 'lora key not loaded':", len(lora_warnings))
print("LoRA: size+SHA verified; structural down/up pairs validated.")
print(f"LoRA-vs-GGUF name heuristic: {matches}/{len(valid_pairs)} ({match_ratio:.1%}); descriptive only.")
print("PROVEN (programmatic): env protected; all required modules import; workflow names/types/links validated;")
print("  /prompt response checked for node_errors; both prompts completed=True; both final MP4s passed")
print("  ffprobe + fail-closed FFmpeg full decode + visual sanity check.")
print("PARTIALLY VERIFIED: LoraLoaderModelOnly with UnetLoaderGGUF uses GGUFModelPatcher;")
print("  README calls LoRA loading experimental. This cell does not prove every patch/diff_b")
print("  in this specific file is applied to this specific GGUF at runtime.")
print("NOT PROVEN: visual motion quality; Ella identity consistency; optimality of LoRA strength 0.6;")
print("  VAE SHA256 checked against pinned repository revision.")
print("Reference image is a deer: pipeline smoke test only, not Ella identity validation.")
print("Kaggle execution: this cell has NOT been executed by the assistant.")
print("\n[SMOKE TEST COMPLETE] Both test MP4s passed the checks above. This is not a production-readiness or Ella-identity certification.")

print("\n[WORKER] Starting the persistent Wan2.2 Kaggle worker for Ella2027")
WAN22_WORKER_SOURCE = (
    "https://raw.githubusercontent.com/WaelNameh84/Ella2027/"
    "4b2bf00cc5430a3932b5677758bfabc230035ded/training/ella_wan22_kaggle_worker.py"
)
worker_headers = {"User-Agent": "Ella2027-Kaggle-Worker/1.0"}
github_token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
if github_token:
    worker_headers["Authorization"] = f"Bearer {github_token}"
worker_request = urllib.request.Request(WAN22_WORKER_SOURCE, headers=worker_headers)
with urllib.request.urlopen(worker_request, timeout=45) as response:
    wan22_worker_code = response.read().decode("utf-8")
worker_namespace = {"__name__": "ella_wan22_kaggle_worker"}
exec(compile(wan22_worker_code, "ella_wan22_kaggle_worker.py", "exec"), worker_namespace)
worker_namespace["main"]()

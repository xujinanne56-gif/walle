"""Fetch only pinned LiveKit multilingual CPU resources with public HTTPS and hash verification."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1] / ".runtime/livekit/hf/hub/models--livekit--turn-detector"
REVISION = "v0.4.1-intl"
COMMIT = "87e35fcb1e60a569bea70346191c4886ea92e281"
MODEL = "livekit/turn-detector"
ASSETS = ("onnx/model_q8.onnx", "languages.json", "tokenizer_config.json",
          "config.json", "added_tokens.json", "merges.txt", "vocab.json",
          "special_tokens_map.json", "tokenizer.json", "LICENSE", "README.md")


def get(url, timeout, limit, out=None):
    args = ["curl", "-q", "--fail", "--silent", "--location", "--proto", "=https",
            "--max-time", str(timeout), "--connect-timeout", "15", "--max-filesize", str(limit)]
    if out:
        args += ["--continue-at", "-", "--output", str(out)]
    proc = subprocess.run([*args, url], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if proc.returncode:
        raise RuntimeError(f"HTTP transport curl exit {proc.returncode}")
    return proc.stdout


def fetch(*, metadata_only=False):
    info = json.loads(get(f"https://huggingface.co/api/models/{MODEL}/revision/{REVISION}?blobs=true",
                          20, 2_000_000))
    if info["sha"] != COMMIT:
        raise RuntimeError("revision changed")
    files = {item["rfilename"]: item for item in info["siblings"]}
    if sum(files[name]["size"] for name in ASSETS) > 420_000_000:
        raise RuntimeError("unexpected download size")
    def fetch_one(name):
        meta = files[name]
        target = ROOT / "snapshots" / COMMIT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(target.suffix + ".part")
        source = target if target.is_file() else partial
        print("checking", name, meta["size"], flush=True)
        if not target.is_file() and (not partial.exists() or partial.stat().st_size < meta["size"]):
            get(f"https://huggingface.co/{MODEL}/resolve/{COMMIT}/{name}", 1800,
                meta["size"], partial)
        if source.stat().st_size != meta["size"]:
            raise RuntimeError("size mismatch")
        with source.open("rb") as handle:
            if "lfs" in meta:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
                expected = meta["lfs"]["sha256"]
            else:
                digest = hashlib.sha1(f'blob {meta["size"]}\0'.encode() + handle.read()).hexdigest()
                expected = meta["blobId"]
        if digest != expected:
            raise RuntimeError("digest mismatch")
        if source != target:
            os.replace(source, target)
        print("verified", name, digest, flush=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch_one, ASSETS[1:] if metadata_only else ASSETS))
    if metadata_only:
        return
    refs = ROOT / "refs"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / REVISION).write_text(COMMIT)


if __name__ == "__main__":
    try:
        ROOT.mkdir(parents=True, exist_ok=True)
        with (ROOT / ".download.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            fetch(metadata_only="--metadata-only" in sys.argv)
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
        sys.exit(1)

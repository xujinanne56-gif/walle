"""Check both frozen environments without installing anything or accessing a package index."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gateway.status import run_probe


def verify(deep):
    uv = Path.home() / ".local/bin/uv"
    cache = ROOT / ".runtime"
    (cache / "tmp").mkdir(parents=True, exist_ok=True)
    env = {"HOME": str(cache), "TMPDIR": str(cache / "tmp"), "UV_CACHE_DIR": str(cache / "uv-cache"),
           "PATH": "/usr/bin:/bin", "UV_PYTHON_DOWNLOADS": "never", "UV_OFFLINE": "1"}
    outcomes = {}
    for name in ("livekit", "pipecat"):
        folder = ROOT / "stacks" / name
        python = folder / ".venv/bin/python"
        for part, args in [
            ("lock", ["lock", "--project", str(folder), "--check", "--no-config", "--python", str(python)]),
            ("dependencies", ["pip", "check", "--python", str(python)]),
        ]:
            ok = uv.is_file() and python.is_file() and subprocess.run(
                [uv, *args], env=env, cwd=ROOT, capture_output=True, timeout=60,
            ).returncode == 0
            outcomes[f"{name}.{part}"] = "ok" if ok else "failed"
    if deep:
        for name in ("vad", "livekit", "livekit_turn", "pipecat", "pipecat_turn"):
            outcomes[name] = run_probe(name)
    return outcomes


if __name__ == "__main__":
    parser = ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--verify", action="store_true")
    result = verify(parser.parse_args().verify)
    print(json.dumps(result, indent=2))
    sys.exit(int(any(value != "ok" for value in result.values())))

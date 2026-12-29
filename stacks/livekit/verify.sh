#!/bin/sh
# Run from any directory. Bind all cache writes to this project.
set -eu
cd "$(dirname "$0")/../.."
export TMPDIR="$PWD/.runtime/livekit/tmp" XDG_CACHE_HOME="$PWD/.runtime/livekit/cache"
export HF_HOME="$PWD/.runtime/livekit/hf" UV_CACHE_DIR="$PWD/.runtime/uv-cache"
export UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$HF_HOME" "$UV_CACHE_DIR"
uv="$HOME/.local/bin/uv"
python="$PWD/stacks/livekit/.venv/bin/python"
"$uv" sync --project stacks/livekit --python "$HOME/.local/bin/python3.11" --frozen --no-config --no-build
"$uv" pip check --no-config --python "$python"
"$python" -B probes/livekit_rtc.py
"$python" -B probes/livekit_mini.py
"$python" -B probes/livekit_imports.py
"$HOME/.local/bin/python3.11" -B tests/test_livekit_imports.py

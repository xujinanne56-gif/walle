"""Report only public runtime metadata. No environment dump or credential access."""
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]


def inspect():
    uv = Path.home() / ".local/bin/uv"
    return {
        "platform": platform.system(), "macos": platform.mac_ver()[0],
        "architecture": platform.machine(), "python": platform.python_version(),
        "abi": sysconfig.get_config_var("SOABI"), "executable": str(Path(sys.executable).resolve()),
        "free_gib": round(shutil.disk_usage(ROOT).free / (1024 ** 3), 2),
        "uv": subprocess.check_output([uv, "--version"], text=True).strip() if uv.is_file() else None,
        "go_in_path": bool(shutil.which("go")), "server_in_path": bool(shutil.which("livekit-server")),
        "environments": {key: (ROOT / key / ".venv/bin/python").exists() for key in
                         ("stacks/livekit", "stacks/pipecat", "probes/cpu")},
    }


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))

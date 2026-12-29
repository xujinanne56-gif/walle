"""Start the current stack A gateway; replace only a verified legacy project listener."""

import argparse
import json
import subprocess
import sys
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gateway.auth import issue_code


def state():
    http = HTTPConnection("127.0.0.1", 8791, timeout=3)
    try:
        http.request("GET", "/api/status")
        response = http.getresponse()
        info = json.loads(response.read())
        if not response.getheader("Server", "").startswith("WalleGateway/"):
            raise SystemExit("8791 非本工程网关，未做修改")
        return info
    except ConnectionRefusedError:
        return None
    finally:
        http.close()


def launch(*args):
    return subprocess.run([sys.executable, "-B", *args], cwd=ROOT).returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--slot", choices=["A", "B"], default="A")
    parser.add_argument("--restart", action="store_true")
    args = parser.parse_args()
    if args.slot == "B":
        sys.exit("LiveKit 本机 Server 及房间适配未接入")
    info = state()
    if info and (not info.get("pairing_required") or args.restart):
        if launch("ops/stop.py"):
            sys.exit("旧网关未退出。请在本机终端直接运行本命令。")
        info = None
    if info is None:
        preview = ROOT / ".runtime/preview.port"
        if preview.exists() and (ROOT / "logs/preview.pid").exists():
            port = preview.read_text().strip()
            if port.isdigit() and port != "8791":
                launch("ops/stop.py", port)
        if launch("ops/start.py"):
            sys.exit("本机网关未能启动")
    print("http://127.0.0.1:8791/")
    if sys.stdout.isatty():
        print("本机配对码（两分钟内有效，仅一次）", issue_code())

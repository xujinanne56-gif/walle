"""Start one detached local gateway and check that the child owns the new listener."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
if port in {8788, 5001, 8768, 8790, 5000, 7000}:
    sys.exit("保留端口，未启动")
sys.path.insert(0, str(root))
from ops.environment import load

logs = root / "logs"
logs.mkdir(exist_ok=True)
env = load(os.environ.copy())
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    port = sock.getsockname()[1]
url = f"http://127.0.0.1:{port}/"
label = "gateway" if port == 8791 else "preview"
with (logs / (label + ".log")).open("ab") as log:
    child = subprocess.Popen(
        [sys.executable, "-B", "-u", "-m", "gateway.server", "--port", str(port)],
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=log,
        start_new_session=True,
        env=env,
    )
for _ in range(50):
    time.sleep(0.1)
    if child.poll() is not None:
        sys.exit("启动失败，请检查 logs/gateway.log")
    try:
        with urlopen(url + "api/status", timeout=1) as response:
            if (
                response.status == 200
                and json.load(response).get("pairing_required")
                and child.poll() is None
            ):
                (logs / (label + ".pid")).write_text(f"{child.pid}\n")
                if label == "preview":
                    (root / ".runtime/preview.port").write_text(str(port))
                print(f"{url} PID {child.pid}")
                break
    except OSError:
        continue
else:
    child.terminate()
    sys.exit("状态接口未就绪")

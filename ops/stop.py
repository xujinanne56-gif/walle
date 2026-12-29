"""Stop only the recorded gateway, after checking both listener and working directory."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
pid = int(
    (root / ("logs/gateway.pid" if port == 8791 else "logs/preview.pid")).read_text().strip()
)
if port in {8788, 5001, 8768, 8790, 5000, 7000} or pid < 2:
    sys.exit("Refusing an invalid PID or reserved port")


def matches(*args):
    result = subprocess.run(
        ["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), *args, "-Fcn"],
        stdout=subprocess.PIPE,
        text=True,
    )
    return set(result.stdout.splitlines())


cwd = matches("-d", "cwd")
listener = matches("-iTCP:" + str(port), "-sTCP:LISTEN")
if (
    f"n{root}" not in cwd
    or f"n127.0.0.1:{port}" not in listener
    or not any(item.lower().startswith("cpython") for item in listener)
):
    sys.exit("PID、工程目录或监听端口不匹配，未停止任何进程")
try:
    os.kill(pid, signal.SIGTERM)
except PermissionError:
    sys.exit("当前执行环境不允许停止后台网关，服务继续运行")
for _ in range(50):
    if not matches("-iTCP:" + str(port), "-sTCP:LISTEN"):
        print("已停止本工程网关", pid)
        break
    time.sleep(0.1)
else:
    sys.exit("未确认网关停止")

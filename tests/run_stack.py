"""Explicit contract and manual entry points, never promote an unobserved result."""

import argparse
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--slot", choices=["A", "B"], required=True)
parser.add_argument("--suite", choices=["contract"])
parser.add_argument("--live", action="store_true")
parser.add_argument("--manual", action="store_true")
opts = parser.parse_args()
if opts.slot != "A":
    sys.exit("阻塞：本机 LiveKit Server 与房间未就绪")
if opts.live and opts.manual and not opts.suite:
    print((root / "tests/manual/desktop.md").read_text())
    sys.exit("待测：需要三轮真麦克风与外放确认，自动命令不签收")
if opts.live or opts.manual or not opts.suite:
    parser.error("use --suite contract or --live --manual")
sys.exit(
    subprocess.call(
        [
            sys.executable,
            "-B",
            "-m",
            "unittest",
            "tests.test_adapter_contract",
            "tests.test_playout",
            "tests.test_signaling",
            "tests.test_page",
            "tests.test_stack_transport",
            "tests.test_session_edges",
        ],
        cwd=root,
    )
)

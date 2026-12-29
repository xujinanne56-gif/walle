"""Offer a one-use code only on the operator's interactive terminal."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gateway.auth import issue_code

if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.exit("请直接在本机终端运行，不要重定向配对码。")
    print("瓦力本机配对码（两分钟内有效，仅一次）", issue_code())

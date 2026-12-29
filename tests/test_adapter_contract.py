"""Run browser adapter contracts offline. No real media devices, ICE or cloud calls."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PipecatAdapterContract(unittest.TestCase):
    def test_offline_adapter_lifecycle(self):
        subprocess.run(["node", "--test", "tests/adapter.cjs"], cwd=ROOT, check=True, timeout=20)

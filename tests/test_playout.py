"""Offline Web Audio graph and playback accounting. Real speaker tests remain manual."""

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PlayoutContract(unittest.TestCase):
    def test_render_graph_and_receipts(self):
        result = subprocess.run(
            ["node", "tests/playout.cjs"], cwd=ROOT, capture_output=True, text=True, timeout=20
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK", result.stdout)

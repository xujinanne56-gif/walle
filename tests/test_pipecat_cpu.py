"""Tests are intentionally separate from generic gateway tests."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("pipecat"), "requires isolated Pipecat environment")
class PipecatCPU(unittest.TestCase):
    def test_two_cpu_models(self):
        script = Path(__file__).resolve().parents[1] / "probes/pipecat_cpu.py"
        result = json.loads(subprocess.check_output([sys.executable, "-B", str(script)], timeout=180))
        for name in ("silero", "smart_turn"):
            self.assertTrue(result[name])
            model = result["models"][name]
            self.assertEqual(model["providers"], ["CPUExecutionProvider"])
            self.assertEqual(len(model["sha256"]), 64)
            scores = [s["probability"] for s in model["tests"]]
            self.assertEqual(len(set(scores)), 2)
            self.assertTrue(all(0 <= p <= 1 for p in scores))

"""FC-01.1. Run inside stacks/pipecat/.venv, never mix agent dependencies."""
import importlib.util
import unittest
from pathlib import Path


@unittest.skipUnless(importlib.util.find_spec("pipecat"), "requires isolated Pipecat environment")
class PipecatRuntimeTest(unittest.TestCase):
    def test_imports_and_cpu(self):
        import runpy
        probe = runpy.run_path(str(Path(__file__).resolve().parents[1] / "probes/pipecat_check.py"))
        result = probe["probe"]()
        self.assertTrue(result["webrtc"])
        self.assertTrue(result["pipeline"])
        self.assertIn("CPUExecutionProvider", result["providers"])

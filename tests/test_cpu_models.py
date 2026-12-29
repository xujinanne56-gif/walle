"""Check the real VAD with the same isolated interpreter used by the gateway."""
import json
from pathlib import Path
from runpy import run_path
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CPU = ROOT / "probes/cpu"


class CPUModels(unittest.TestCase):
    def test_silero_cpu(self):
        result = subprocess.run(
            [CPU / ".venv/bin/python", "-I", CPU / "probe.py"],
            check=True, text=True, capture_output=True, timeout=12,
        )
        self.assertEqual(len(result.stdout.splitlines()), 1)
        data = json.loads(result.stdout)
        self.assertIs(data["ok"], True)
        self.assertEqual(data["provider"], "CPUExecutionProvider")
        self.assertEqual(data["sample_rate"], 16000)
        self.assertEqual(data["frame_samples"], 512)
        self.assertEqual(len(data["sha256"]), 64)
        scores = data["scores"]
        self.assertEqual(len(scores), 2)
        self.assertTrue(all(0 <= s <= 1 for s in scores))
        self.assertNotAlmostEqual(*scores, places=6)
        self.assertGreater(data["inference_ms"], 0)
        self.assertGreater(data["peak_rss_bytes"], 0)

    def test_wrong_weights_fail_before_inference(self):
        probe = run_path(str(CPU / "probe.py"))["probe"]
        with patch.object(Path, "read_bytes", return_value=b"bad weights"):
            with self.assertRaisesRegex(ValueError, "checksum"):
                probe()

    def test_no_python_network_required(self):
        driver = """
import runpy, sys
def reject_network(event, args):
    if event.startswith("socket."):
        raise RuntimeError("network disabled during test")
sys.addaudithook(reject_network)
runpy.run_path(sys.argv[1], run_name="__main__")
"""
        completed = subprocess.run(
            [CPU / ".venv/bin/python", "-I", "-c", driver, CPU / "probe.py"],
            capture_output=True, check=True, text=True, timeout=12,
        )
        self.assertIs(json.loads(completed.stdout)["ok"], True)


if __name__ == "__main__":
    unittest.main()

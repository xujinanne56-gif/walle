import json
import unittest
from pathlib import Path

from shared.providers.bailian import MODELS, VOICE


class Baseline(unittest.TestCase):
    def test_order(self):
        b = json.loads(Path("ops/baseline.json").read_text())
        self.assertEqual(b["slots"], {"A": "pipecat", "B": "livekit"})
        self.assertEqual(b["models"], {k: v[1] for k, v in MODELS.items()})
        self.assertEqual(b["voice"], VOICE)
        self.assertEqual(b["pcm_hz"], [16000, 24000])
        self.assertEqual(b["preset"], "companion")
        self.assertFalse(b["cloud_server"])
        self.assertTrue(
            all(
                row["code"] == "OK"
                for row in json.loads(
                    Path("tests/fixtures/redacted_events/cascade.json").read_text()
                )["results"].values()
            )
        )
        for stack, version in b["versions"].items():
            self.assertIn(
                'version = "' + version + '"', Path("stacks", stack, "uv.lock").read_text()
            )

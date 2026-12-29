"""No external ICE server, microphone, audio device or live credentials needed."""
import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LocalMediaTest(unittest.TestCase):
    def test_rejects_non_loopback_candidates(self):
        from probes.local_media import check_candidates

        prefix = "a=candidate:1 1 udp 2130706431 "
        suffix = " 12345 typ host\r\n"
        ok = prefix + "127.0.0.1" + suffix
        self.assertEqual(check_candidates(ok), 1)
        for invalid in ["", ok + prefix + "192.0.2.1" + suffix,
                        ok.replace("host", "srflx"), ok.replace("127.0.0.1", "host.local")]:
            with self.subTest(sdp=invalid):
                with self.assertRaises(ValueError):
                    check_candidates(invalid)

    def test_pipecat_data_and_audio(self):
        proc = subprocess.run(
            [ROOT / "stacks/pipecat/.venv/bin/python", "-B", ROOT / "probes/local_media.py",
             "--stack", "pipecat"], capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout)
        report = json.loads(proc.stdout)
        for key in ("ok", "loopback_only", "data_ack", "closed"):
            self.assertIs(report[key], True)
        self.assertGreaterEqual(report["pipeline_frames"], 3)
        self.assertGreaterEqual(report["received_frames"], 3)
        self.assertGreater(report["offer_candidates"], 0)
        self.assertGreater(report["answer_candidates"], 0)
        self.assertIn(report["ice"], ("connected", "completed"))


if __name__ == "__main__":
    unittest.main()

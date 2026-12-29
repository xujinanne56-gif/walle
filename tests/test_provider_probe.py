import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gateway.status import snapshot
from probes.bailian import report_row
from shared.providers import bailian as b


class ProviderProbe(unittest.TestCase):
    def test_missing_precedes_network(self):
        with self.assertRaisesRegex(b.ProviderError, "CONFIG_MISSING"):
            b.settings({})
        self.assertIn("DASHSCOPE_BASE_URL", b.missing_config({}))

    def test_no_external_host(self):
        fake = dict.fromkeys(b.MANDATORY, "dummy")
        fake["DASHSCOPE_BASE_URL"] = "https://example.invalid/compatible-mode/v1"
        with self.assertRaisesRegex(b.ProviderError, "BAD_CONFIG"):
            b.settings(fake)

    def test_failure_closed(self):
        self.assertNotIn("sensitive", json.dumps(report_row("llm", Exception("sensitive"))))
        self.assertEqual(report_row("asr", TimeoutError())["code"], "TIMEOUT")

    def test_status_whitelist(self):
        with TemporaryDirectory() as folder, patch.object(b, "missing_config", return_value=[]):
            p = Path(folder) / "last.json"
            with patch.object(b, "RESULT", p):
                self.assertEqual(snapshot()["components"]["tts"]["status"], "未接通")
                p.write_text(
                    json.dumps(
                        dict(
                            checked_at=__import__("time").time(),
                            results={
                                "asr": report_row("asr"),
                                "tts": report_row("tts", b.ProviderError("AUTH")),
                                "llm": {"model": "sensitive", "code": "sensitive"},
                            },
                        )
                    )
                )
                got = snapshot()["components"]
                self.assertEqual(got["asr"]["status"], "已接通")
                self.assertIn("鉴权", got["tts"]["reason"])
                self.assertNotIn("sensitive", json.dumps(got))
                with patch.object(b, "missing_config", return_value=["DASHSCOPE_API_KEY"]):
                    self.assertEqual(snapshot()["components"]["asr"]["status"], "未配置")

    def test_protocol(self):
        self.assertIsNone(b.asr_update(False)["session"]["turn_detection"])
        self.assertFalse(b.chat_body([])["enable_thinking"])
        self.assertEqual(b.tts_start("test")["payload"]["parameters"]["sample_rate"], 24000)

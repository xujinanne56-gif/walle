"""Offline invariants of the FC-03 peer driver. No network and no credentials."""

import json
import unittest

from shared.protocol import Envelope
from tests.peer_check import Evidence, options


class PeerEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.events = Envelope("test-peer")
        self.check = Evidence("test-peer")

    def push(self, event, turn=1, **payload):
        packet = self.events.send(event, turn, payload)
        self.check.receive(json.dumps(packet))

    def test_default_is_silent(self):
        self.assertFalse(options([]).live)
        self.assertTrue(options(["--live"]).live)

    def test_control_contract_and_ack_correlation(self):
        for muted in (True, False):
            msg = self.check.mic(muted)
            self.events.receive(msg)
            self.assertIs(msg["payload"]["muted"], muted)
            self.assertFalse(self.check.acked)
            self.push("control.ack", 0, request_id="different")
            self.assertFalse(self.check.acked)
            self.push("control.ack", 0, request_id=msg["payload"]["request_id"], muted=muted)
            self.assertTrue(self.check.acked)

    def test_stale_and_duplicate_packets_fail_closed(self):
        raw = json.dumps(self.events.send("session.ready", 0, {}))
        with self.assertRaises(ValueError):
            self.check.receive(raw.replace("test-peer", "old"))
        self.check.receive(raw)
        with self.assertRaises(ValueError):
            self.check.receive(raw)

    def test_subtitles_do_not_constitute_audio_evidence(self):
        self.push("asr.final", text="窗台上有三盆花。")
        self.push("assistant.delta", text="不允许写入报告的文本")
        self.push("playback.segment", output_id="private-id", segment_id=1)
        self.assertFalse(self.check.voice_received)
        self.check.audio_frames = 4
        self.assertTrue(self.check.voice_received)
        report = json.dumps(self.check.counts, ensure_ascii=False)
        for forbidden in ("private-id", "窗台", "文本", "test-peer"):
            self.assertNotIn(forbidden, report)

    def test_unknown_event_never_becomes_report_key(self):
        packet = self.events.send("state.changed", 0, {})
        packet["type"] = "raw data"
        with self.assertRaises(ValueError):
            self.check.receive(json.dumps(packet))
        self.assertEqual(dict(self.check.counts), {})

"""FC-02.1: channel validation independent of both SDKs."""

import unittest

from shared.protocol import Envelope


def incoming(kind="mic.set", payload=None, **fields):
    if payload is None:
        payload = {"request_id": "req-1", "muted": True}
    packet = dict(
        v=1, session_id="session-1", type=kind, seq=1, turn_id=0, ts_ms=1, payload=payload
    )
    packet.update(fields)
    return packet


ACK = dict(
    output_id="voice-1", segment_id=1, played_samples_24k=2400, alignment="segment", complete=True
)


class TestProtocol(unittest.TestCase):
    def setUp(self):
        self.channel = Envelope("session-1")

    def test_sequences_are_independent(self):
        event = self.channel.send("session.ready", 0, {"framework": "pipecat"})
        self.assertEqual(set(event), set(incoming()))
        self.assertEqual((event["v"], event["session_id"], event["seq"]), (1, "session-1", 1))
        first = incoming()
        self.assertIs(self.channel.receive(first), first)
        self.assertEqual(self.channel.send("state.changed", 1, {"state": "thinking"})["seq"], 2)
        self.channel.receive(incoming(seq=2))

    def test_replay_gaps_and_clock(self):
        self.channel.receive(incoming(ts_ms=4))
        for packet in [incoming(), incoming(seq=3, ts_ms=7), incoming(seq=2, ts_ms=3)]:
            with self.assertRaises(ValueError):
                self.channel.receive(packet)
        self.channel.receive(incoming(seq=2, ts_ms=4))

    def test_invalid_envelope_never_advances_sequence(self):
        for fields in [
            dict(session_id="old"),
            dict(v=True),
            dict(v=2),
            dict(extra=1),
            dict(type="asr.final"),
            dict(type=[]),
            dict(seq=True),
            dict(seq=0),
            dict(turn_id=-1),
            dict(ts_ms=1.3),
            dict(ts_ms=2**53),
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.channel.receive(incoming(**fields))
        for field in incoming():
            packet = incoming()
            del packet[field]
            with self.assertRaises(ValueError):
                self.channel.receive(packet)
        for bad in [None, [], {}, "hello", incoming(payload=[])]:
            with self.assertRaises(ValueError):
                self.channel.receive(bad)
        self.channel.receive(incoming())

    def test_controls(self):
        cases = [
            ("mic.set", {"muted": False}),
            ("policy.set", {"preset": "companion"}),
            ("policy.set", {"preset": "fast_qa"}),
            ("history.clear", {}),
            ("interrupt.request", {"output_id": ""}),
            ("interrupt.request", {"output_id": "voice-1", "last_playback_ack": ACK}),
            ("interrupt.request", {"output_id": "voice-1", "last_playback_ack": None}),
            ("state.sync", {"last_event_seq": 1, "history_revision": 12}),
            ("playback.blocked", {"reason": "autoplay"}),
        ]
        for seq, (kind, body) in enumerate(cases, 1):
            with self.assertRaises(ValueError):
                self.channel.receive(incoming(kind, body, seq=seq))
            self.channel.receive(
                incoming(kind, dict(body, request_id=f"req_{seq}"), seq=seq, turn_id=1)
            )

    def test_invalid_payload(self):
        cases = [
            ("mic.set", {"muted": 1}),
            ("mic.set", {"muted": False, "unknown": True}),
            ("policy.set", {"preset": "other"}),
            ("policy.set", {"preset": []}),
            ("state.sync", {"last_event_seq": 1, "history_revision": -1}),
            ("history.clear", {"request_id": "spaces not allowed"}),
            ("interrupt.request", {"output_id": "other", "last_playback_ack": ACK}),
            (
                "interrupt.request",
                {"output_id": "voice-1", "last_playback_ack": {"complete": True}},
            ),
            ("playback.blocked", {"reason": "x" * 20000}),
        ]
        for kind, body in cases:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.channel.receive(incoming(kind, {"request_id": "id", **body}, turn_id=1))

    def test_ack(self):
        with self.assertRaises(ValueError):
            self.channel.receive(incoming("playback.ack", ACK))
        for fields in [
            dict(output_id=""),
            dict(segment_id=0),
            dict(played_samples_24k=-1),
            dict(played_samples_24k=True),
            dict(complete=1),
            dict(alignment="unknown"),
            dict(alignment="estimate"),
            dict(text="forbidden"),
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.channel.receive(incoming("playback.ack", dict(ACK, **fields), turn_id=2))
        self.channel.receive(incoming("playback.ack", ACK, turn_id=2))
        partial = dict(ACK, complete=False, alignment="unknown", played_samples_24k=0)
        self.channel.receive(incoming("playback.ack", partial, turn_id=2, seq=2))

    def test_outgoing_whitelist_size_and_json(self):
        for args in [
            ("bad", 0, {}),
            ("mic.set", 0, {}),
            ("metrics", True, {}),
            ("metrics", 0, {"n": float("nan")}),
            ("assistant.delta", 1, {"text": "中" * 9000}),
        ]:
            with self.assertRaises(ValueError):
                self.channel.send(*args)
        self.assertEqual(self.channel.send("session.closed", 0, {})["seq"], 1)

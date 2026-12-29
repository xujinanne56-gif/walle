"""Ordered v1 data channel. Use one Envelope per connection on its owning event loop.

The transport checks identity and lease first. This layer checks the wire contract;
the turn owner checks cancellation, request-id idempotence and playback bounds.
"""

import json
import re
import time

MAX_BYTES = 16 * 1024
FIELDS = {"v", "type", "session_id", "turn_id", "seq", "ts_ms", "payload"}
EVENTS = frozenset(
    """
    session.ready session.closed control.ack error state.snapshot
    speech.start speech.hold turn.end state.changed asr.partial asr.final
    assistant.delta assistant.done playback.segment playback.stop turn.interrupted
    motion tool.status metrics
""".split()
)


def _number(n):
    return type(n) is int and 0 <= n < 2**53


def _identifier(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value))


def _require(ok):
    if not ok:
        raise ValueError("INVALID_ENVELOPE")


def _bounded(packet):
    try:
        data = json.dumps(packet, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        _require(len(data.encode()) <= MAX_BYTES)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("INVALID_ENVELOPE") from None


def validate_ack(payload):
    """Validate shape only. Never use this instead of the history ledger."""
    _require(
        isinstance(payload, dict)
        and payload.keys()
        == {"output_id", "segment_id", "played_samples_24k", "alignment", "complete"}
    )
    _require(_identifier(payload["output_id"]))
    _require(_number(payload["segment_id"]) and payload["segment_id"] > 0)
    _require(_number(payload["played_samples_24k"]))
    _require(payload["alignment"] in ("segment", "unknown") and type(payload["complete"]) is bool)
    if payload["complete"]:
        _require(payload["alignment"] == "segment" and payload["played_samples_24k"] > 0)


def _control(kind, turn, payload):
    if kind == "playback.ack":
        _require(turn > 0)
        validate_ack(payload)
        return
    _require(_identifier(payload.get("request_id")))
    keys = payload.keys() - {"request_id"}
    if kind == "mic.set":
        _require(keys == {"muted"} and type(payload["muted"]) is bool)
    elif kind == "policy.set":
        _require(keys == {"preset"} and payload["preset"] in ("companion", "fast_qa"))
    elif kind == "history.clear":
        _require(not keys)
    elif kind == "state.sync":
        _require(
            keys == {"last_event_seq", "history_revision"}
            and all(_number(payload[k]) for k in keys)
        )
    elif kind == "interrupt.request":
        _require(keys in ({"output_id"}, {"output_id", "last_playback_ack"}))
        _require(payload["output_id"] == "" or _identifier(payload["output_id"]))
        ack = payload.get("last_playback_ack")
        if ack is not None:
            validate_ack(ack)
            _require(turn > 0 and ack["output_id"] == payload["output_id"])
    elif kind == "playback.blocked":
        _require(keys in ({"reason"}, {"reason", "output_id"}))
        _require(isinstance(payload["reason"], str) and 1 <= len(payload["reason"]) <= 128)
        _require("output_id" not in keys or _identifier(payload["output_id"]))
    else:
        raise ValueError("UNKNOWN_CONTROL")


class Envelope:
    def __init__(self, sid: str):
        _require(_identifier(sid))
        self.sid = sid
        self.sent = self.received = self._last_ms = 0
        self._start = time.monotonic_ns()

    def send(self, kind: str, turn: int, payload: dict) -> dict:
        _require(
            isinstance(kind, str)
            and kind in EVENTS
            and _number(turn)
            and isinstance(payload, dict)
        )
        packet = dict(
            v=1,
            type=kind,
            session_id=self.sid,
            turn_id=turn,
            seq=self.sent + 1,
            ts_ms=(time.monotonic_ns() - self._start) // 1_000_000,
            payload=payload,
        )
        _bounded(packet)
        self.sent += 1
        return packet

    def receive(self, data: dict) -> dict:
        _require(isinstance(data, dict) and data.keys() == FIELDS)
        _require(_number(data["v"]) and data["v"] == 1 and data["session_id"] == self.sid)
        _require(isinstance(data["type"], str) and isinstance(data["payload"], dict))
        _require(_number(data["seq"]) and data["seq"] == self.received + 1)
        _require(
            _number(data["ts_ms"]) and data["ts_ms"] >= self._last_ms and _number(data["turn_id"])
        )
        _bounded(data)
        _control(data["type"], data["turn_id"], data["payload"])
        self.received, self._last_ms = data["seq"], data["ts_ms"]
        return data

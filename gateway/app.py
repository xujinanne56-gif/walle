"""Authenticated v1 control plane. The status endpoint is read-only and loopback only."""

import re
import time

from shared.protocol import validate_ack

from .auth import Auth
from .leases import Fault, Leases
from .pipecat_signaling import offer
from .status import STACKS, preflight, snapshot
from .worker_link import ADAPTERS

ADAPTERS["pipecat"] = offer

ERRORS = {
    "FORBIDDEN": "会话或请求来源无效",
    "PAIR_REQUIRED": "请在本机终端获取一次性配对码",
    "INVALID_REQUEST": "会话参数无效",
    "NOT_FOUND": "接口不存在",
    "LIMIT": "尝试过多，请稍后再试",
    "BUSY": "另一个页面正在通话或清理中",
    "EXPIRED": "会话或交接已过期，请重新开始",
    "REPLAY": "该请求已结束，请重新连接",
    "WORKER_FAILED": "语音进程启动或通信失败，请重新连接",
    "NOT_READY": "所选框架尚未接入",
    "BAD_OFFER": "仅支持本机音频和有序数据通道",
}


def need(ok):
    if not ok:
        raise Fault(422, "INVALID_REQUEST")


def ident(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value)


class App:
    def __init__(self):
        self.auth = Auth()
        self.pool = Leases(guard=True)

    def dispatch(self, path, headers, body=None):
        if path == "pair" and body is not None:
            need(
                body.keys() == {"code"}
                and isinstance(body["code"], str)
                and re.fullmatch("[0-9]{8}", body["code"])
            )
            token, csrf = self.auth.pair(body["code"])
            return 200, {"csrf_token": csrf}, token
        owner, csrf = self.auth.check(headers, body is not None)
        if path == "capabilities" and body is None:
            return 200, dict(snapshot(), csrf_token=csrf)
        if body is not None and not path.endswith("/offer"):
            need(ident(body.get("request_id")))
        if path == "sessions" and body is not None:
            need(body.keys() - {"handoff_id"} == {"framework", "preset", "muted", "request_id"})
            name = body["framework"]
            need(
                isinstance(name, str)
                and name in STACKS
                and body["preset"] in ("fast_qa", "companion")
                and type(body["muted"]) is bool
                and ("handoff_id" not in body or ident(body["handoff_id"]))
            )
            check = preflight(name, body["request_id"])
            if check["blockers"] or name not in ADAPTERS:
                return 503, check
            s = self.pool.create(owner, body)
            return 201, dict(
                session_id=s.sid,
                lease_expiry=int(time.time() + s.until - time.monotonic()),
                protocol_version=1,
                transport=name,
                history_revision=s.history.revision,
            )
        match = re.fullmatch(
            r"sessions/([a-f0-9]{32})/(close|heartbeat|offer|livekit-token|status)", path
        )
        if not match:
            raise Fault(404, "NOT_FOUND")
        sid, action = match.groups()
        if action == "status" and body is None:
            return 200, self.pool.status(owner, sid)
        need(body is not None)
        if action == "close":
            need(
                body.keys() - {"last_playback_ack"} == {"reason", "request_id"}
                and body["reason"] in ("switch", "end", "background", "error")
            )
            ack = body.get("last_playback_ack")
            if ack is not None:
                need(
                    isinstance(ack, dict)
                    and ack.keys() == {"turn_id", "payload"}
                    and type(ack["turn_id"]) is int
                )
                validate_ack(ack["payload"])
            result = self.pool.close(owner, sid, body["reason"], ack)
            return (200 if result["closed"] else 202), result
        if action == "heartbeat":
            need(
                body.keys() == {"request_id", "last_event_seq"}
                and type(body["last_event_seq"]) is int
                and body["last_event_seq"] >= 0
            )
            until = self.pool.heartbeat(owner, sid, body["request_id"])
            return 200, {"lease_expiry": int(time.time() + until - time.monotonic())}
        s = self.pool.get(owner, sid)
        if action == "offer" and s.options["framework"] == "pipecat":
            need(
                body.keys() == {"type", "sdp"}
                and body["type"] == "offer"
                and isinstance(body["sdp"], str)
            )
            return 200, ADAPTERS["pipecat"](self.pool, s, body)
        raise Fault(503, "NOT_READY")

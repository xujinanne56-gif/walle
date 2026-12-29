"""A lease exists from reservation until the owning child has actually exited."""

import fcntl
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from shared.history import History


class Fault(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


@dataclass
class Lease:
    owner: str
    options: dict
    until: float
    guard: object
    history: History
    sid: str = field(default_factory=lambda: secrets.token_hex(16))
    state: str = "opening"
    reason: str = ""
    worker: object = None
    mutex: object = field(default_factory=threading.RLock)
    beats: dict = field(default_factory=dict)


class Leases:
    def __init__(self, clock=time.monotonic, *, guard=False):
        self.clock, self.guard = clock, guard
        self.lock = threading.RLock()
        self.current = None
        self.closed = {}
        self.handoffs = {}
        self.used = {}

    def _guard(self):
        if not self.guard:
            return None
        path = Path(__file__).resolve().parents[1] / ".runtime/voice.lock"
        path.parent.mkdir(exist_ok=True)
        fd = path.open("a")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fd.close()
            raise Fault(409, "BUSY")
        return fd

    def create(self, owner, options):
        with self.lock:
            now = self.clock()
            active = self.current
            key = (owner, options["request_id"])
            if active:
                if (
                    active.owner == owner
                    and active.options == options
                    and active.until > now
                    and active.state != "closing"
                ):
                    return active
                raise Fault(409, "BUSY")
            if key in self.used:
                raise Fault(409, "REPLAY")
            token = options.get("handoff_id")
            history = History()
            if token:
                found = self.handoffs.get(token)
                if not found or found[0] != owner or now >= found[1]:
                    raise Fault(410, "EXPIRED")
                history = History(found[2], found[3])
            guard = self._guard()
            if token:
                self.handoffs.pop(token)
            self.used[key] = now + 3600
            self.current = Lease(owner, options, now + 15, guard, history)
            return self.current

    def get(self, owner, sid, *, closing=False):
        with self.lock:
            s = self.current
            if not s or s.sid != sid or s.owner != owner:
                raise Fault(403, "FORBIDDEN")
            if not closing and (s.until <= self.clock() or s.state == "closing"):
                raise Fault(410, "EXPIRED")
            return s

    def heartbeat(self, owner, sid, request_id=None):
        with self.lock:
            s = self.get(owner, sid)
            if request_id and request_id in s.beats:
                return s.beats[request_id]
            s.until = self.clock() + 15
            if s.worker:
                s.worker.send({"op": "renew", "until": s.until})
            if request_id:
                s.beats[request_id] = s.until
                if len(s.beats) > 1024:
                    s.beats.pop(next(iter(s.beats)))
            return s.until

    def status(self, owner, sid):
        with self.lock:
            record = self.closed.get(sid)
            if record and record[0] == owner and record[1] > self.clock():
                return record[2]
            return {"state": self.get(owner, sid, closing=True).state, "closed": False}

    def close(self, owner, sid, reason, ack=None):
        with self.lock:
            previous = self.closed.get(sid)
            if previous and previous[0] == owner and previous[1] > self.clock():
                return previous[2]
            s = self.get(owner, sid, closing=True)
            if s.state != "closing":
                s.reason = reason if s.until > self.clock() else "timeout"
                s.state = "closing"
                if ack:
                    with s.mutex:
                        s.history.ack(ack.get("turn_id"), ack.get("payload") or {})
            if s.worker and not s.worker.stop():
                return {"closed": False, "state": "closing"}
            with s.mutex:
                result = {
                    "closed": True,
                    "state": "closed",
                    "history_revision": s.history.revision,
                }
                now = self.clock()
                if s.reason == "switch":
                    token = secrets.token_urlsafe(24)
                    self.handoffs[token] = (
                        owner,
                        now + 60,
                        list(s.history.messages),
                        s.history.revision,
                    )
                    result.update(handoff_id=token, expires_at=int(time.time()) + 60)
                s.history.clear()
            self.closed[sid] = (owner, now + 60, result)
            if s.guard:
                s.guard.close()
            self.current = None
            return result

    def reap(self):
        with self.lock:
            now = self.clock()
            for table in (self.handoffs, self.closed, self.used):
                for k, v in list(table.items()):
                    if (v if table is self.used else v[1]) <= now:
                        del table[k]
            s = self.current
            if s and (
                s.until <= now or s.state == "closing" or (s.worker and not s.worker.alive())
            ):
                self.close(s.owner, s.sid, "timeout")

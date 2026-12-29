"""Authorize one audio-only SDP exchange, never expose worker listeners."""

from .leases import Fault
from .worker_link import Worker


def local_offer(sdp):
    lines = sdp.splitlines()
    if (
        not lines
        or lines[0] != "v=0"
        or [x.split()[0] for x in lines if x.startswith("m=")] != ["m=audio", "m=application"]
    ):
        raise Fault(422, "BAD_OFFER")
    safe = []
    found = False
    for line in lines:
        if line.startswith("a=candidate:"):
            p = line.split()
            if len(p) < 8 or p[6:8] != ["typ", "host"]:
                raise Fault(422, "BAD_OFFER")
            if p[2].lower() != "udp":
                continue
            # A browser may hide its local interface behind mDNS. Never resolve
            # untrusted hostnames or send ICE checks to an arbitrary address.
            if p[4] != "127.0.0.1":
                continue
            found = True
        if line == "a=end-of-candidates" and not found:
            # Permit ICE peer-reflexive discovery from the browser itself.
            continue
        safe.append(line)
    return "\r\n".join(safe) + "\r\n"


def offer(pool, s, body):
    sdp = local_offer(body["sdp"])
    with pool.lock:
        pool.get(s.owner, s.sid)
        if s.state != "opening" or s.worker:
            raise Fault(409, "REPLAY")
        s.worker = worker = Worker(s, "stacks.pipecat.server")
        worker.send(
            dict(
                op="offer",
                sid=s.sid,
                until=s.until,
                preset=s.options["preset"],
                muted=s.options["muted"],
                revision=s.history.revision,
                sdp=sdp,
            )
        )
    if not worker.ready.wait(60) or not worker.answer:
        pool.close(s.owner, s.sid, "error")
        raise Fault(503, "WORKER_FAILED")
    pool.get(s.owner, s.sid)
    return worker.answer

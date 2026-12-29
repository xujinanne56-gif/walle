"""FC-03 loopback peer, no microphone, speaker or playback acknowledgements.

Default: silent track and only loopback network access. --live spends Beijing
API quota on one non-private seed utterance and the worker's reply. All media
and message payloads stay in memory. This does not test a human conversation.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from fractions import Fraction
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from gateway import auth, status
from gateway.server import Gateway, Handler
from probes.local_media import HOST, ROOT, check_candidates, restrict_network
from shared.protocol import EVENTS, FIELDS, MAX_BYTES


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mdns", action="store_true", help="withhold literal IPs in the client SDP"
    )
    parser.add_argument("--live", action="store_true", help="billable Beijing test, no real mic")
    return parser.parse_args(argv)


def request_id():
    return uuid.uuid4().hex


class Evidence:
    """Record only known event counters and checks. Never export text or IDs."""

    def __init__(self, sid):
        self.sid = sid
        self.started = time.monotonic()
        self.sent = self.received = self.audio_frames = 0
        self.waiting = None
        self.acked = self.matched = self.answer = self.failed = False
        self.counts = Counter()

    def mic(self, muted):
        self.sent += 1
        self.waiting = request_id()
        self.acked = False
        return dict(
            v=1,
            type="mic.set",
            turn_id=0,
            session_id=self.sid,
            seq=self.sent,
            ts_ms=int(1000 * (time.monotonic() - self.started)),
            payload=dict(request_id=self.waiting, muted=muted),
        )

    def receive(self, raw):
        if not isinstance(raw, str) or len(raw.encode()) > MAX_BYTES:
            raise ValueError
        msg = json.loads(raw)
        if (
            not isinstance(msg, dict)
            or msg.keys() != FIELDS
            or msg["v"] != 1
            or msg["session_id"] != self.sid
            or msg["type"] not in EVENTS
            or msg["seq"] != self.received + 1
            or not isinstance(msg["payload"], dict)
        ):
            raise ValueError
        kind, payload = msg["type"], msg["payload"]
        self.received += 1
        self.counts[kind] += 1
        if kind == "control.ack" and self.waiting and payload.get("request_id") == self.waiting:
            self.acked = payload.get("ok", True) is True
        if kind == "error":
            if payload.get("code") in {
                "PROTOCOL",
                "TIMEOUT",
                "EMPTY",
                "NETWORK",
                "REJECTED",
                "AUTH",
                "BACKPRESSURE",
            }:
                self.counts["failure." + payload["code"]] += 1
            self.failed = True
        if kind == "asr.final":
            text = payload.get("text", "")
            self.matched = "窗台" in text and "花" in text
        if kind == "assistant.delta":
            self.answer |= bool(payload.get("text", "").strip())

    @property
    def voice_received(self):
        return bool(
            self.matched
            and self.answer
            and self.counts["playback.segment"]
            and self.audio_frames >= 3
        )


class LocalApi:
    def __init__(self, port, report):
        self.port, self.report = port, report
        self.headers = {"Origin": f"http://{HOST}:{port}", "Content-Type": "application/json"}

    def fetch(self, path, body):
        client = HTTPConnection(HOST, self.port, timeout=45)
        try:
            client.request(
                "GET" if body is None else "POST",
                "/api/v1/" + path,
                None if body is None else json.dumps(body),
                dict(self.headers),
            )
            response = client.getresponse()
            data = json.loads(response.read())
            if response.status >= 300:
                self.report["http_error"] = response.status
                if path == "sessions":
                    self.report["blockers"] = sorted(
                        set(data.get("blockers", {}))
                        & {"pipecat", "vad", "pipecat_turn", "asr", "llm", "tts"}
                    )
                raise RuntimeError
            if path == "pair":
                self.headers.update(
                    {
                        "Cookie": response.getheader("Set-Cookie").split(";")[0],
                        "X-CSRF-Token": data["csrf_token"],
                    }
                )
            return data
        finally:
            client.close()

    async def call(self, path, body=None):
        return await asyncio.to_thread(self.fetch, path, body)


async def seed_audio():
    from probes.audio_format import resample_16k
    from probes.bailian import PHRASE, collect, parts
    from shared.providers import wire

    trace = {}
    async with wire.network() as client:
        stream = wire.synthesize(client, parts(PHRASE + "。"), trace)
        return resample_16k(await collect(stream, trace))


async def exercise(api, live, report):
    import aioice.ice
    from aiortc import (
        AudioStreamTrack,
        RTCConfiguration,
        RTCPeerConnection,
        RTCSessionDescription,
    )
    from av import AudioFrame

    class Input(AudioStreamTrack):
        pcm = b""
        pts = 0

        async def recv(self):
            await asyncio.sleep(0.020)
            frame = AudioFrame(format="s16", layout="mono", samples=320)
            frame.planes[0].update(self.pcm[:640].ljust(640, b"\0"))
            self.pcm = self.pcm[640:]
            frame.pts, frame.sample_rate, frame.time_base = self.pts, 16000, Fraction(1, 16000)
            self.pts += 320
            return frame

    report["stage"] = "pair"
    await api.call("pair", {"code": auth.issue_code()})
    report["stage"] = "lease"
    session = await api.call(
        "sessions",
        dict(framework="pipecat", preset="companion", muted=False, request_id=request_id()),
    )
    sid = session["session_id"]
    path = "sessions/" + sid + "/"
    evidence = Evidence(sid)
    report["events"] = evidence.counts
    pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    source = Input()
    tasks = []

    async def heartbeat():
        while True:
            await api.call(
                path + "heartbeat", dict(last_event_seq=evidence.received, request_id=request_id())
            )
            report["heartbeats"] += 1
            await asyncio.sleep(4)

    async def remote(track):
        previous_pts = -1
        while True:
            frame = await track.recv()
            if frame.pts is None or frame.pts <= previous_pts:
                raise ValueError
            previous_pts = frame.pts
            if abs(frame.to_ndarray().astype("int32")).max() > 300:
                evidence.audio_frames += 1

    async def wait_for(test, timeout):
        async with asyncio.timeout(timeout):
            while True:
                for task in tasks:
                    if task.done():
                        task.result()
                        raise RuntimeError
                if evidence.failed:
                    raise RuntimeError
                if test():
                    break
                await asyncio.sleep(0.03)

    try:
        report["stage"] = "offer"
        tasks.append(asyncio.create_task(heartbeat()))
        pc.addTrack(source)
        dc = pc.createDataChannel("walle", ordered=True)

        @dc.on("message")
        def message(raw):
            try:
                evidence.receive(raw)
            except Exception:
                evidence.failed = True

        @pc.on("track")
        def track_added(track):
            if track.kind == "audio":
                tasks.append(asyncio.create_task(remote(track)))

        with patch.object(aioice.ice, "get_host_addresses", return_value=[HOST]):
            await pc.setLocalDescription(await pc.createOffer())
            offer = pc.localDescription
            report["offer_candidates"] = check_candidates(offer.sdp)
            report["stage"] = "answer"
            sdp = offer.sdp
            if report.get("mdns"):
                sdp = (
                    "\r\n".join(
                        line.replace("127.0.0.1", "browser.local")
                        if line.startswith("a=candidate:")
                        else line
                        for line in sdp.splitlines()
                    )
                    + "\r\n"
                )
            answer = await api.call(path + "offer", dict(type="offer", sdp=sdp))
            report["answer_candidates"] = check_candidates(answer["sdp"])
            report["stage"] = "ready"
            await pc.setRemoteDescription(
                RTCSessionDescription(sdp=answer["sdp"], type=answer["type"])
            )
            await wait_for(
                lambda: dc.readyState == "open" and evidence.counts["session.ready"], 15
            )
        report["ice"] = pc.iceConnectionState
        if report["ice"] not in ("connected", "completed"):
            raise RuntimeError
        evidence.sent += 1
        dc.send(
            json.dumps(
                dict(
                    v=1,
                    session_id=sid,
                    type="state.sync",
                    turn_id=0,
                    seq=evidence.sent,
                    ts_ms=0,
                    payload=dict(
                        last_event_seq=evidence.received,
                        history_revision=0,
                        request_id=request_id(),
                    ),
                )
            )
        )
        await wait_for(lambda: evidence.counts["state.snapshot"] == 1, 5)
        for muted in (True, False):
            report["stage"] = "mute" if muted else "unmute"
            dc.send(json.dumps(evidence.mic(muted)))
            await wait_for(lambda: evidence.acked, 5)
            report[report["stage"]] = True
            await asyncio.sleep(0.25)
        if live:
            report["stage"] = "seed"
            source.pcm = await seed_audio()
            report["stage"] = "cascade"
            await wait_for(lambda: evidence.voice_received, 35)
        else:
            report["stage"] = "silence"
            await wait_for(lambda: source.pts >= 16000 and report["heartbeats"] > 0, 8)
            if (
                any(
                    evidence.counts[k]
                    for k in ("speech.start", "asr.final", "assistant.delta", "playback.segment")
                )
                or evidence.audio_frames
            ):
                raise RuntimeError
        report["stage"] = "close"
    finally:
        report["non_silent_frames"] = evidence.audio_frames
        report["sent_samples"] = source.pts
        source.stop()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            result = await api.call(path + "close", dict(reason="end", request_id=request_id()))
            async with asyncio.timeout(8):
                while not result.get("closed"):
                    await asyncio.sleep(0.2)
                    result = await api.call(path + "status")
            report["closed"] = result["state"] == "closed"
        finally:
            await pc.close()
            report["peer_closed"] = pc.connectionState == "closed"
    if not report["closed"] or not report["peer_closed"] or not report["heartbeats"]:
        raise RuntimeError


def run(live, report):
    from ops.environment import load

    base = ROOT / ".runtime"
    base.mkdir(exist_ok=True)
    load(os.environ)
    if not live:
        os.environ["WALLE_OFFLINE_TEST"] = "1"
        sys.addaudithook(restrict_network)
    elif os.environ.get("WALLE_OFFLINE_TEST") == "1":
        raise RuntimeError
    report["stage"] = "cpu"
    for key in ("pipecat", "vad", "pipecat_turn"):
        result = status.run_probe(key)
        report[key] = result
        status._results[key] = result
        if result != "ok":
            raise RuntimeError
    with tempfile.TemporaryDirectory(dir=base) as private, patch.object(
        auth, "CODE", Path(private) / "otp"
    ), Gateway((HOST, 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            asyncio.run(exercise(LocalApi(server.server_port, report), live, report))
            if server.app.pool.current is not None:
                raise RuntimeError
        finally:
            server.shutdown()
            thread.join()


def main():
    args = options(sys.argv[1:])
    logging.disable(logging.CRITICAL)
    report = dict(
        ok=False,
        stage="setup",
        live=args.live,
        mdns=args.mdns,
        heartbeats=0,
        physical_playout=False,
    )
    try:
        run(args.live, report)
        report.update(ok=True, stage="complete")
    except Exception as exc:
        report["error"] = type(exc).__name__
    print(json.dumps(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

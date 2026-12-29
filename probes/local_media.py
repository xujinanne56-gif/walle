"""FC-01.1: in-process Pipecat + aiortc transport check using only loopback."""
import argparse
import asyncio
from fractions import Fraction
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


def check_candidates(sdp):
    """Only accept host candidates bound to local IPv4 loopback."""
    found = 0
    for line in sdp.splitlines():
        if line.startswith("a=candidate:"):
            parts = line.split()
            if len(parts) < 8 or parts[4] != HOST or parts[6:8] != ["typ", "host"]:
                raise ValueError("non-loopback ICE candidate")
            found += 1
    if not found:
        raise ValueError("no loopback candidate")
    return found


def restrict_network(event, args):
    if event in ("socket.bind", "socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[-1]
        if isinstance(address, tuple) and address[0] != HOST:
            raise PermissionError("loopback only")
    elif event == "socket.getaddrinfo" and args[0] != HOST:
        raise PermissionError("no DNS")


def setup():
    base = ROOT / ".runtime/media"
    base.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        TMPDIR=str(base), XDG_CACHE_HOME=str(base), HF_HOME=str(base / "hf"),
        NLTK_DATA=str(base / "nltk_data"),
        NUMBA_CACHE_DIR=str(base / "numba"), MPLCONFIGDIR=str(base / "mpl"),
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        PIPECAT_SMART_TURN_LOG_DATA="false", LOGURU_LEVEL="CRITICAL",
    )
    sys.addaudithook(restrict_network)


async def verify(report):
    import numpy as np
    import aioice.ice
    from aiortc import AudioStreamTrack, RTCConfiguration, RTCPeerConnection, RTCSessionDescription
    from av import AudioFrame
    from pipecat.frames.frames import InputAudioRawFrame, OutputAudioRawFrame
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.runner import PipelineRunner
    from pipecat.pipeline.task import PipelineParams, PipelineTask
    from pipecat.processors.frame_processor import FrameProcessor
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    report.update(pipecat=version("pipecat-ai"), aiortc=version("aiortc"), stage="create")
    # 1 kHz digital test vector, never routed to an audio device.
    tone = (4000 * np.sin(2 * np.pi * np.arange(320) / 16)).astype(np.int16)

    class TestTrack(AudioStreamTrack):
        pts = 0

        async def recv(self):
            await asyncio.sleep(0.020)
            frame = AudioFrame.from_ndarray(tone[None, :], format="s16", layout="mono")
            frame.sample_rate = 16000
            frame.time_base = Fraction(1, 16000)
            frame.pts = self.pts
            self.pts += len(tone)
            return frame

    def matches(samples, rate):
        if len(samples) < rate // 100 or np.max(np.abs(samples)) < 300:
            return False
        peak_hz = int(np.abs(np.fft.rfft(samples)).argmax()) * rate / len(samples)
        return abs(peak_hz - 1000) < 80

    class Reflector(FrameProcessor):
        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            if isinstance(frame, InputAudioRawFrame):
                if matches(np.frombuffer(frame.audio, dtype=np.int16), frame.sample_rate):
                    report["pipeline_frames"] += 1
                    await self.push_frame(OutputAudioRawFrame(
                        audio=frame.audio, sample_rate=frame.sample_rate,
                        num_channels=frame.num_channels,
                    ), direction)
            else:
                await self.push_frame(frame, direction)

    # aioice normally excludes loopback and enumerates all network interfaces.
    # Override only the local address selection in this one-shot test process.
    with patch.object(aioice.ice, "get_host_addresses", return_value=[HOST]):
        client = RTCPeerConnection(configuration=RTCConfiguration(iceServers=[]))
        server = SmallWebRTCConnection(ice_servers=[])
        track = TestTrack()
        runner = task = None
        try:
            report["stage"] = "offer"
            client.addTrack(track)
            channel = client.createDataChannel("media-check", ordered=True)
            opened = asyncio.Event()
            ack = asyncio.Event()
            channel.on("open", opened.set)

            @channel.on("message")
            def on_message(data):
                if json.loads(data) == {"type": "media.ack", "seq": 1}:
                    ack.set()

            @server.event_handler("app-message")
            async def on_request(connection, data):
                if data == {"type": "media.ping", "seq": 1}:
                    connection.send_app_message({"type": "media.ack", "seq": data["seq"]})

            await client.setLocalDescription(await client.createOffer())
            offer = client.localDescription
            report["offer_candidates"] = check_candidates(offer.sdp)
            report["stage"] = "answer"
            await server.initialize(sdp=offer.sdp, type=offer.type)
            answer = server.get_answer()
            report["answer_candidates"] = check_candidates(answer["sdp"])
            report["loopback_only"] = True
            report["stage"] = "pipeline"
            transport = SmallWebRTCTransport(
                webrtc_connection=server, params=TransportParams(
                    audio_in_enabled=True, audio_out_enabled=True, audio_in_sample_rate=16000,
                    audio_out_sample_rate=16000,
                ),
            )
            pipeline = Pipeline([transport.input(), Reflector(), transport.output()])
            task = PipelineTask(
                pipeline, params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=16000),
                enable_rtvi=False,
            )
            runner = asyncio.create_task(PipelineRunner(handle_sigint=False).run(task))
            report["stage"] = "ice"
            await client.setRemoteDescription(RTCSessionDescription(
                sdp=answer["sdp"], type=answer["type"],
            ))
            await asyncio.wait_for(opened.wait(), 8)
            report["ice"] = client.iceConnectionState
            report["stage"] = "data"
            channel.send(json.dumps({"type": "media.ping", "seq": 1}))
            await asyncio.wait_for(ack.wait(), 5)
            report["data_ack"] = True
            report["stage"] = "receive"
            receiver = next(r for r in client.getReceivers() if r.track.kind == "audio")
            last_pts = None
            deadline = asyncio.get_running_loop().time() + 6
            while report["received_frames"] < 3:
                time_left = deadline - asyncio.get_running_loop().time()
                frame = await asyncio.wait_for(receiver.track.recv(), time_left)
                samples = frame.to_ndarray()
                if frame.format.is_planar:
                    samples = samples[0]
                else:
                    samples = samples.reshape(-1, len(frame.layout.channels))[:, 0]
                if matches(samples, frame.sample_rate):
                    if last_pts is not None and frame.pts <= last_pts:
                        raise ValueError("non-increasing timestamps")
                    last_pts = frame.pts
                    report["received_frames"] += 1
            report["stage"] = "teardown"
        finally:
            track.stop()
            try:
                if runner is not None:
                    if not runner.done():
                        await task.cancel()
                    await asyncio.wait_for(runner, 4)
            finally:
                await asyncio.gather(server.disconnect(), client.close())
                report["closed"] = client.connectionState == server.pc.connectionState == "closed"

    if not report["closed"] or report["pipeline_frames"] < 3:
        raise RuntimeError("incomplete transport")
    report.update(ok=True, stage="complete")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stack", required=True, choices=["pipecat"])
    args = parser.parse_args()
    report = dict(stack=args.stack, ok=False, stage="imports", pipeline_frames=0, received_frames=0)
    start = perf_counter()
    try:
        setup()
        # 0.0.108 tries to download a sentence tokenizer on import. No text
        # is processed in this audio-only probe. Explicitly refuse downloads.
        with patch("nltk.download", side_effect=PermissionError("offline media test")):
            asyncio.run(verify(report))
    except Exception as error:
        report["error"] = type(error).__name__
        if isinstance(error, ModuleNotFoundError):
            report["missing_module"] = error.name
    report["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)
    print(json.dumps(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

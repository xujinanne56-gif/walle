"""Pipecat 0.0.108 SmallWebRTC transport and native frame pipeline."""

import asyncio

import aioice.ice
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

from shared.providers.wire import network

from .processors import Conversation, OutputMeter


async def serve(cfg, link):
    # Per-session child, no STUN/TURN, only a local UDP receiver.
    aioice.ice.get_host_addresses = lambda *a, **kw: ["127.0.0.1"]
    conn = SmallWebRTCConnection(ice_servers=[])
    await conn.initialize(sdp=cfg.pop("sdp"), type="offer")
    transport = SmallWebRTCTransport(
        webrtc_connection=conn,
        params=TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_in_sample_rate=16000,
            audio_out_sample_rate=24000,
            audio_out_10ms_chunks=2,
            audio_out_auto_silence=True,
            audio_out_end_silence_secs=0,
        ),
    )
    async with network() as client:
        voice = Conversation(cfg, link, conn, client)
        task = PipelineTask(
            Pipeline([transport.input(), voice, transport.output(), OutputMeter(voice)]),
            params=PipelineParams(
                audio_in_sample_rate=16000, audio_out_sample_rate=24000, allow_interruptions=True
            ),
            enable_rtvi=False,
            idle_timeout_secs=None,
        )

        @transport.event_handler("on_client_connected")
        async def connected(_, peer):
            voice.connected = True
            voice.ready()

        @conn.pc.on("datachannel")
        def channel(dc):
            if not dc.ordered or dc.maxRetransmits is not None or dc.maxPacketLifeTime is not None:
                link.ending.set()
                return
            dc.on("close", link.ending.set)
            dc.on("open", voice.ready)
            voice.ready()

        @transport.event_handler("on_client_disconnected")
        async def disconnected(*_):
            link.ending.set()

        @transport.event_handler("on_app_message")
        async def control(_, data, sender):
            await voice.control(data)

        runner = asyncio.create_task(PipelineRunner(handle_sigint=False).run(task))
        done = asyncio.create_task(link.ending.wait())
        try:
            link.send("answer", answer=conn.get_answer())
            await asyncio.wait([runner, done], return_when=asyncio.FIRST_COMPLETED)
        finally:
            link.ending.set()
            done.cancel()
            await voice.shutdown()
            if not runner.done():
                await task.cancel()
            await asyncio.gather(runner, done, return_exceptions=True)
            await conn.disconnect()

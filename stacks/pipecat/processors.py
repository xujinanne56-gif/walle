"""Frame-driven local end-of-turn, streaming recognition and cancellable response."""

import asyncio
import math
import uuid
from collections import deque
from importlib.resources import files

import numpy as np
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroOnnxModel
from pipecat.frames.frames import (
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
)
from pipecat.processors.frame_processor import FrameProcessor

from shared.metrics import Timing
from shared.policy import policy
from shared.protocol import Envelope
from shared.providers import asr, bailian, llm, tts
from shared.zh_chunker import Chunker


def floats(pcm):
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768


def energy(pcm):
    rms = math.sqrt(float(np.mean(floats(pcm) ** 2)))
    return min(100, max(0, round(100 + 20 * math.log10(max(1e-5, rms)))))


class OutputMeter(FrameProcessor):
    """Only successful transport writes arrive here. This is NOT a browser receipt."""

    def __init__(self, voice):
        super().__init__()
        self.voice = voice

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, OutputAudioRawFrame):
            self.voice.written()
        await self.push_frame(frame, direction)


class Conversation(FrameProcessor):
    def __init__(self, cfg, link, conn, client):
        super().__init__()
        self.bridge, self.conn, self.client = link, conn, client
        self.env = Envelope(cfg["sid"])
        self.muted, self.preset, self.revision = cfg["muted"], cfg["preset"], cfg["revision"]
        self.vad = SileroOnnxModel(
            str(files("pipecat.audio.vad.data").joinpath("silero_vad.onnx")), True
        )
        self.smart = LocalSmartTurnAnalyzerV3(cpu_count=1)
        if self.smart._session.get_providers() != ["CPUExecutionProvider"]:
            self.smart._session.set_providers(["CPUExecutionProvider"])
        if self.smart._log_data or self.vad.session.get_providers() != ["CPUExecutionProvider"]:
            raise RuntimeError("local CPU required")
        self.connected = self.opened = False
        self.turn = 0
        self.output = ""
        self.completed = self.acknowledged = 0
        self.recognition = self.reply_task = None
        self.controls = {}
        self.control_lock = asyncio.Lock()
        self.buf = bytearray()
        self.waiting = deque()
        self.preroll = deque(maxlen=9)
        self.ring = deque(maxlen=250)
        self.stream = None
        self.streak = 0
        self.sent = self.drained = 0
        self.progress = asyncio.Event()
        self.clock = None

    def emit(self, event_type, **payload):
        if self.opened and self.bridge.active():
            self.conn.send_app_message(self.env.send(event_type, self.turn, payload))

    def ready(self):
        channel = self.conn._data_channel
        if not self.opened and self.connected and channel and channel.readyState == "open":
            self.opened = True
            self.bridge.send("ready")
            self.emit(
                "session.ready",
                framework="pipecat",
                preset=self.preset,
                muted=self.muted,
                history_revision=self.revision,
                processing="Pipeline",
            )

    def written(self):
        if self.drained < self.sent:
            self.drained += 1
            if self.drained == 1 and self.clock:
                self.emit("metrics", frame=self.clock.mark("frame"))
            self.progress.set()

    async def wait_frames(self, limit):
        while self.sent - self.drained > limit:
            self.progress.clear()
            await asyncio.wait_for(self.progress.wait(), 3)

    async def stop_input(self):
        self.stream = None
        self.preroll.clear()
        self.ring.clear()
        self.buf.clear()
        self.waiting.clear()
        self.streak = 0
        self.vad.reset_states()
        if self.recognition and not self.recognition.done():
            self.recognition.cancel()
            await asyncio.gather(self.recognition, return_exceptions=True)
        self.recognition = None

    async def interrupt(self):
        old = self.output
        if not old:
            return
        self.output = ""
        self.emit("playback.stop", output_id=old)
        if self.reply_task and not self.reply_task.done():
            self.reply_task.cancel()
            await asyncio.gather(self.reply_task, return_exceptions=True)
        await self.push_frame(InterruptionFrame())
        track = self.conn.pc.getSenders()[0].track
        queue = getattr(track, "_chunk_queue", None)
        if queue:
            while queue:
                _, future = queue.popleft()
                if future and not future.done():
                    future.cancel()
        self.bridge.send("cancel", old)
        self.emit("turn.interrupted", output_id=old)
        self.emit("state.changed", state="listening")

    async def control(self, data):
        async with self.control_lock:
            self.ready()
            try:
                packet = self.env.receive(data)
                kind, p, turn = packet["type"], packet["payload"], packet["turn_id"]
                rid = p.get("request_id")
                if kind == "playback.ack":
                    if turn == self.turn and p["output_id"] == self.output:
                        if not p["complete"]:
                            self.bridge.send("ack", turn, p)
                            return
                        before = (await self.bridge.history())["revision"]
                        if turn != self.turn or p["output_id"] != self.output:
                            return
                        self.bridge.send("ack", turn, p)
                        rev = (await self.bridge.history())["revision"]
                        if turn != self.turn or p["output_id"] != self.output:
                            return
                        accepted = rev == before + 1
                        self.emit(
                            "state.snapshot",
                            accepted=accepted,
                            history_revision=rev,
                            output_id=self.output,
                            segment_id=p["segment_id"],
                        )
                        if accepted:
                            self.acknowledged = p["segment_id"]
                            if self.completed == self.acknowledged:
                                self.output = ""
                    return
                if rid in self.controls:
                    self.emit("control.ack", **self.controls[rid])
                    return
                result = dict(request_id=rid)
                if kind == "state.sync":
                    h = await self.bridge.history()
                    self.emit(
                        "state.snapshot",
                        muted=self.muted,
                        preset=self.preset,
                        output_id=self.output,
                        history_revision=h["revision"],
                        last_event_seq=self.env.sent,
                    )
                    return
                if kind == "mic.set":
                    self.muted = p["muted"]
                    if self.muted:
                        await self.stop_input()
                    result["muted"] = self.muted
                elif kind == "policy.set":
                    self.preset = p["preset"]
                    result.update(preset=self.preset, effective_turn_id=self.turn + 1)
                elif kind == "history.clear":
                    await self.stop_input()
                    await self.interrupt()
                    self.bridge.send("clear")
                elif kind in ("interrupt.request", "playback.blocked"):
                    if turn == self.turn and p.get("output_id", "") in ("", self.output):
                        if p.get("last_playback_ack"):
                            self.bridge.send("ack", turn, p["last_playback_ack"])
                        if not self.output and self.recognition and not self.recognition.done():
                            await self.stop_input()
                            self.emit("state.changed", state="listening")
                        await self.interrupt()
                self.controls[rid] = result
                if len(self.controls) > 512:
                    self.controls.pop(next(iter(self.controls)))
                self.emit("control.ack", **result)
            except Exception:
                self.emit(
                    "error", code="PROTOCOL", fatal=True, message="控制消息未对齐，请重新连接"
                )
                self.bridge.ending.set()

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if not isinstance(frame, InputAudioRawFrame):
            await self.push_frame(frame, direction)
            return
        if not self.opened or self.muted or not self.bridge.active():
            return
        if frame.sample_rate != 16000 or frame.num_channels != 1:
            self.emit("error", code="AUDIO_FORMAT", fatal=True, message="音频格式不兼容")
            self.bridge.ending.set()
            return
        self.buf.extend(frame.audio)
        while len(self.buf) >= 1024 and not self.muted:
            block = bytes(self.buf[:1024])
            del self.buf[:1024]
            await self.audio(block)

    async def audio(self, block):
        score = float(self.vad(floats(block), 16000).item())
        # A second utterance can begin between commit and the previous final.
        # Score once, retain order, and never replay a buffered block after mute.
        if len(self.waiting) >= 144:
            await self.stop_input()
            self.emit("error", code="BACKPRESSURE", message="识别等待过长，请再说一次")
            return
        self.waiting.append((block, score))
        while self.waiting and not self.muted:
            if self.stream is None and self.recognition and not self.recognition.done():
                return
            await self.consume(*self.waiting.popleft())

    async def consume(self, block, score):
        if self.stream is None:
            self.preroll.append(block)
            self.streak = self.streak + 1 if score > 0.50 else 0
            if self.streak < 3:
                return
            await self.interrupt()
            if self.muted or not self.bridge.active():
                return
            self.turn += 1
            self.streak = 0
            self.emit("speech.start", candidate_id=str(self.turn))
            self.emit("state.changed", state="listening")
            self.stream = q = asyncio.Queue(maxsize=192)
            self.ring.clear()
            for chunk in self.preroll:
                self.ring.append(chunk)
                q.put_nowait(chunk)
            self.preroll.clear()
            self.quiet = self.blocks = 0
            self.endpoint = None
            self.rules = policy(self.preset)
            self.recognition = asyncio.create_task(self.recognize(q, self.preset))
            return
        q = self.stream
        if q.qsize() >= 190:
            await self.stop_input()
            self.emit("error", code="BACKPRESSURE", message="识别连接积压，请再说一次")
            return
        self.ring.append(block)
        q.put_nowait(block)
        self.blocks += 1
        if score > 0.38:
            self.quiet = 0
            self.endpoint = None
        else:
            self.quiet += 1
        silent = self.quiet * 0.032
        if silent >= self.rules["min_delay"] and self.endpoint is None:
            self.emit("speech.hold", reason="pause")
            result = await asyncio.to_thread(
                self.smart._predict_endpoint, floats(b"".join(self.ring))
            )
            if q is not self.stream:
                return
            self.endpoint = float(result["probability"])
        if (
            (self.endpoint is not None and self.endpoint >= self.rules["threshold"])
            or silent >= self.rules["max_silence"]
            or self.blocks >= 900
        ):
            self.clock = Timing()
            self.emit(
                "turn.end", silence_ms=round(silent * 1000), score=round(self.endpoint or 0, 3)
            )
            self.emit("state.changed", state="thinking")
            self.stream = None
            q.put_nowait(None)
            self.ring.clear()

    async def recognize(self, q, preset):
        async def frames():
            while (chunk := await q.get()) is not None:
                yield chunk

        try:
            revision = 0
            async for kind, text in asr.transcribe(self.client, frames()):
                if self.muted or not self.bridge.active():
                    return
                revision += 1
                self.emit("asr." + kind, text=text, item_id=str(self.turn), revision=revision)
                if kind == "final":
                    self.emit("metrics", asr=self.clock.mark("asr"))
                    self.bridge.send("user", self.turn, text)
                    streak = self.streak
                    for _, score in self.waiting:
                        streak = streak + 1 if score > 0.50 else 0
                        if streak >= 3:
                            # The user has continued. Keep the final but avoid
                            # spending a generation on an already superseded turn.
                            return
                    self.completed = self.acknowledged = 0
                    self.output = uuid.uuid4().hex
                    self.reply_task = asyncio.create_task(self.respond(self.output, preset))
        except Exception as exc:
            self.failure(exc, "ASR")
        finally:
            if self.stream is q:
                self.stream = None

    def failure(self, exc, stage):
        code = bailian.error_code(exc)
        self.emit("error", code=code, message=stage + " · " + bailian.REASONS[code], fatal=False)
        self.emit("state.changed", state="listening")

    async def respond(self, oid, preset):
        chunker = Chunker()
        stage = "LLM"
        self.sent = self.drained = 0
        segment = 0
        try:
            history = await self.bridge.history()

            async def sentences():
                async for delta in llm.reply(
                    self.client,
                    history["messages"],
                    preset,
                    tool_event=lambda state: self.emit("tool.status", state=state),
                ):
                    if "llm" not in self.clock.values:
                        self.emit("metrics", llm=self.clock.mark("llm"))
                    for text in chunker.feed(delta):
                        yield text
                for text in chunker.finish():
                    yield text

            async for text in sentences():
                if oid != self.output or not self.bridge.active():
                    return
                stage = "TTS"
                segment += 1
                self.emit("assistant.delta", output_id=oid, segment_id=segment, text=text)
                for motion in chunker.motions:
                    self.emit("motion", output_id=oid, segment_id=segment, **motion)
                chunker.motions.clear()
                levels = []
                count = 0
                async for raw in tts.pcm(self.client, text):
                    if oid != self.output or not self.bridge.active():
                        return
                    if "tts" not in self.clock.values:
                        self.emit("metrics", tts=self.clock.mark("tts"))
                    await self.wait_frames(8)
                    count += len(raw) // 2
                    block = raw.ljust(960, b"\0")
                    levels.append(energy(block))
                    self.sent += 1
                    await self.push_frame(
                        OutputAudioRawFrame(audio=block, sample_rate=24000, num_channels=1)
                    )
                await self.wait_frames(0)
                self.bridge.send("segment", self.turn, oid, segment, text, count)
                self.emit(
                    "playback.segment",
                    output_id=oid,
                    segment_id=segment,
                    kind="body",
                    samples=count,
                    sample_range=[0, count],
                    alignment="segment",
                    energy=levels,
                )
                stage = "LLM"
            if not segment:
                raise bailian.ProviderError("EMPTY")
            self.completed = segment
            self.emit("assistant.done", output_id=oid)
            if self.acknowledged == segment:
                self.output = ""
            self.emit("state.changed", state="listening")
        except Exception as exc:
            self.failure(exc, stage)
        finally:
            chunker.cancel()

    async def shutdown(self):
        self.opened = False
        await self.stop_input()
        if self.reply_task:
            self.reply_task.cancel()
            await asyncio.gather(self.reply_task, return_exceptions=True)

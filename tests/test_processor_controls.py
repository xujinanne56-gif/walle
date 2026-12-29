"""Real 0.0.108 control processor, local ONNX models, no network or fabricated call events."""

import asyncio
import importlib.util
import unittest
from types import SimpleNamespace

from shared.history import History


@unittest.skipUnless(importlib.util.find_spec("pipecat"), "requires Pipecat interpreter")
class Controls(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from probes.pipecat_check import configure_local

        configure_local()
        from stacks.pipecat.processors import Conversation

        self.history = History()
        self.history.user(1, "用户")
        self.history.segment(1, "reply", 1, "回答", 960)
        self.events = []

        async def snapshot():
            return dict(revision=self.history.revision, messages=self.history.messages)

        bridge = SimpleNamespace(
            send=lambda op, *args: getattr(self.history, op)(*args),
            active=lambda: True,
            history=snapshot,
        )
        conn = SimpleNamespace(_data_channel=None, send_app_message=self.events.append)
        self.voice = Conversation(
            dict(sid="sid", muted=False, preset="companion", revision=0), bridge, conn, None
        )
        self.voice.opened = True
        self.voice.turn = 1
        self.voice.completed = 1
        self.voice.output = "reply"
        self.seq = 0

    async def control(self, kind, **payload):
        self.seq += 1
        await self.voice.control(
            dict(
                v=1, type=kind, session_id="sid", turn_id=1, seq=self.seq, ts_ms=0, payload=payload
            )
        )

    async def test_reliable_only(self):
        await self.control(
            "playback.ack",
            segment_id=1,
            output_id="reply",
            played_samples_24k=961,
            complete=True,
            alignment="segment",
        )
        self.assertFalse(self.events[-1]["payload"]["accepted"])
        self.assertEqual(self.voice.output, "reply")
        await self.control(
            "playback.ack",
            segment_id=1,
            output_id="reply",
            played_samples_24k=960,
            complete=True,
            alignment="segment",
        )
        self.assertTrue(self.events[-1]["payload"]["accepted"])
        self.assertEqual(self.voice.output, "")
        self.assertEqual(self.history.messages[-1]["role"], "assistant")
        await self.voice.interrupt()
        self.assertEqual(len(self.events), 2)

    async def test_mute_drops_recognition(self):
        self.voice.recognition = asyncio.create_task(asyncio.sleep(30))
        task = self.voice.recognition
        self.voice.preroll.append(b"00")
        self.voice.stream = asyncio.Queue()
        await self.control("mic.set", muted=True, request_id="a")
        self.assertTrue(task.cancelled())
        self.assertFalse(self.voice.preroll)
        self.assertIsNone(self.voice.stream)
        await self.control("mic.set", muted=False, request_id="a")
        self.assertTrue(self.voice.muted)
        await self.control("mic.set", muted=False, request_id="b")
        self.assertFalse(self.voice.muted)

    async def test_new_audio_during_commit_is_consumed_in_order_or_discarded_on_mute(self):
        from unittest.mock import AsyncMock

        self.voice.recognition = asyncio.create_task(asyncio.sleep(0))
        a, b, c = (bytes([v]) * 1024 for v in (0, 1, 2))
        self.voice.consume = AsyncMock()
        await self.voice.audio(a)
        await self.voice.audio(b)
        self.voice.consume.assert_not_awaited()
        await self.voice.recognition
        await self.voice.audio(c)
        self.assertEqual([x.args[0] for x in self.voice.consume.await_args_list], [a, b, c])
        self.voice.recognition = asyncio.create_task(asyncio.sleep(30))
        await self.voice.audio(a)
        await self.voice.stop_input()
        self.assertFalse(self.voice.waiting)

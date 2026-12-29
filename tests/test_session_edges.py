import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch

from shared.providers import wire


class CommitDeadline(unittest.IsolatedAsyncioTestCase):
    async def test_commit_starts_deadline_even_mid_read(self):
        sent = asyncio.Event()
        finished = asyncio.Event()

        class Socket:
            async def send_json(self, msg):
                if msg["type"] == "input_audio_buffer.commit":
                    sent.set()

        @asynccontextmanager
        async def connection(*args):
            yield Socket()

        async def frames():
            await asyncio.sleep(0.01)
            yield b"00"

        replies = [{"type": "session.updated", "session": {}}]

        async def read(ws, timeout):
            if replies:
                return replies.pop()
            try:
                await asyncio.Event().wait()
            finally:
                finished.set()

        with patch.object(wire, "websocket", connection), patch.object(
            wire, "read", read
        ), patch.object(wire, "FINAL_TIMEOUT", 0.03):
            async with asyncio.timeout(1):
                with self.assertRaises(TimeoutError):
                    await anext(wire.recognize(None, frames(), {}))
            self.assertTrue(sent.is_set() and finished.is_set())

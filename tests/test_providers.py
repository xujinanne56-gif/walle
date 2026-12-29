import asyncio
import unittest
from unittest.mock import patch

from shared.audio import Packetizer
from shared.providers import asr, llm, tts
from shared.providers.bailian import ProviderError


async def values(*items):
    for item in items:
        yield item


async def collect(it):
    return [i async for i in it]


class Clients(unittest.IsolatedAsyncioTestCase):
    async def test_text_only(self):
        def chat(_, body, stats):
            self.assertFalse(body["enable_thinking"])
            self.assertEqual(body["messages"][-1]["role"], "user")
            stats["finish"] = "stop"
            return values({"reasoning_content": "hidden"}, {}, {"content": "你好"})

        with patch("shared.providers.wire.chat", chat):
            self.assertEqual(
                await collect(llm.reply(None, [dict(role="user", content="问")], "companion")),
                ["你好"],
            )

    async def test_empty_or_broken(self):
        for items in [[], [{"content": "半句"}]]:
            with patch("shared.providers.wire.chat", lambda *_: values(*items)):
                with self.assertRaises(ProviderError):
                    await collect(llm.reply(None, [dict(role="user", content="测试")], "fast_qa"))
        with patch("shared.providers.wire.recognize", lambda *_: values(("final", ""))):
            with self.assertRaises(ProviderError):
                await collect(asr.transcribe(None, values(b"00")))
        with patch("shared.providers.wire.synthesize", lambda *_: values(b"012")):
            with self.assertRaises(ProviderError):
                await collect(tts.pcm(None, "短句"))

    async def test_one_tool(self):
        count = []

        def chat(_, body, stats):
            count.append(1)
            if len(count) == 1:
                stats.update(finish="tool_calls")
                return values(
                    {
                        "tool_calls": [
                            dict(
                                index=0,
                                id="t1",
                                function=dict(name="lookup_knowledge", arguments='{"que'),
                            )
                        ]
                    },
                    {"tool_calls": [dict(index=0, function=dict(arguments='ry":"瓦力"}'))]},
                )
            self.assertEqual(body["messages"][-1]["tool_call_id"], "t1")
            self.assertNotIn("tools", body)
            stats.update(finish="stop")
            return values({"content": "查到了。"})

        with patch("shared.providers.wire.chat", chat):
            self.assertEqual(
                await collect(llm.reply(None, [dict(role="user", content="查询")], "companion")),
                ["查到了。"],
            )
        self.assertEqual(len(count), 2)

    async def test_asr_final_once(self):
        with patch(
            "shared.providers.wire.recognize",
            lambda *_: values(("partial", "一"), ("final", "一个"), ("final", "一个")),
        ):
            self.assertEqual(
                await collect(asr.transcribe(None, values())),
                [("partial", "一"), ("final", "一个")],
            )

    async def test_cancel(self):
        async def stuck(*_):
            await asyncio.sleep(10)
            yield b"x"

        with patch("shared.providers.wire.synthesize", stuck):
            job = asyncio.create_task(collect(tts.pcm(None, "短句")))
            await asyncio.sleep(0)
            job.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await job

    def test_cross_packet(self):
        audio = Packetizer()
        self.assertEqual(audio.feed(b"0" * 959), [])
        self.assertEqual(audio.feed(b"123"), [b"0" * 959 + b"1"])
        self.assertEqual(audio.finish(), [b"23"])
        with self.assertRaises(ProviderError):
            audio = Packetizer()
            audio.feed(b"RI")
            audio.feed(b"FF")

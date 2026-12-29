"""Offline checks for the only history allowed to reach the next request."""

import asyncio
import json
import unittest

from shared.cancellation import CancellationScope
from shared.history import History


def receipt(segment=1, samples=480, **changes):
    payload = dict(
        output_id="voice",
        segment_id=segment,
        played_samples_24k=samples,
        alignment="segment",
        complete=True,
    )
    payload.update(changes)
    return payload


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.h = History()
        self.assertTrue(self.h.user(1, "今天有点累"))
        self.assertTrue(self.h.segment(1, "voice", 1, "听起来挺累的。", 480))
        self.assertTrue(self.h.segment(1, "voice", 2, "想聊聊吗？", 700))

    def test_cut_stops_at_reliable_prefix(self):
        self.assertEqual(self.h.revision, 1)
        self.assertTrue(self.h.ack(1, receipt()))
        self.assertTrue(self.h.ack(1, receipt(2, 233, complete=False)))
        self.assertFalse(self.h.ack(1, receipt(2, 230, complete=False)))
        self.assertTrue(self.h.cancel("voice"))
        self.assertFalse(self.h.ack(1, receipt(2, 700)))
        self.assertFalse(self.h.segment(1, "voice", 3, "迟到", 123))
        self.assertEqual(self.h.revision, 2)
        self.assertEqual(
            self.h.messages,
            [
                {"role": "user", "content": "今天有点累"},
                {"role": "assistant", "content": "听起来挺累的。"},
            ],
        )

    def test_ack_is_contiguous_bounded_and_typed(self):
        for payload in [
            receipt(2, 700),
            receipt(3),
            receipt(samples=481),
            receipt(samples=100),
            receipt(samples=-1),
            receipt(samples=True),
            receipt(samples=480.0),
            receipt(output_id="other"),
            receipt(alignment="unknown"),
            receipt(segment=True),
            receipt(complete=1),
            receipt(text="untrusted"),
            None,
            {},
        ]:
            with self.subTest(payload=payload):
                self.assertFalse(self.h.ack(1, payload))
                self.assertEqual(self.h.revision, 1)
        self.assertFalse(self.h.ack(True, receipt()))
        self.assertTrue(self.h.ack(1, receipt()))
        self.assertFalse(self.h.ack(1, receipt()))
        self.assertTrue(self.h.ack(1, receipt(2, 700)))
        self.assertEqual(self.h.messages[-1]["content"], "听起来挺累的。想聊聊吗？")
        self.assertEqual(self.h.revision, 3)

    def test_stale_turn_or_wrong_output_never_appends(self):
        self.assertFalse(self.h.user(1, "重复"))
        self.assertFalse(self.h.user(2, " "))
        self.assertFalse(self.h.segment(1, "voice", 2, "错", 700))
        self.assertFalse(self.h.segment(1, "other", 3, "错", 700))
        self.assertFalse(self.h.segment(1, "voice", 4, "错", 700))
        self.assertFalse(self.h.segment(1, "voice", 3, "错", 0))
        self.assertTrue(self.h.user(2, "你刚才说到哪了"))
        self.assertFalse(self.h.ack(1, receipt()))
        self.assertFalse(self.h.ack(2, receipt()))
        self.assertFalse(self.h.segment(1, "voice", 3, "错", 20))
        self.assertEqual(self.h.revision, 2)
        self.assertTrue(all(m["role"] == "user" for m in self.h.messages))

    def test_clear_and_handoff_are_independent(self):
        self.assertTrue(self.h.ack(1, receipt()))
        copy = History(json.loads(json.dumps(self.h.messages)), self.h.revision)
        self.h.clear()
        self.assertEqual(self.h.messages, [])
        self.assertFalse(self.h.ack(1, receipt(2, 700)))
        self.assertFalse(self.h.user(1, "迟到"))
        self.assertTrue(self.h.user(2, "新问题"))
        self.assertTrue(copy.user(1, "追问"))
        outside = copy.messages
        outside[0]["content"] = "篡改"
        self.assertEqual(copy.messages[0]["content"], "今天有点累")
        self.assertEqual(copy.revision, 3)

    def test_cancel_before_first_audio_drops_late_generation(self):
        self.h.user(2, "等一下")
        self.assertTrue(self.h.cancel("next"))
        self.assertFalse(self.h.segment(2, "next", 1, "迟到", 480))
        self.assertFalse(self.h.ack(2, receipt(output_id="next")))
        self.assertEqual(self.h.revision, 2)

    def test_limit_uses_turns_and_keeps_pairs(self):
        self.h.ack(1, receipt())
        for i in range(2, 15):
            self.h.user(i, str(i))
        self.assertEqual(len(self.h.messages), 12)
        self.assertEqual(self.h.messages[0], {"role": "user", "content": "3"})

    def test_handoff_rejects_system_prompts_and_tools(self):
        for role in ["system", "tool", "assistant"]:
            with self.assertRaises(ValueError):
                History([dict(role=role, content="外部内容")])


class CancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_waits_for_jobs_and_blocks_new_work(self):
        scope = CancellationScope()
        released = asyncio.Event()

        async def wait():
            try:
                await asyncio.Event().wait()
            finally:
                released.set()

        job = scope.spawn(wait())
        await asyncio.sleep(0)
        await asyncio.gather(scope.cancel(), scope.cancel())
        self.assertTrue(job.cancelled())
        self.assertTrue(released.is_set())
        with self.assertRaises(asyncio.CancelledError):
            scope.spawn(wait())

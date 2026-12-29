import unittest

from shared.zh_chunker import Chunker


class ChunkerTest(unittest.TestCase):
    def test_stream_safe(self):
        message = "嗯，[MOTION:empathetic,-12,8]我知道了，**这事**还好。[说明](https://example.org/secret)🙂"
        for parts in [[message], list(message)]:
            c = Chunker()
            out = [s for piece in parts for s in c.feed(piece)] + c.finish()
            self.assertEqual("".join(out), "嗯，我知道了，这事还好。说明")
            self.assertEqual(len(c.motions), 1)
            self.assertEqual(c.finish(), [])

    def test_short_then_long(self):
        c = Chunker()
        self.assertEqual(c.feed("嗯，"), [])
        self.assertEqual(c.feed("让我听你说，"), ["嗯，让我听你说，"])
        self.assertEqual(c.feed("雨停了。"), [])
        self.assertEqual(
            c.feed("我们今天不如一起出去走一走看看风景。"),
            ["雨停了。我们今天不如一起出去走一走看看风景。"],
        )
        self.assertEqual(c.finish(), [])

    def test_flush_cancel_empty_and_discard(self):
        self.assertEqual(Chunker().finish(), [])
        c = Chunker()
        self.assertEqual(c.feed("好的[MOT"), [])
        self.assertEqual(c.finish(), ["好的"])
        self.assertEqual(c.dropped, 1)
        c = Chunker()
        c.feed("[MOTION:happy,1,2]好的")
        c.cancel()
        self.assertEqual(c.feed("后来。") + c.finish(), [])
        self.assertEqual(c.motions, [])

    def test_clean_urls_and_markdown(self):
        c = Chunker()
        text = "# **文字** <b>提示</b> [普通]，详情 https://example.org/private?q=3。"
        out = "".join(s for ch in text for s in c.feed(ch)) + "".join(c.finish())
        self.assertIn("[普通]", out)
        for unwanted in ["#", "**", "<b>", "http", "private", "example"]:
            self.assertNotIn(unwanted, out)
        self.assertEqual(Chunker().feed("[MOTION:bad,x,3]"), [])

    def test_link_near_segment_boundary(self):
        for i in range(50, 60):
            c = Chunker()
            text = "花" * i + "https://example.org/secret。尾声"
            output = [part for ch in text for part in c.feed(ch)] + c.finish()
            self.assertNotIn("secret", "".join(output))
            self.assertTrue("".join(output).endswith("尾声"))

    def test_numeric_boundary(self):
        for value in (
            "2026年12月29日",
            "2026-12-29",
            "1234567890123",
            "6.022",
            "12:34",
            "12,345.67",
        ):
            text = "花" * 53 + value + "是以上的数字。"
            c = Chunker()
            out = [s for ch in text for s in c.feed(ch)] + c.finish()
            self.assertEqual("".join(out), text)
            self.assertTrue(any(value in part for part in out), out)

    def test_hard_limit_and_normal_end(self):
        c = Chunker()
        out = c.feed("春" * 260)
        self.assertTrue(out)
        out += c.finish()
        self.assertLessEqual(max(map(len, out)), 64)
        self.assertEqual("".join(out), "春" * 260)
        c = Chunker()
        self.assertEqual(c.feed("好的") + c.finish(), ["好的"])

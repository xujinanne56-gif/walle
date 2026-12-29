"""Only bundled project facts can be read, never model-provided paths or commands."""

import json
import unittest

from shared.policy import policy, prompt
from shared.tools import TOOL, lookup_knowledge, validate_call


class KnowledgeTests(unittest.TestCase):
    def test_tool_contract(self):
        self.assertEqual(TOOL["type"], "function")
        fn = TOOL["function"]
        self.assertEqual(fn["name"], "lookup_knowledge")
        self.assertFalse(fn["parameters"]["additionalProperties"])
        self.assertEqual(fn["parameters"]["required"], ["query"])
        self.assertEqual(
            validate_call(fn["name"], '{"query":"  瓦力怎么处理语音？ "}'), "瓦力怎么处理语音？"
        )

    def test_reject_names_and_malformed_arguments(self):
        for name, args in [
            ("save", '{"query":"录音"}'),
            ("lookup_knowledge", "null"),
            ("lookup_knowledge", '{"query":'),
            ("lookup_knowledge", "[]"),
            ("lookup_knowledge", '{"query":true}'),
            ("lookup_knowledge", "{}"),
            ("lookup_knowledge", '{"query":"查一查","path":"walle.md"}'),
            ("lookup_knowledge", '{"query":"a","query":"b"}'),
            ("lookup_knowledge", None),
            ("lookup_knowledge", "[" * 1600),
        ]:
            with self.subTest(name=name, args=args), self.assertRaises(ValueError):
                validate_call(name, args)

    def test_direct_queries_obey_the_same_guards(self):
        for q in [
            "",
            "   ",
            "声" * 81,
            "a\x00b",
            "../walle.md",
            "/etc/passwd",
            "file:///tmp/data",
            "C:\\Users\\name",
            "https://example.org",
            ".env",
            "..",
            "录音\n其他内容",
            "．．／walle.md",
        ]:
            with self.subTest(query=q):
                with self.assertRaises(ValueError):
                    lookup_knowledge(q)
                with self.assertRaises(ValueError):
                    validate_call("lookup_knowledge", json.dumps({"query": q}))

    def test_search_is_bounded_and_explicit_about_misses(self):
        hits = lookup_knowledge("瓦力会把录音保存在哪里？")
        self.assertGreater(len(hits), 0)
        self.assertLessEqual(len(hits), 3)
        self.assertEqual(hits[0]["id"], "privacy")
        for hit in hits:
            self.assertEqual(hit.keys(), {"id", "title", "snippet"})
            self.assertLessEqual(len(hit["snippet"]), 180)
        self.assertIn("百炼", hits[0]["snippet"])
        self.assertTrue(lookup_knowledge("WebRTC"))
        self.assertEqual(lookup_knowledge("窗台上的花要怎么浇水"), [])
        self.assertEqual(lookup_knowledge("我的个人密码是什么"), [])
        hits[0]["snippet"] = "已篡改"
        self.assertNotIn("已篡改", lookup_knowledge("录音")[0]["snippet"])


class PolicyTests(unittest.TestCase):
    def test_two_modes_and_no_shared_mutation(self):
        expected = {"fast_qa": (0.5, 0.15, 1.2), "companion": (0.72, 0.32, 2.5)}
        for preset, values in expected.items():
            result = policy(preset)
            self.assertEqual(
                tuple(result[k] for k in ("threshold", "min_delay", "max_silence")), values
            )
            result.clear()
            self.assertTrue(policy(preset))
            self.assertIn("中文", prompt(preset))
            self.assertIn("资料", prompt(preset))
        self.assertNotEqual(prompt("fast_qa"), prompt("companion"))
        for function in (policy, prompt):
            with self.assertRaises(ValueError):
                function("unknown")

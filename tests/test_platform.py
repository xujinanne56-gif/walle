import unittest
from probes.platform_check import inspect


class RuntimeChecks(unittest.TestCase):
    def test_expected_local_environment(self):
        actual = inspect()
        self.assertEqual(actual["architecture"], "x86_64")
        self.assertEqual(actual["platform"], "Darwin")
        self.assertTrue(actual["python"].startswith("3.11."))
        self.assertTrue(all(actual["environments"].values()))

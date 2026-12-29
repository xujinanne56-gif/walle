import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from gateway.leases import Fault, Leases


def params(i="abc", **kw):
    return dict(framework="pipecat", preset="companion", muted=False, request_id=str(i), **kw)


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.time = 1
        self.pool = Leases(clock=lambda: self.time)

    def take(self, i="abc", who="device", **kw):
        return self.pool.create(who, params(i, **kw))

    def test_exclusive(self):
        def attempt(i):
            try:
                return self.take(i).sid
            except Fault as e:
                return e.status

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(attempt, range(16)))
        self.assertEqual(results.count(409), 15)

    def test_owner(self):
        s = self.take()
        self.assertIs(self.take(), s)
        for who, sid in [("other", s.sid), ("device", "old")]:
            with self.assertRaises(Fault):
                self.pool.get(who, sid)
        self.time += 16
        with self.assertRaises(Fault):
            self.pool.heartbeat("device", s.sid)
        self.pool.reap()
        self.assertNotEqual(self.take("new").sid, s.sid)

    def test_close_handoff(self):
        s = self.take()
        s.history.user(1, "测试")
        result = self.pool.close("device", s.sid, "switch")
        self.assertEqual(result, self.pool.close("device", s.sid, "switch"))
        self.assertFalse(s.history.messages)
        token = result["handoff_id"]
        with self.assertRaises(Fault):
            self.take("2", "foreign", handoff_id=token)
        new = self.take("2", handoff_id=token)
        self.assertEqual(new.history.messages[-1]["content"], "测试")
        self.pool.close("device", new.sid, "end")
        self.assertFalse(new.history.messages)
        with self.assertRaises(Fault):
            self.take("3", handoff_id=token)

    def test_expired_handoff(self):
        s = self.take()
        h = self.pool.close("device", s.sid, "switch")["handoff_id"]
        self.time += 61
        with self.assertRaises(Fault):
            self.take("2", handoff_id=h)

    def test_no_release_without_worker_exit(self):
        s = self.take()
        s.worker = Mock()
        s.worker.stop.return_value = False
        self.assertFalse(self.pool.close("device", s.sid, "end")["closed"])
        with self.assertRaises(Fault):
            self.take("2")
        s.worker.stop.return_value = True
        self.pool.reap()
        self.assertIsNotNone(self.take("2"))

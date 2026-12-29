import json
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from gateway.auth import issue_code
from tests import test_gateway


class Access(unittest.TestCase):
    setUpClass = classmethod(test_gateway.ServerTests.setUpClass.__func__)
    tearDownClass = classmethod(test_gateway.ServerTests.tearDownClass.__func__)

    def call(self, path, body=None, **headers):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Origin": self.origin, "Content-Type": "application/json", **headers}
        c.request(
            "POST" if body is not None else "GET",
            "/api/v1/" + path,
            json.dumps(body) if body is not None else None,
            h,
        )
        r = c.getresponse()
        result = (r.status, json.loads(r.read()), r.getheader("Set-Cookie", "").split(";")[0])
        c.close()
        return result

    def test_protection(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d, patch("gateway.auth.CODE", Path(d) / "otp"):
            data = dict(framework="pipecat", preset="companion", muted=False, request_id="one")
            self.assertEqual(self.call("capabilities")[0], 401)
            self.assertEqual(self.call("sessions", data)[0], 401)
            code = issue_code()
            self.assertEqual(
                self.call("pair", {"code": code}, Origin="http://example.com")[0], 403
            )
            status, pair, cookie = self.call("pair", {"code": code})
            self.assertEqual(status, 200)
            self.assertEqual(self.call("pair", {"code": code})[0], 401)
            self.assertEqual(self.call("sessions", data, Cookie=cookie)[0], 403)
            h = {"Cookie": cookie, "X-CSRF-Token": pair["csrf_token"]}
            self.assertEqual(self.call("sessions", dict(data, extra=1), **h)[0], 422)
            self.assertEqual(self.call("sessions", data, **h)[0], 503)
            self.assertEqual(self.call("capabilities", Cookie=cookie)[0], 200)

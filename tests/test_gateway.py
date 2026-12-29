import json
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from gateway.server import Gateway, Handler
from gateway.status import snapshot
from shared.providers.bailian import MANDATORY, missing_config


class DiagnosticTests(unittest.TestCase):
    def test_missing_config(self):
        self.assertEqual(missing_config({}), list(MANDATORY))
        for i, name in enumerate(MANDATORY):
            self.assertEqual(missing_config({name: True}), [k for k in MANDATORY if k != name])
        self.assertEqual(missing_config(dict.fromkeys(MANDATORY, "")), list(MANDATORY))

    def test_config_does_not_imply_success(self):
        with patch("shared.providers.bailian.missing_config", return_value=[]), patch(
            "shared.providers.bailian.diagnostics", return_value={}
        ):
            data = snapshot()
            self.assertFalse(data["missing"])
            for k in ("asr", "llm", "tts"):
                self.assertEqual(data["components"][k]["status"], "未接通")


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Gateway(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_port
        cls.origin = f"http://127.0.0.1:{cls.port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, path, payload=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Origin": self.origin, "Content-Type": "application/json"}
        h.update(headers or {})
        if payload is None:
            c.request("GET", path, headers=h)
        else:
            c.request("POST", path, json.dumps(payload), headers=h)
        resp = c.getresponse()
        data = resp.read().decode()
        self.assertIn("no-store", resp.headers["Cache-Control"])
        c.close()
        return resp.status, data

    def test_page_and_isolation(self):
        code, page = self.request("/")
        self.assertEqual(code, 200)
        self.assertIn("瓦力语音", page)
        for p in ["/logs/", "/gateway/server.py", "/../DELIVERY.md", "/%2e%2e/.git/config"]:
            self.assertEqual(self.request(p)[0], 404)

    def test_status(self):
        code, raw = self.request("/api/status")
        self.assertEqual(code, 200)
        components = json.loads(raw)["components"]
        self.assertEqual(
            set(components),
            set("web gateway livekit pipecat vad livekit_turn pipecat_turn asr llm tts".split()),
        )
        for name in ("web", "gateway"):
            self.assertEqual(components[name]["status"], "已接通")
        for name in ("livekit", "pipecat"):
            self.assertNotEqual(components[name]["status"], "已接通")

    def test_preflight(self):
        with patch(
            "shared.providers.bailian.missing_config", return_value=list(MANDATORY)
        ), patch.object(self.server.app.auth, "check", return_value=("local", "csrf")):
            for framework in ("livekit", "pipecat"):
                payload = dict(
                    framework=framework, preset="companion", muted=False, request_id="test-abc"
                )
                code, raw = self.request("/api/v1/sessions", payload)
                data = json.loads(raw)
                self.assertEqual(code, 503)
                self.assertEqual(data["code"], "CONFIG_MISSING")
                self.assertEqual(data["missing"], list(MANDATORY))
                self.assertIn(framework, data["blockers"])
                self.assertNotIn("session_id", data)

    def test_origin_and_validation(self):
        self.assertEqual(self.request("/api/status", headers={"Host": "invalid.test"})[0], 403)
        self.assertEqual(
            self.request("/api/v1/sessions", {}, {"Origin": "https://other.test"})[0], 403
        )
        self.assertEqual(self.request("/api/v1/sessions", {})[0], 401)
        self.assertEqual(self.request("/api/v1/sessions", [1])[0], 422)

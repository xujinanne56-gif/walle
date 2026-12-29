import unittest

from gateway.status import ASSETS, WEB


class Page(unittest.TestCase):
    def test_assets(self):
        for name in [
            "playout.js",
            "meter.js",
            "adapters/pipecat.js",
            "session.js",
            "events.js",
            "app.js",
            "manifest.webmanifest",
        ]:
            self.assertIn(name, ASSETS)
            self.assertTrue((WEB / name).is_file())

    def test_privacy(self):
        html = (WEB / "index.html").read_text()
        self.assertIn("北京百炼", html.split("<aside>")[0])
        for f in WEB.rglob("*.js"):
            js = f.read_text()
            for forbidden in [
                "speechSynthesis",
                "localStorage",
                "indexedDB",
                "DASHSCOPE_API_KEY",
                "maas.aliyuncs.com",
                "MediaRecorder",
            ]:
                self.assertNotIn(forbidden, js)

    def test_can_end_without_status(self):
        js = (WEB / "voice.js").read_text().split("$('#call').onclick=", 1)[1]
        self.assertLess(js.index("return closeSafely('end')"), js.index("!data?.pairing_required"))

    def test_commits_require_gateway_confirmation(self):
        js = (WEB / "events.js").read_text()
        self.assertIn("p.accepted", js)
        self.assertNotIn("confirmed=payload.segment_id", js)

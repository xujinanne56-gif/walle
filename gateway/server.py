"""Loopback-only gateway. No direct media or cloud access."""

import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .app import ERRORS, App, Fault, ident
from .status import ASSETS, WEB, refresh, snapshot


class Gateway(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.app = App()

    def service_actions(self):
        self.app.pool.reap()

    def handle_error(self, *args):
        pass  # Never log request objects or peer addresses.


class Handler(BaseHTTPRequestHandler):
    server_version = "WalleGateway/1"
    sys_version = ""
    timeout = 5

    def log_message(self, *args):
        pass  # No paths, credentials, payloads, cookies or user identifiers.

    def reply(self, status, data, content_type="application/json", cookie=None):
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.send_header("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
        if cookie:
            self.send_header(
                "Set-Cookie",
                f"walle_session={cookie}; Path=/api/v1; HttpOnly; SameSite=Strict; Max-Age=3600",
            )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def allowed(self):
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        if host not in {
            f"{name}:{self.server.server_port}" for name in ("localhost", "127.0.0.1")
        }:
            return False
        return (origin is None and self.command != "POST") or origin == f"http://{host}"

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {"code": "FORBIDDEN"})
        url = urlsplit(self.path)
        if url.path.startswith("/api/v1/"):
            return self.api(url.path[8:])
        if url.path == "/api/status":
            refresh(url.query == "refresh=1")
            return self.reply(200, snapshot())
        name = "index.html" if url.path == "/" else url.path.removeprefix("/")
        if name in ASSETS:
            try:
                return self.reply(
                    200, (WEB / name).read_bytes(), mimetypes.guess_type(name)[0] or "text/plain"
                )
            except FileNotFoundError:
                pass
        self.reply(404, {"code": "NOT_FOUND"})

    do_HEAD = do_GET

    def do_POST(self):
        if not self.allowed():
            return self.reply(403, {"code": "FORBIDDEN"})
        if not self.path.startswith("/api/v1/"):
            return self.reply(404, {"code": "NOT_FOUND"})
        self.api(self.path[8:])

    def api(self, path):
        body = None
        try:
            if self.command == "POST":
                size = int(self.headers.get("Content-Length", "0"))
                limit = 65536 if path.endswith("/offer") else 4096
                if (
                    not 0 < size <= limit
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("Transfer-Encoding")
                    or len(self.headers.get_all("Content-Length")) != 1
                ):
                    raise ValueError
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
            status, data, *cookie = self.server.app.dispatch(path, self.headers, body)
            return self.reply(status, data, cookie=cookie[0] if cookie else None)
        except (ValueError, RecursionError, Fault) as err:
            if not isinstance(err, Fault):
                err = Fault(422, "INVALID_REQUEST")
            rid = body.get("request_id") if isinstance(body, dict) else None
            self.reply(
                err.status,
                dict(
                    code=err.code,
                    message=ERRORS.get(err.code, "请求失败"),
                    retryable=err.status in (409, 429, 503),
                    request_id=rid if ident(rid) else None,
                ),
            )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8791)
    port = parser.parse_args().port
    if port in {8788, 5001, 8768, 8790, 5000, 7000}:
        parser.error("reserved port")
    with Gateway(("127.0.0.1", port), Handler) as server:
        refresh()
        print(f"瓦力语音 http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

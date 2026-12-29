"""Local terminal pairing, one redemption. No HTTP route can issue codes."""

import os
import secrets
import threading
import time
from hashlib import sha256
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from .leases import Fault

CODE = Path(__file__).resolve().parents[1] / ".runtime/pair.sha256"
_lock = threading.Lock()


def issue_code():
    code = f"{secrets.randbelow(100_000_000):08d}"
    CODE.parent.mkdir(exist_ok=True)
    tmp = CODE.with_suffix("." + secrets.token_hex(6))
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        out.write(sha256(code.encode()).hexdigest())
    os.replace(tmp, CODE)
    return code


class Auth:
    def __init__(self):
        self.tokens = {}
        self.failures = []

    def pair(self, code):
        with _lock:
            now = time.time()
            self.failures = [t for t in self.failures if t > now - 60]
            if len(self.failures) >= 6:
                raise Fault(429, "LIMIT")
            try:
                valid = 0 <= now - CODE.stat().st_mtime < 120 and secrets.compare_digest(
                    CODE.read_text(), sha256(code.encode()).hexdigest()
                )
            except OSError:
                valid = False
            if not valid:
                self.failures.append(now)
                raise Fault(401, "PAIR_REQUIRED")
            CODE.unlink()
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
            self.tokens[token] = (csrf, now + 3600)
            return token, csrf

    def check(self, headers, write=False):
        cookies = SimpleCookie()
        try:
            cookies.load(headers.get("Cookie", ""))
        except CookieError:
            raise Fault(401, "PAIR_REQUIRED")
        value = cookies.get("walle_session")
        token = value.value if value else ""
        with _lock:
            self.tokens = {k: v for k, v in self.tokens.items() if v[1] > time.time()}
            if token not in self.tokens:
                raise Fault(401, "PAIR_REQUIRED")
            csrf = self.tokens[token][0]
        if write and not secrets.compare_digest(
            csrf.encode(), headers.get("X-CSRF-Token", "").encode()
        ):
            raise Fault(403, "FORBIDDEN")
        return token, csrf

"""One streaming cleaner and segmenter per model reply. Never flush after cancellation."""

import re
import unicodedata

from .motion import MotionFilter

_STRONG = "！？。；!?;\n"
_WEAK = "，、：,:"
_NUMERIC_END = re.compile(r"[0-9][0-9年月日时分秒,./:%+-]*$")
_URL_END = "。，、！？；：）】」"


class Chunker:
    def __init__(self):
        self._filter = MotionFilter()
        self.motions = self._filter.motions
        self._buf = ""
        self._first = True
        self._done = False
        self._label = self._scheme = ""
        self._link_depth = 0
        self._url = self._tag = False

    @property
    def dropped(self):
        return self._filter.dropped

    def _clean(self, text):
        """Keep link labels, consume targets without buffering URLs or HTML."""
        for ch in text:
            if self._link_depth:
                self._link_depth += (ch == "(") - (ch == ")")
                continue
            if self._tag:
                self._tag = ch != ">"
                continue
            if self._url:
                if ch not in _URL_END and not ch.isspace():
                    continue
                self._url = False
            if ch == "<":
                self._tag = True
                continue
            if ch in "*#_`~|":
                continue
            if ch != "\n" and unicodedata.category(ch)[0] in ("C", "S", "M"):
                continue
            if self._label.endswith("]"):
                label, self._label = self._label, ""
                if ch == "(":
                    self._link_depth = 1
                    yield from label[1:-1]
                    continue
                yield from label
            if self._label or ch == "[":
                yield from self._scheme
                self._scheme = ""
                self._label += ch
                if len(self._label) > 128:
                    yield from self._label
                    self._label = ""
                continue
            # Retain protocol prefixes until resolved, even across a length cut.
            self._scheme += ch
            while self._scheme:
                prefix = self._scheme.lower()
                if prefix in ("http:", "https:", "www."):
                    self._scheme = ""
                    self._url = True
                    break
                if any(scheme.startswith(prefix) for scheme in ("http:", "https:", "www.")):
                    break
                yield self._scheme[0]
                self._scheme = self._scheme[1:]

    def _take(self, limit=None):
        text, self._buf = self._buf[:limit].strip(), self._buf[limit:] if limit is not None else ""
        if any(c.isalnum() for c in text):
            self._first = False
            return [text]
        return []

    def _split(self, chars):
        chunks = []
        for ch in chars:
            self._buf += ch
            n = sum(c.isalnum() for c in self._buf)
            if ch in ",:" and self._buf[-2:-1].isdigit():
                continue
            if (ch in _STRONG and n >= (6 if self._first else 18)) or (
                ch in _WEAK and n >= (6 if self._first else 42)
            ):
                chunks.extend(self._take())
            elif n >= 56 or len(self._buf) >= 128:
                # Keep the trailing number (including date/decimal separators) intact.
                number = _NUMERIC_END.search(self._buf)
                if number:
                    if number.start():
                        chunks.extend(self._take(number.start()))
                    elif len(self._buf) > 256:
                        raise ValueError("numeric token too long")
                else:
                    chunks.extend(self._take())
        return chunks

    def feed(self, delta: str) -> list[str]:
        if self._done:
            return []
        return self._split(self._clean(self._filter.feed(delta)))

    def finish(self) -> list[str]:
        if self._done:
            return []
        self._done = True
        self._filter.finish()
        chunks = self._split(self._scheme + self._label)
        self._scheme = self._label = ""
        return chunks + self._take()

    def cancel(self):
        self._done = True
        self._buf = self._scheme = self._label = ""
        self._filter.finish()
        self.motions.clear()

"""Incremental parsing for the allowlisted, display-only motion directive."""

import re

_TAG = re.compile(r"\[MOTION:(neutral|happy|empathetic|curious),([+-]?[0-9]+),([+-]?[0-9]+)\]")
_PREFIX = "[MOTION"


class MotionFilter:
    def __init__(self):
        self.motions = []
        self.dropped = 0
        self._pending = ""
        self._discarding = False

    def feed(self, delta: str) -> str:
        plain = []
        for char in delta:
            if self._discarding:
                if char == "]":
                    self._discarding = False
                continue
            if not self._pending and char != "[":
                plain.append(char)
                continue
            self._pending += char
            if len(self._pending) <= len(_PREFIX) and not _PREFIX.startswith(
                self._pending.upper()
            ):
                # Preserve ordinary brackets; a new [ can start a directive.
                if char == "[":
                    plain.append(self._pending[:-1])
                    self._pending = "["
                else:
                    plain.append(self._pending)
                    self._pending = ""
            elif len(self._pending) > 64:
                self._pending = ""
                self._discarding = char != "]"
                self.dropped += 1
            elif char == "]":
                match = _TAG.fullmatch(self._pending)
                if match:
                    expression, pitch, yaw = match.groups()
                    self.motions.append(
                        dict(
                            eye_expression=expression,
                            head_pitch_deg=max(-15, min(15, int(pitch))),
                            head_yaw_deg=max(-25, min(25, int(yaw))),
                        )
                    )
                else:
                    self.dropped += 1
                self._pending = ""
        return "".join(plain)

    def finish(self) -> str:
        if self._pending:
            self.dropped += 1
        self._pending = ""
        self._discarding = False
        return ""

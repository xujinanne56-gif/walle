import time


class Timing:
    def __init__(self):
        self.start = time.monotonic()
        self.values = {}

    def mark(self, name):
        if name not in ("turn", "asr", "llm", "tts", "frame", "tool"):
            raise ValueError("unknown stage")
        self.values.setdefault(name, round((time.monotonic() - self.start) * 1000))
        return self.values[name]

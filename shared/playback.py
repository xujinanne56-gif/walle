"""One output per user turn. A receipt can identify a segment but never supply its text."""

from collections import deque
from dataclasses import dataclass


@dataclass(slots=True)
class Segment:
    text: str
    samples: int
    played: int = 0


class Playback:
    FIELDS = {"output_id", "segment_id", "played_samples_24k", "alignment", "complete"}

    def __init__(self, output_id: str):
        self.output_id = output_id
        self.pending = deque()
        self.committed = 0
        self.characters = 0

    def register(self, segment_id, text, samples):
        if (
            type(segment_id) is not int
            or segment_id != self.committed + len(self.pending) + 1
            or not isinstance(text, str)
            or not text.strip()
            or self.characters + len(text) > 4096
            or type(samples) is not int
            or not 0 < samples <= 24_000 * 120
        ):
            return False
        self.pending.append(Segment(text, samples))
        self.characters += len(text)
        return True

    def advance(self, payload):
        """Return None on rejection, '' for partial progress, or a whole trusted sentence."""
        if not self.pending or not isinstance(payload, dict) or payload.keys() != self.FIELDS:
            return None
        if (
            payload["output_id"] != self.output_id
            or payload["alignment"] != "segment"
            or type(payload["segment_id"]) is not int
            or payload["segment_id"] != self.committed + 1
            or type(payload["complete"]) is not bool
        ):
            return None
        current = self.pending[0]
        played = payload["played_samples_24k"]
        if type(played) is not int or not current.played <= played <= current.samples:
            return None
        if not payload["complete"]:
            if played == current.played:
                return None
            current.played = played
            return ""
        if played != current.samples:
            return None
        self.committed += 1
        return self.pending.popleft().text

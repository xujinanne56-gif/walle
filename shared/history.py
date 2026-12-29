"""In-memory gateway ledger. Its owner serializes updates together with lease changes."""

from .playback import Playback


class History:
    MAX_TURNS = 12

    def __init__(self, messages=None, revision=0):
        if type(revision) is not int or revision < 0:
            raise ValueError("invalid history revision")
        self.revision = revision
        self._messages = []
        self._turn = 0
        self._cancelled = set()
        self._active = False
        self._output = None
        # A handoff carries confirmed messages only. A new transport starts its own turn IDs.
        for message in messages or ():
            if (
                not isinstance(message, dict)
                or message.keys() != {"role", "content"}
                or message["role"] not in ("user", "assistant")
                or not self._valid_text(message["content"])
            ):
                raise ValueError("invalid handoff message")
            if message["role"] == "assistant" and (
                not self._messages or self._messages[-1]["role"] != "user"
            ):
                raise ValueError("unpaired assistant message")
            self._messages.append(message.copy())
        self._trim()

    @staticmethod
    def _valid_text(text):
        return isinstance(text, str) and 0 < len(text) <= 4096 and bool(text.strip())

    @property
    def messages(self):
        return [m.copy() for m in self._messages]

    def _trim(self):
        starts = [i for i, m in enumerate(self._messages) if m["role"] == "user"]
        if len(starts) > self.MAX_TURNS:
            del self._messages[: starts[-self.MAX_TURNS]]

    def user(self, turn, text):
        if type(turn) is not int or turn <= self._turn or not self._valid_text(text):
            return False
        self._turn = turn
        self._cancelled.clear()
        self._active = True
        self._output = None
        self._messages.append({"role": "user", "content": text.strip()})
        self._trim()
        self.revision += 1
        return True

    def segment(self, turn, output_id, segment_id, text, samples):
        if (
            not self._active
            or type(turn) is not int
            or turn != self._turn
            or not isinstance(output_id, str)
            or not 0 < len(output_id) <= 128
            or output_id in self._cancelled
        ):
            return False
        output = self._output or Playback(output_id)
        if output.output_id != output_id or not output.register(segment_id, text, samples):
            return False
        self._output = output
        return True

    def ack(self, turn, payload):
        if not self._output or type(turn) is not int or turn != self._turn:
            return False
        text = self._output.advance(payload)
        if text is None:
            return False
        if text:
            if self._messages[-1]["role"] == "user":
                self._messages.append({"role": "assistant", "content": text})
            else:
                self._messages[-1]["content"] += text
            self.revision += 1
        return True

    def cancel(self, output_id):
        if (
            not self._active
            or not isinstance(output_id, str)
            or not 0 < len(output_id) <= 128
            or output_id in self._cancelled
        ):
            return False
        if self._output is None:
            # A cancellation can beat the first completed synthesis task.
            self._cancelled.add(output_id)
            return True
        if self._output.output_id != output_id:
            return False
        self._active = False
        self._output = None
        return True

    def clear(self):
        # Retain the turn counter to reject stale worker events after history.clear.
        self._active = False
        self._output = None
        self._cancelled.clear()
        if self._messages:
            self._messages.clear()
            self.revision += 1

"""PCM16LE audio only. Source coordinates never include fill silence."""

from .providers.bailian import ProviderError


class Packetizer:
    def __init__(self, rate=24000):
        if rate not in (16000, 24000):
            raise ValueError("sample rate")
        self.width = 2 * rate // 50
        self.buf = bytearray()
        self.first = True

    def feed(self, data):
        self.buf.extend(data)
        if self.first and len(self.buf) >= 4:
            if self.buf.startswith((b"RIFF", b"OggS", b"fLaC", b"ID3", b"FORM", b"caff")):
                raise ProviderError("PROTOCOL")
            self.first = False
        n = len(self.buf) // self.width * self.width
        out = [bytes(self.buf[k : k + self.width]) for k in range(0, n, self.width)]
        del self.buf[:n]
        return out

    def finish(self):
        if len(self.buf) % 2:
            raise ProviderError("PROTOCOL")
        out = [bytes(self.buf)] if self.buf else []
        self.buf.clear()
        return out

"""In-memory PCM16LE boundaries for the Beijing cascade probe (mono audio)."""

import math
import sys
from array import array
from collections.abc import Iterable, Iterator


def _check_header(pcm):
    if pcm.startswith(
        (
            b"RIFF",
            b"RIFX",
            b"RF64",
            b"FORM",
            b"OggS",
            b"fLaC",
            b"ID3",
            b"caff",
            b".snd",
            b"\x1a\x45\xdf\xa3",
        )
    ):
        raise ValueError("expected raw PCM, received an audio container")


def pcm16_frames(chunks: Iterable[bytes], rate: int = 24000) -> Iterator[bytes]:
    """Reassemble 20 ms frames across arbitrary packet splits. Never pad the tail."""
    if rate not in (16000, 24000):
        raise ValueError("expected 16 or 24 kHz")
    width = rate // 50 * 2
    pending = bytearray()
    first = True
    for chunk in chunks:
        pending.extend(chunk)
        if first and len(pending) >= 4:
            _check_header(pending)
            first = False
        offset = 0
        while len(pending) - offset >= width:
            yield bytes(pending[offset : offset + width])
            offset += width
        del pending[:offset]
    if len(pending) % 2:
        raise ValueError("incomplete PCM16 sample")
    if pending:
        yield bytes(pending)


def _samples(pcm):
    _check_header(pcm)
    data = array("h", pcm)
    if sys.byteorder != "little":
        data.byteswap()
    return data


def summary(pcm: bytes) -> dict:
    """Report only numeric checks for 24 kHz audio, never raw samples."""
    data = _samples(pcm)
    return {
        "samples": len(data),
        "peak": max(map(abs, data), default=0),
        "duration_ms": len(data) / 24,
    }


def _lowpass(phase):
    # Hann-windowed sinc at 7.5 kHz. Normalize each phase to preserve DC.
    taps = []
    for k in range(-16, 17):
        x = k - phase
        sinc = math.sin(math.pi * 0.625 * x) / (math.pi * x) if x else 0.625
        taps.append(sinc * (1 + math.cos(math.pi * x / 16)) / 2 if abs(x) < 16 else 0)
    total = sum(taps)
    return [tap / total for tap in taps]


def resample_16k(pcm: bytes) -> bytes:
    """Convert one entire 24 kHz probe utterance to 16 kHz, not per packet."""
    data = _samples(pcm)
    if not data:
        return b""
    # Each output advances 1.5 input samples, so only two filter phases are needed.
    kernels = (_lowpass(0), _lowpass(0.5))
    padded = data[:1] * 16 + data + data[-1:] * 16
    output = array("h")
    for i in range((2 * len(data) + 1) // 3):
        start, phase = divmod(3 * i, 2)
        value = sum(v * w for v, w in zip(padded[start : start + 33], kernels[phase]))
        output.append(max(-32768, min(32767, round(value))))
    if sys.byteorder != "little":
        output.byteswap()
    return output.tobytes()

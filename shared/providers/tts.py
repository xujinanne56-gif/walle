"""One independent duplex task per clean sentence. Cancellation closes the socket."""

from contextlib import aclosing

from ..audio import Packetizer
from . import bailian as b
from . import wire


async def _parts(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1024:
        raise b.ProviderError("EMPTY")
    for start in range(0, len(text), 12):
        yield text[start : start + 12]


async def pcm(client, text, trace=None):
    stats = trace if trace is not None else {}
    frames = Packetizer()
    samples = 0
    try:
        async with aclosing(wire.synthesize(client, _parts(text), stats)) as packets:
            async for raw in packets:
                for frame in frames.feed(raw):
                    samples += len(frame) // 2
                    if samples > 24_000 * 45:
                        raise b.ProviderError("PROTOCOL")
                    yield frame
            for frame in frames.finish():
                samples += len(frame) // 2
                yield frame
        if not stats.get("finished") or not samples:
            raise b.ProviderError("EMPTY")
    except Exception as exc:
        raise b.ProviderError(b.error_code(exc)) from None

"""The input iterator ends at the local turn decision, triggering one commit."""

from contextlib import aclosing

from . import bailian as b
from . import wire


async def transcribe(client, frames, trace=None):
    try:
        last = ""
        async with aclosing(
            wire.recognize(client, frames, trace if trace is not None else {})
        ) as events:
            async for kind, text in events:
                text = text.strip()
                if len(text) > 4096:
                    raise b.ProviderError("PROTOCOL")
                if kind == "final":
                    if not text:
                        raise b.ProviderError("EMPTY")
                    yield kind, text
                    return
                if text and text != last:
                    yield kind, text
                    last = text
            raise b.ProviderError("EMPTY")
    except Exception as exc:
        raise b.ProviderError(b.error_code(exc)) from None

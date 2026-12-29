"""Per-lease worker. Its only control-plane endpoint is an inherited socket."""

import asyncio
import json
import os
import socket
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Link:
    def __init__(self, reader, writer, initial):
        self.reader, self.writer = reader, writer
        self.until = initial["until"]
        self.ending = asyncio.Event()
        self.pending = {}

    def active(self):
        return not self.ending.is_set() and time.monotonic() < self.until

    def send(self, op, *args, **kwargs):
        if not self.active():
            self.ending.set()
            raise asyncio.CancelledError
        self.writer.write(
            json.dumps(dict(op=op, args=args, **kwargs), ensure_ascii=False).encode() + b"\n"
        )

    async def history(self):
        ref = uuid.uuid4().hex
        future = self.pending[ref] = asyncio.get_running_loop().create_future()
        try:
            self.send("history", ref=ref)
            return await asyncio.wait_for(future, 2)
        finally:
            self.pending.pop(ref, None)

    async def listen(self):
        try:
            while self.active():
                data = await asyncio.wait_for(
                    self.reader.readline(), max(0.01, self.until - time.monotonic())
                )
                if not data:
                    return
                msg = json.loads(data)
                if msg["op"] == "close":
                    return
                if msg["op"] == "renew":
                    self.until = msg["until"]
                if msg["op"] == "history" and (f := self.pending.get(msg["ref"])) and not f.done():
                    f.set_result(msg)
        finally:
            self.ending.set()


async def run():
    reader, writer = await asyncio.open_connection(
        sock=socket.socket(fileno=int(sys.argv[1])), limit=524288
    )
    cfg = json.loads(await reader.readline())
    link = Link(reader, writer, cfg)
    read_task = asyncio.create_task(link.listen())
    try:
        from .pipeline import serve

        await serve(cfg, link)
    finally:
        read_task.cancel()
        await asyncio.gather(read_task, return_exceptions=True)
        writer.close()
        await writer.wait_closed()


if __name__ == "__main__":
    from probes.pipecat_check import configure_local

    configure_local()
    if os.getenv("WALLE_OFFLINE_TEST") == "1":
        from probes.local_media import restrict_network

        sys.addaudithook(restrict_network)
    from loguru import logger

    logger.remove()
    import logging

    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(run())
    except Exception as exc:
        if os.getenv("WALLE_OFFLINE_TEST") == "1":
            import traceback

            # Keep source locations only. No exception text, request data or locals.
            (ROOT / ".runtime/peer-failure.json").write_text(
                json.dumps(
                    [
                        type(exc).__name__,
                        *[
                            (Path(x.filename).name, x.lineno)
                            for x in traceback.extract_tb(exc.__traceback__)
                        ],
                    ]
                )
            )
        sys.exit(1)

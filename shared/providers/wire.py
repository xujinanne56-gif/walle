"""Small wire transactions used by the opt-in Beijing probe."""

import asyncio
import base64
import hashlib
import json
import uuid
from contextlib import asynccontextmanager

from . import bailian as b

FINAL_TIMEOUT = 4


def short_id(raw):
    return hashlib.sha256(str(raw).encode()).hexdigest()[:10] if raw else None


@asynccontextmanager
async def network():
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=None, connect=8, sock_read=10)
    async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as client:
        yield client


@asynccontextmanager
async def websocket(client, path):
    _, base, headers = b.settings()
    url = base + path
    async with asyncio.timeout(8):
        socket = await client.ws_connect(
            url, headers=headers, proxy=b.proxy_for(url), max_msg_size=1024 * 1024
        )
    try:
        yield socket
    finally:
        try:
            await asyncio.wait_for(socket.close(), 1)
        except (OSError, TimeoutError):
            pass


async def read(socket, timeout=10):
    import aiohttp

    message = await asyncio.wait_for(socket.receive(), timeout)
    if message.type == aiohttp.WSMsgType.BINARY:
        return message.data
    if message.type != aiohttp.WSMsgType.TEXT:
        raise b.ProviderError("NETWORK")
    data = json.loads(message.data)
    if data.get("type") == "error" or data.get("header", {}).get("event") == "task-failed":
        raise b.ProviderError("REJECTED")
    return data


async def recognize(client, frames, trace, auto=False):
    async with websocket(client, "realtime?model=" + b.MODELS["asr"][1]) as ws:
        await ws.send_json(b.asr_update(auto))
        while True:
            msg = await read(ws, 8)
            if msg["type"] == "session.created":
                trace["ref"] = short_id(msg.get("session", {}).get("id"))
            if msg["type"] == "session.updated":
                if not auto and msg["session"].get("turn_detection") is not None:
                    raise b.ProviderError("PROTOCOL")
                break

        async def send():
            async for frame in frames:
                if not frame or len(frame) % 2 or len(frame) > 32000:
                    raise b.ProviderError("PROTOCOL")
                await ws.send_json(
                    b.event("input_audio_buffer.append", audio=base64.b64encode(frame).decode())
                )
            if not auto:
                await ws.send_json(b.event("input_audio_buffer.commit"))
            else:
                await ws.send_json(b.event("session.finish"))
            return asyncio.get_running_loop().time()

        sender = asyncio.create_task(send())
        receiving = None
        try:
            while True:
                receiving = asyncio.create_task(read(ws, 35))
                if not sender.done():
                    await asyncio.wait((receiving, sender), return_when=asyncio.FIRST_COMPLETED)
                if sender.done():
                    async with asyncio.timeout_at(sender.result() + FINAL_TIMEOUT):
                        msg = await receiving
                else:
                    msg = receiving.result()
                kind = msg["type"]
                if kind == "conversation.item.input_audio_transcription.text":
                    yield "partial", (msg.get("text") or "") + (msg.get("stash") or "")
                elif kind == "conversation.item.input_audio_transcription.completed":
                    if not auto and not sender.done():
                        raise b.ProviderError("PROTOCOL")
                    yield "final", msg["transcript"].strip()
                    return
                elif kind.endswith(".failed") or kind == "session.finished":
                    raise b.ProviderError("EMPTY")
        finally:
            tasks = [sender] + ([receiving] if receiving else [])
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def chat(client, body, trace):
    url, _, headers = b.settings()
    async with client.post(
        url, headers=headers, json=body, allow_redirects=False, proxy=b.proxy_for(url)
    ) as response:
        response.raise_for_status()
        if response.status != 200 or response.content_type != "text/event-stream":
            raise b.ProviderError("PROTOCOL")
        trace["http"] = response.status
        while line := await response.content.readline():
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                return
            packet = json.loads(data)
            if packet.get("id"):
                trace["ref"] = short_id(packet["id"])
            if packet.get("error"):
                raise b.ProviderError("REJECTED")
            for choice in packet["choices"]:
                if choice.get("finish_reason") in ("stop", "tool_calls", "length"):
                    trace["finish"] = choice["finish_reason"]
                yield choice.get("delta") or {}
        raise b.ProviderError("NETWORK")


async def synthesize(client, texts, trace):
    task = str(uuid.uuid4())
    trace["ref"] = short_id(task)
    async with websocket(client, "inference") as ws:
        await ws.send_json(b.tts_start(task))
        start = (await read(ws, 8))["header"]
        if start["event"] != "task-started" or start["task_id"] != task:
            raise b.ProviderError("PROTOCOL")
        trace["started"] = True

        async def send():
            async for text in texts:
                if text.strip():
                    await ws.send_json(b.tts_request(task, "continue-task", input={"text": text}))
                    trace["writes"] = trace.get("writes", 0) + 1
            await ws.send_json(b.tts_request(task, "finish-task", input={}))
            trace["finish_sent"] = True

        sender = asyncio.create_task(send())
        try:
            while True:
                if sender.done():
                    sender.result()
                msg = await read(ws, 10 if trace.get("binary") else 6)
                if isinstance(msg, bytes):
                    trace["binary"] = trace.get("binary", 0) + 1
                    yield msg
                else:
                    h = msg["header"]
                    if h["task_id"] != task:
                        raise b.ProviderError("PROTOCOL")
                    if h["event"] == "task-finished":
                        await sender
                        trace["finished"] = True
                        return
                    if h["event"] == "result-generated":
                        trace["metadata"] = trace.get("metadata", 0) + 1
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)

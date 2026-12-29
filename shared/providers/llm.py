"""Only model content is emitted. One validated, read-only tool round per turn."""

import asyncio
import json
from contextlib import aclosing

from ..policy import prompt
from ..tools import TOOL, lookup_knowledge, validate_call
from . import bailian as b
from . import wire


async def reply(client, messages, preset, trace=None, tool_event=None):
    if not messages or messages[-1].get("role") != "user":
        raise b.ProviderError("EMPTY")
    history = [{"role": "system", "content": prompt(preset)}, *messages]
    stats = trace if trace is not None else {}
    try:
        for attempt in range(2):
            options = {} if attempt else {"tools": [TOOL]}
            body = b.chat_body(history, max_tokens=256, **options)
            info = stats if not attempt else stats.setdefault("followup", {})
            call_id = name = args = ""
            sent = False
            async with aclosing(wire.chat(client, body, info)) as packets:
                while True:
                    try:
                        delta = await asyncio.wait_for(anext(packets), 10 if sent else 8)
                    except StopAsyncIteration:
                        break
                    for part in delta.get("tool_calls") or ():
                        if attempt or sent or part.get("index", 0) != 0:
                            raise b.ProviderError("PROTOCOL")
                        if part.get("id"):
                            if call_id and call_id != part["id"]:
                                raise b.ProviderError("PROTOCOL")
                            call_id = part["id"]
                        fn = part.get("function") or {}
                        name += fn.get("name") or ""
                        args += fn.get("arguments") or ""
                        if len(args) > 1024 or len(name) > 80 or len(call_id) > 256:
                            raise b.ProviderError("PROTOCOL")
                    if text := delta.get("content"):
                        if call_id or not isinstance(text, str):
                            raise b.ProviderError("PROTOCOL")
                        sent = True
                        yield text
            if info.get("finish") == "stop" and sent:
                return
            if info.get("finish") != "tool_calls" or not call_id or sent or attempt:
                raise b.ProviderError("PROTOCOL" if sent else "EMPTY")
            query = validate_call(name, args)
            if tool_event:
                tool_event("searching")
            async with asyncio.timeout(5):
                result = await asyncio.to_thread(lookup_knowledge, query)
            if tool_event:
                tool_event("found" if result else "empty")
            history.extend(
                [
                    dict(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            dict(
                                id=call_id,
                                type="function",
                                function=dict(name=name, arguments=args),
                            )
                        ],
                    ),
                    dict(
                        role="tool",
                        tool_call_id=call_id,
                        content=json.dumps(result, ensure_ascii=False),
                    ),
                ]
            )
    except Exception as exc:
        raise b.ProviderError(b.error_code(exc)) from None

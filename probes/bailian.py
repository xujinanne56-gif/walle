"""Explicit, short, billable diagnostic. Never save content, PCM, headers or raw exceptions."""

import argparse
import asyncio
import json
import os
import sys
import time
from contextlib import aclosing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops.environment import load
from probes.audio_format import pcm16_frames, resample_16k, summary
from shared.providers import bailian as b
from shared.providers import wire

PHRASE = "窗台上有三盆花"


def report_row(key, error=None, **facts):
    return dict(model=b.MODELS[key][1], code=b.error_code(error) if error else "OK", **facts)


async def parts(text):
    mid = max(1, len(text) // 2)
    yield text[:mid]
    yield text[mid:]


async def frames(pcm):
    for frame in pcm16_frames([resample_16k(pcm)], 16000):
        yield frame
        await asyncio.sleep(0.018)


async def collect(stream, trace):
    begin = time.monotonic()
    data = bytearray()
    async for chunk in stream:
        if not data:
            trace["first_ms"] = round((time.monotonic() - begin) * 1000)
        data.extend(chunk)
        if len(data) > 1_440_000:
            raise b.ProviderError("PROTOCOL")
    pcm = b"".join(pcm16_frames([data]))
    trace.update(summary(pcm))
    if not trace.get("finished") or not trace["peak"] or trace["samples"] < 2400:
        raise b.ProviderError("EMPTY")
    return pcm


async def run_shared(results):
    from shared.providers import asr, llm, tts
    from shared.zh_chunker import Chunker

    key = "tts"
    trace = {}
    try:
        b.settings()
        async with wire.network() as client:
            seed = await collect(tts.pcm(client, PHRASE + "。", trace), trace)
            results[key] = report_row(key, **trace)
            key, trace = "asr", {}
            user = ""
            async for kind, text in asr.transcribe(client, frames(seed), trace):
                if kind == "final":
                    user = text
                else:
                    trace["partials"] = trace.get("partials", 0) + 1
            if not ("窗台" in user and "花" in user):
                raise b.ProviderError("EMPTY")
            results[key] = report_row(key, matched=True, **trace)
            key, trace = "llm", {}
            chunker = Chunker()
            sentences = []
            async for delta in llm.reply(
                client, [dict(role="user", content=user)], "companion", trace
            ):
                sentences.extend(chunker.feed(delta))
            sentences.extend(chunker.finish())
            if not sentences:
                raise b.ProviderError("EMPTY")
            results[key] = report_row(key, **trace)
            key, trace = "tts", {}
            await collect(tts.pcm(client, sentences[0], trace), trace)
            results[key] = report_row(key, **trace)
    except Exception as exc:
        results[key] = report_row(key, exc, **trace)
    for item in b.MODELS:
        results.setdefault(item, report_row(item, b.ProviderError("NOT_RUN")))


async def run(suite, results):
    if suite == "shared":
        return await run_shared(results)
    key = "tts"
    trace = {}
    try:
        b.settings()
        async with wire.network() as client:
            # Create a non-private input in memory, never route it to the page.
            seed = await collect(wire.synthesize(client, parts(PHRASE + "，"), trace), trace)
            results[key] = report_row(key, weak=trace)
            key, trace = "asr", {}

            async def transcribe(auto, stats):
                final = ""
                async for kind, text in wire.recognize(client, frames(seed), stats, auto):
                    if kind == "partial" and text:
                        stats["partials"] = stats.get("partials", 0) + 1
                    elif kind == "final":
                        final = text
                if "窗台" not in final or "花" not in final or not ("三" in final or "3" in final):
                    raise b.ProviderError("EMPTY")
                stats["matched"] = True
                return final

            user = await transcribe(False, trace)
            if suite == "cascade":
                await transcribe(True, trace.setdefault("server_vad", {}))
            results[key] = report_row(key, **trace)
            key, trace = "llm", {}
            body = b.chat_body(
                [
                    {"role": "system", "content": "用一句八到十五字的中文接话，纯文字。"},
                    {"role": "user", "content": user},
                ],
                max_tokens=48,
            )
            answer = "".join(
                [d.get("content") or "" async for d in wire.chat(client, body, trace)]
            ).strip()
            if (
                not answer
                or trace.get("finish") != "stop"
                or not any("\u4e00" <= c <= "\u9fff" for c in answer)
            ):
                raise b.ProviderError("EMPTY")
            if suite == "cascade":
                tool = dict(
                    type="function",
                    function=dict(
                        name="lookup_knowledge",
                        description="查询本地资料",
                        parameters=dict(
                            type="object",
                            properties={"query": {"type": "string"}},
                            required=["query"],
                        ),
                    ),
                )
                tool_trace = trace.setdefault("tool", {})
                body = b.chat_body(
                    [dict(role="user", content="请调用工具查窗台上的花")],
                    tools=[tool],
                    max_tokens=96,
                )
                args, name = "", ""
                async for delta in wire.chat(client, body, tool_trace):
                    for call in delta.get("tool_calls") or []:
                        fn = call.get("function") or {}
                        name += fn.get("name") or ""
                        args += fn.get("arguments") or ""
                if name != "lookup_knowledge" or not json.loads(args)["query"]:
                    raise b.ProviderError("PROTOCOL")
                tool_trace["valid"] = True
            results[key] = report_row(key, **trace)
            key, trace = "tts", {"weak": results["tts"]["weak"]}
            await collect(wire.synthesize(client, parts(answer), trace), trace)
            if suite == "cascade":
                cancel = trace.setdefault("cancel", {})

                async def unfinished():
                    yield PHRASE + "。"
                    await asyncio.sleep(20)

                async with aclosing(wire.synthesize(client, unfinished(), cancel)) as stream:
                    try:
                        await asyncio.wait_for(anext(stream), 2)
                    except TimeoutError:
                        cancel["waiting"] = True
                cancel["closed_without_finish"] = not cancel.get("finish_sent")
            results[key] = report_row(key, **trace)
    except Exception as exc:
        results[key] = report_row(key, exc, **trace)
        if isinstance(exc, b.ProviderError) and exc.code in ("BAD_CONFIG", "CONFIG_MISSING"):
            results.update({k: report_row(k, exc) for k in b.MODELS})
    for item in b.MODELS:
        results.setdefault(item, report_row(item, b.ProviderError("NOT_RUN")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--suite", choices=["cascade", "shared"], required=True)
    args = parser.parse_args()
    python = ROOT / (
        "shared/.venv/bin/python" if args.suite == "shared" else "stacks/pipecat/.venv/bin/python"
    )
    if Path(sys.prefix) != python.parents[1]:
        os.execv(str(python), [str(python), "-B", __file__, *sys.argv[1:]])
    load(os.environ)
    results = {}
    asyncio.run(run(args.suite, results))
    report = dict(checked_at=int(time.time()), suite=args.suite, results=results)
    b.RESULT.parent.mkdir(exist_ok=True)
    tmp = b.RESULT.with_suffix(".new")
    tmp.write_text(json.dumps(report, indent=2))
    tmp.replace(b.RESULT)
    print(json.dumps(report))
    return int(any(v["code"] != "OK" for v in results.values()))


if __name__ == "__main__":
    sys.exit(main())

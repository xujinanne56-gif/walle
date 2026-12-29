"""Beijing wire settings and allowlisted diagnostics. Never return provider error bodies."""

import json
import os
import re
import ssl
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

ROOT = Path(__file__).resolve().parents[2]
RESULT = ROOT / ".runtime/provider-check.json"
MANDATORY = ("DASHSCOPE_API_KEY", "DASHSCOPE_WORKSPACE_ID", "DASHSCOPE_BASE_URL")
MODELS = {
    "asr": ("百炼 ASR", "qwen3-asr-flash-realtime"),
    "llm": ("百炼 LLM", "qwen4-35b-a3b"),
    "tts": ("百炼 TTS", "qwen-audio-3.1-tts-flash"),
}
VOICE = "longanhuan_v3.1"
REASONS = {
    "OK": "北京百炼短句实测通过",
    "AUTH": "百炼鉴权失败，请核对授权与业务空间",
    "BAD_CONFIG": "请核对北京业务空间及兼容接口地址",
    "CONFIG_MISSING": "百炼未配置",
    "TIMEOUT": "百炼请求超时",
    "TLS": "TLS 证书验证失败",
    "RATE_LIMIT": "配额不足或请求受限",
    "NETWORK": "服务连接失败，请检查系统代理与网络",
    "PROTOCOL": "返回事件或音频格式不符",
    "EMPTY": "未收到有效内容",
    "REJECTED": "服务拒绝请求，请核对模型和授权",
    "UNTESTED": "尚无本次配置的有效探测记录",
    "CANCELLED": "请求已取消",
    "NOT_RUN": "前置探测失败，本项未执行",
}


class ProviderError(Exception):
    def __init__(self, code):
        self.code = code if code in REASONS else "PROTOCOL"
        super().__init__(self.code)


def error_code(exc):
    if isinstance(exc, ProviderError):
        return exc.code
    if isinstance(exc, TimeoutError):
        return "TIMEOUT"
    if isinstance(exc, ssl.SSLError):
        return "TLS"
    status = getattr(exc, "status", None)
    if status:
        return {401: "AUTH", 403: "AUTH", 429: "RATE_LIMIT"}.get(status, "REJECTED")
    if isinstance(exc, OSError) or type(exc).__module__.startswith("aiohttp"):
        return "NETWORK"
    return "PROTOCOL"


def missing_config(env=os.environ):
    return [key for key in MANDATORY if not env.get(key)]


def settings(env=os.environ):
    if missing_config(env):
        raise ProviderError("CONFIG_MISSING")
    space = env["DASHSCOPE_WORKSPACE_ID"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,62}", space):
        raise ProviderError("BAD_CONFIG")
    host = space + ".cn-beijing.maas.aliyuncs.com"
    base = env["DASHSCOPE_BASE_URL"].rstrip("/")
    if base != "https://" + host + "/compatible-mode/v1":
        raise ProviderError("BAD_CONFIG")
    return (
        base + "/chat/completions",
        "wss://" + host + "/api-ws/v1/",
        {"Authorization": "Bearer " + env["DASHSCOPE_API_KEY"]},
    )


def proxy_for(url):
    proxies = getproxies()
    if proxy_bypass(urlsplit(url).hostname):
        return None
    return (
        proxies.get(urlsplit(url).scheme)
        or proxies.get("https")
        or proxies.get("all")
        or proxies.get("http")
    )


def diagnostics():
    try:
        sample = json.loads(RESULT.read_text())
        when = int(sample["checked_at"])
        if not 0 < when <= time.time():
            return {}
        # A changed local configuration invalidates a previously good sample.
        env = ROOT / ".env"
        if env.is_file() and env.stat().st_mtime > when + 1:
            return {}
        out = {}
        for k, (_, model) in MODELS.items():
            row = sample["results"].get(k, {})
            if row.get("model") == model and row.get("code") in REASONS:
                out[k] = row["code"], when
        return out
    except (OSError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return {}


def event(kind, **kw):
    return dict(type=kind, event_id="event_" + uuid.uuid4().hex, **kw)


def asr_update(auto=False):
    return event(
        "session.update",
        session=dict(
            modalities=["text"],
            input_audio_format="pcm",
            sample_rate=16000,
            input_audio_transcription={"language": "zh"},
            turn_detection=dict(type="server_vad", silence_duration_ms=400, threshold=0.0)
            if auto
            else None,
        ),
    )


def chat_body(messages, **kwargs):
    return dict(
        model=MODELS["llm"][1], messages=messages, stream=True, enable_thinking=False, **kwargs
    )


def tts_request(task_id, action, **payload):
    return dict(header=dict(action=action, task_id=task_id, streaming="duplex"), payload=payload)


def tts_start(task):
    return tts_request(
        task,
        "run-task",
        task_group="audio",
        task="tts",
        function="SpeechSynthesizer",
        model=MODELS["tts"][1],
        input={},
        parameters=dict(text_type="PlainText", voice=VOICE, format="pcm", sample_rate=24000),
    )

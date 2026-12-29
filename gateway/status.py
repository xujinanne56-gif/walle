"""Dependency and model health. A successful import never proves a call can start."""

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

from shared.providers import bailian

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ASSETS = (
    "index.html",
    "voice.css",
    "voice.js",
    "walle.svg",
    "mark.svg",
    "session.js",
    "events.js",
    "app.js",
    "adapters/pipecat.js",
    "playout.js",
    "meter.js",
    "manifest.webmanifest",
)
STACKS = {"livekit": "LiveKit Agents", "pipecat": "Pipecat"}
PROBES = {
    "livekit": ("stacks/livekit", "livekit_imports.py"),
    "pipecat": ("stacks/pipecat", "pipecat_check.py"),
    "vad": ("probes/cpu", "cpu/probe.py"),
    "livekit_turn": ("stacks/livekit", "livekit_turn.py"),
    "pipecat_turn": ("stacks/pipecat", "pipecat_cpu.py"),
}
_lock = threading.Lock()
_results = {}
_running = False
_last = -100.0


def run_probe(key):
    env_dir, script = PROBES[key]
    python = ROOT / env_dir / ".venv/bin/python"
    probe = ROOT / "probes" / script
    if not python.is_file() or not probe.is_file():
        return "absent"
    packages = python.parents[1] / "lib/python3.11/site-packages"
    if key.startswith("livekit") and not (packages / "livekit/agents").is_dir():
        return "absent"
    if key.startswith("pipecat") and not (packages / "pipecat").is_dir():
        return "absent"
    if key == "livekit_turn":
        repo = ROOT / ".runtime/livekit/hf/hub/models--livekit--turn-detector"
        ref = repo / "refs/v0.4.1-intl"
        if (
            not ref.is_file()
            or not (repo / "snapshots" / ref.read_text().strip() / "onnx/model_q8.onnx").is_file()
        ):
            return "absent"
    cache = ROOT / ".runtime" / "diagnostics"
    cache.mkdir(exist_ok=True, parents=True)
    env = {
        "HOME": str(cache),
        "XDG_CACHE_HOME": str(cache),
        "TMPDIR": str(cache),
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "PIPECAT_SMART_TURN_LOG_DATA": "false",
        "TOKENIZERS_PARALLELISM": "false",
    }
    try:
        proc = subprocess.run(
            [str(python), "-B", "-E", "-s", str(probe)],
            env=env,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=180,
        )
        if proc.returncode:
            return "failed"
        data = json.loads(proc.stdout.splitlines()[-1])
        if key == "livekit":
            verified = data.get("imports") is True
        elif key == "livekit_turn":
            verified = data.get("turn") and data.get("providers") == ["CPUExecutionProvider"]
        elif key == "vad":
            verified = data.get("provider") == "CPUExecutionProvider" and data.get("ok") is True
        elif key == "pipecat":
            verified = data.get("webrtc") and data.get("pipeline")
        else:
            verified = data.get("smart_turn") is True
        return "ok" if verified else "failed"
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError, IndexError):
        return "failed"


def _refresh():
    global _running, _last
    try:
        for key in ("vad", "livekit", "pipecat", "pipecat_turn", "livekit_turn"):
            result = run_probe(key)
            with _lock:
                _results[key] = result
    finally:
        with _lock:
            _running = False
            _last = time.monotonic()


def refresh(force=False):
    # Real imports and inference run outside the HTTP threads, at most one batch at a time.
    global _running
    with _lock:
        if not _running and time.monotonic() - _last >= (5 if force else 300):
            _running = True
            threading.Thread(target=_refresh, name="local-probes", daemon=True).start()


def snapshot():
    with _lock:
        results, running = _results.copy(), _running
    missing = bailian.missing_config()
    components = {}

    def add(key, label, status, reason, **details):
        components[key] = dict(label=label, status=status, reason=reason, **details)

    available = all((WEB / name).is_file() and (WEB / name).stat().st_size for name in ASSETS)
    add(
        "web",
        "网页界面",
        "已接通" if available else "未接通",
        "单页与静态资源均可用" if available else "网页资源不完整",
    )
    # This handler is only reached through the running gateway.
    add("gateway", "本地服务", "已接通", "本机网关已响应状态请求")
    for key, label in STACKS.items():
        result = results.get(key)
        marker = ROOT / "stacks" / key / ".venv/lib/python3.11/site-packages"
        installed = (marker / ("livekit/agents" if key == "livekit" else "pipecat")).is_dir()
        if not installed:
            status, reason = "未安装", "独立环境中未找到框架依赖"
        else:
            status = "未接通"
            reason = {
                "ok": "依赖导入通过",
                "failed": "依赖导入未通过",
                "absent": "尚需重新检测导入",
            }.get(result, "正在检查依赖")
            reason += "，语音工作进程未接入网关"
        if (
            key == "pipecat"
            and installed
            and result == "ok"
            and all(
                (ROOT / "stacks/pipecat" / f).is_file()
                for f in ("server.py", "pipeline.py", "processors.py")
            )
        ):
            status, reason = "已接通", "SmallWebRTC 已接入，建立会话后启动独立语音进程"
        if key == "livekit" and not shutil.which("livekit-server"):
            reason += "，未找到本机 LiveKit Server"
        add(key, label + " 后端", status, reason, probe=result)
    for key, name in [
        ("vad", "Silero VAD"),
        ("pipecat_turn", "Smart Turn v3"),
        ("livekit_turn", "LiveKit 多语言话轮"),
    ]:
        result = results.get(key)
        if result == "ok":
            status, reason = "已接通", "本机 CPU 独立推理通过"
        elif result == "absent":
            status, reason = "未安装", "未找到本地模型权重或推理环境"
        else:
            status, reason = "未接通", "CPU 推理验证失败" if result else "本机 CPU 推理尚未验证"
        add(key, name, status, reason, probe=result)
    evidence = bailian.diagnostics()
    for key, (name, model) in bailian.MODELS.items():
        code, tested = evidence.get(key, ("UNTESTED", None))
        if missing:
            code = "CONFIG_MISSING"
        add(
            key,
            name,
            "未配置" if missing else ("已接通" if code == "OK" else "未接通"),
            "缺少 " + "、".join(missing) if missing else bailian.REASONS[code],
            model=model,
            probe=code,
            tested_at=tested,
        )
    return {
        "components": components,
        "missing": missing,
        "probing": running,
        "checked_at": int(time.time()),
        "protocol_version": 1,
        "pairing_required": True,
    }


def preflight(framework, request_id):
    data = snapshot()
    parts = data["components"]
    required = [framework, "vad", framework + "_turn", "asr", "llm", "tts"]
    blockers = {key: parts[key]["reason"] for key in required if parts[key]["status"] != "已接通"}
    code = "CONFIG_MISSING" if data["missing"] else "BACKEND_UNAVAILABLE"
    return dict(
        code=code,
        message=STACKS[framework] + " 暂时无法通话",
        retryable=True,
        request_id=request_id,
        missing=data["missing"],
        blockers=blockers,
    )

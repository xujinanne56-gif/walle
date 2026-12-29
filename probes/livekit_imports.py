"""Offline LiveKit native import and bundled Silero CPU checks. No room or microphone."""
from __future__ import annotations

import contextlib
import hashlib
from importlib.metadata import version
from importlib.resources import files
import io
import json
import os
from pathlib import Path
import sys
import time


def probe(result):
    root = Path(__file__).resolve().parents[1] / ".runtime" / "livekit"
    os.environ.update(
        HF_HOME=str(root / "hf"), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
        XDG_CACHE_HOME=str(root / "cache"), TMPDIR=str(root / "tmp"),
    )
    os.environ["LIVEKIT_REMOTE_EOT_URL"] = ""
    result["stage"] = "rtc"
    from livekit import rtc

    # Construct a local audio frame only. No published track and no room.
    frame = rtc.AudioFrame.create(16000, 1, 512)
    assert frame.samples_per_channel == 512
    result["stage"] = "agents"
    from livekit.agents import AgentSession
    from livekit.plugins import silero
    from livekit.plugins.turn_detector.multilingual import MultilingualModel
    from livekit.plugins.turn_detector.models import MODEL_REVISIONS
    from livekit.plugins.silero.onnx_model import OnnxModel, new_inference_session
    import numpy as np
    assert AgentSession and MultilingualModel and silero.VAD
    result["versions"] = {pkg: version(pkg) for pkg in (
        "livekit", "livekit-agents", "livekit-plugins-silero",
        "livekit-plugins-turn-detector", "onnxruntime")}
    result["imports"] = True

    result["stage"] = "vad"
    path = files("livekit.plugins.silero.resources") / "silero_vad.onnx"
    session = new_inference_session(force_cpu=True)
    if session.get_providers() != ["CPUExecutionProvider"]:
        raise RuntimeError("CPU provider required")
    model = OnnxModel(onnx_session=session, sample_rate=16000)
    scores = []
    for signal in (np.zeros(512, dtype=np.float32),
                   np.random.default_rng(1).normal(0, 0.05, 512).astype(np.float32)):
        model.reset()
        before = time.perf_counter_ns()
        scores.append(model(signal))
        result.setdefault("ms", []).append(round((time.perf_counter_ns() - before)/1e6, 4))
    if not all(0 <= x <= 1 for x in scores) or scores[0] == scores[1]:
        raise RuntimeError("Invalid model results")
    result.update(vad=True, providers=session.get_providers(), scores=scores,
                  sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  size=path.stat().st_size)
    revision = MODEL_REVISIONS["multilingual"]
    repo = root / "hf/hub/models--livekit--turn-detector"
    ref = repo / "refs" / revision
    commit = ref.read_text().strip() if ref.is_file() else ""
    snapshot = repo / "snapshots" / commit
    result["turn_revision"] = revision
    result["turn_assets"] = bool(commit) and all((snapshot / item).is_file() for item in (
        "onnx/model_q8.onnx", "tokenizer_config.json", "tokenizer.json", "languages.json"))
    result["stage"] = "complete"


if __name__ == "__main__":
    status = {"imports": False, "vad": False, "stage": "init"}
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            probe(status)
    except Exception as exc:
        status["error"] = type(exc).__name__
    print(json.dumps(status))
    sys.exit(int(status["stage"] != "complete"))

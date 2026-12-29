"""Exercise packaged Silero and Smart Turn on CPU. No mic, playback or network."""
import hashlib
import json
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from pipecat_check import configure_local


def describe(path, session, samples, infer):
    providers = session.get_providers()
    if providers != ["CPUExecutionProvider"]:
        raise RuntimeError("CPU-only execution required")
    results = []
    for name, values in samples.items():
        start = perf_counter()
        prob = float(infer(values))
        elapsed = (perf_counter() - start) * 1_000
        if not 0 <= prob <= 1:
            raise ValueError("invalid model probability")
        results.append({"input": name, "probability": prob, "ms": round(elapsed, 3)})
    if results[0]["probability"] == results[1]["probability"]:
        raise RuntimeError("model did not distinguish the two diagnostic signals")
    return {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size, "providers": providers, "tests": results}


def probe():
    configure_local()
    import numpy as np
    import pipecat
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
    from pipecat.audio.vad.silero import SileroOnnxModel

    data = Path(pipecat.__file__).resolve().parent / "audio"
    vad_path = data / "vad/data/silero_vad.onnx"
    turn_path = data / "turn/smart_turn/data/smart-turn-v3.2-cpu.onnx"
    vad = SileroOnnxModel(str(vad_path), force_onnx_cpu=True)
    turn = LocalSmartTurnAnalyzerV3(smart_turn_model_path=str(turn_path))
    if turn._log_data:
        raise RuntimeError("unexpected WAV debugging")
    if turn._session.get_providers() != ["CPUExecutionProvider"]:
        turn._session.set_providers(["CPUExecutionProvider"])

    def voice_probability(signal):
        vad.reset_states()
        return vad(signal[:512], 16000).item()

    def endpoint_probability(signal):
        return turn._predict_endpoint(signal)["probability"]

    # Diagnostic arrays stay in memory. No speech is generated or played.
    samples = {"zeros": np.zeros(16000, dtype=np.float32),
               "noise_seed_42": np.random.default_rng(42).normal(0, 0.05, 16000).astype(np.float32)}
    models = {
        "silero": describe(vad_path, vad.session, samples, voice_probability),
        "smart_turn": describe(turn_path, turn._session, samples, endpoint_probability),
    }
    return {"version": version("pipecat-ai"), "onnxruntime": version("onnxruntime"),
            "silero": True, "smart_turn": True, "models": models}


def deny_external_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("network forbidden during offline inference")


if __name__ == "__main__":
    sys.addaudithook(deny_external_network)
    print(json.dumps(probe()))

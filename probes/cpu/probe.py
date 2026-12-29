"""Offline Silero VAD 6.3 smoke test. No microphone, audio playback or network."""
from hashlib import sha256
import json
from pathlib import Path
import resource
import sys
from time import perf_counter

MODEL = Path(__file__).with_name("silero_vad.onnx")
EXPECTED = "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"
PROVIDER = "CPUExecutionProvider"


def probe():
    start = perf_counter()
    content = MODEL.read_bytes()
    digest = sha256(content).hexdigest()
    if digest != EXPECTED:
        raise ValueError("model checksum mismatch")

    import numpy as np
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(content, sess_options=options, providers=[PROVIDER])
    providers = session.get_providers()
    if providers != [PROVIDER]:
        raise RuntimeError("unexpected execution provider")

    # Two independent cold frames. Each has 64 samples of empty left context.
    frame_samples = 512
    frames = [np.zeros(frame_samples, dtype=np.float32),
              np.linspace(-0.2, 0.2, frame_samples, dtype=np.float32)]
    scores = []
    inference = 0.0
    for frame in frames:
        feed = {
            "sr": np.array(16000, dtype=np.int64),
            "state": np.zeros((2, 1, 128), dtype=np.float32),
            "input": np.pad(frame, (64, 0))[None, :],
        }
        before = perf_counter()
        score, state = session.run(["output", "stateN"], feed)
        inference += perf_counter() - before
        if state.shape != (2, 1, 128) or not np.isfinite(state).all():
            raise ValueError("invalid recurrent state")
        scores.append(float(score.item()))

    if not all(0 <= score <= 1 for score in scores) or abs(scores[0] - scores[1]) < 1e-6:
        raise ValueError("unexpected network output")
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return {
        "ok": True, "provider": providers[0], "model": "Silero VAD 6.3",
        "onnxruntime": ort.__version__, "sha256": digest, "bytes": len(content),
        "sample_rate": 16000, "frame_samples": frame_samples,
        "scores": scores, "inference_ms": round(1000 * inference, 4),
        "total_ms": round(1000 * (perf_counter() - start), 2),
        "peak_rss_bytes": usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        "cpu_ms": round(1000 * (usage.ru_utime + usage.ru_stime), 2),
    }


if __name__ == "__main__":
    try:
        result = probe()
    except Exception as error:
        # Keep library errors, paths and dynamic exception text out of the UI.
        result = {"ok": False, "error": type(error).__name__}
    print(json.dumps(result, allow_nan=False))
    raise SystemExit(0 if result["ok"] else 1)

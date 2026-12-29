"""Check the SDK's embedded, local v1-mini audio turn detector. No network transport."""
from importlib.metadata import version
import json
import os
from time import perf_counter

os.environ["LIVEKIT_REMOTE_EOT_URL"] = ""
os.environ["HF_HUB_OFFLINE"] = "1"


def check():
    import numpy as np
    from livekit.local_inference import EOT, EOT_THRESHOLDS, EOT_MAX_SAMPLES

    model = EOT()
    n = min(32000, EOT_MAX_SAMPLES)
    scores, times = [], []
    for block in (np.zeros(n, dtype=np.int16),
                  np.random.default_rng(1).integers(-2048, 2048, n, dtype=np.int16)):
        start = perf_counter()
        value = float(model.predict(block, turn_samples=n))
        times.append(round((perf_counter() - start) * 1000, 3))
        if not 0 <= value <= 1:
            raise RuntimeError("Invalid probability")
        scores.append(value)
    if scores[0] == scores[1]:
        raise RuntimeError("Indistinguishable results")
    return {"model": "v1-mini", "version": version("livekit-local-inference"),
            "zh_threshold": dict(EOT_THRESHOLDS).get("zh"), "samples": n, "scores": scores,
            "ms": times, "inference": True}


if __name__ == "__main__":
    try:
        print(json.dumps(check()))
    except Exception as exc:
        print(json.dumps({"inference": False, "error": type(exc).__name__}))
        raise SystemExit(1)

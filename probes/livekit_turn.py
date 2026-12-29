"""Run the exact multilingual runner offline. No HTTP client, microphone or room."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
from time import perf_counter


def run():
    root = Path(__file__).resolve().parents[1] / ".runtime/livekit"
    os.environ.update(HF_HOME=str(root / "hf"), HF_HUB_CACHE=str(root / "hf/hub"),
                      HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                      XDG_CACHE_HOME=str(root / "cache"), TMPDIR=str(root / "tmp"),
                      LIVEKIT_REMOTE_EOT_URL="", TOKENIZERS_PARALLELISM="false")
    from livekit.plugins.turn_detector.multilingual import _EUORunnerMultilingual
    runner = _EUORunnerMultilingual()
    runner.initialize()
    providers = runner._session.get_providers()
    if providers != ["CPUExecutionProvider"]:
        raise RuntimeError("CPU provider required")
    result = {"providers": providers, "samples": []}
    for text in ("我今天打算先去", "今天就聊到这里，谢谢你。"):
        packet = json.dumps({"chat_ctx": [{"role": "user", "content": text}]}).encode()
        start = perf_counter()
        probability = json.loads(runner.run(packet))["eou_probability"]
        elapsed = round((perf_counter() - start) * 1000, 2)
        if not (0 <= probability <= 1):
            raise RuntimeError("Invalid probability")
        result["samples"].append({"p": probability, "ms": elapsed})
    return result


if __name__ == "__main__":
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            report = run()
    except Exception as exc:
        print(json.dumps({"turn": False, "error": type(exc).__name__}))
        sys.exit(1)
    print(json.dumps({"turn": True, **report}))

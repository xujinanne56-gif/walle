"""Check real imports in the isolated macOS stack, without fetching models."""
import json
import os
from importlib.metadata import version
from pathlib import Path


def configure_local():
    root = Path(__file__).resolve().parents[1] / ".runtime/pipecat"
    root.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        TMPDIR=str(root), XDG_CACHE_HOME=str(root), HF_HOME=str(root / "huggingface"),
        NLTK_DATA=str(root / "nltk_data"),
        NUMBA_CACHE_DIR=str(root / "numba"), MPLCONFIGDIR=str(root / "mpl"),
        PIPECAT_SMART_TURN_LOG_DATA="false", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false",
        LOGURU_LEVEL="ERROR",
    )
    # Pipecat 0.0.108 may try to retrieve the optional English tokenizer during
    # import. These offline probes do not exercise text sentence splitting.
    import nltk
    nltk.download = lambda *args, **kwargs: False


def probe():
    configure_local()
    import onnxruntime as ort
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
    from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
    from aiortc import RTCPeerConnection
    from av import AudioFrame

    return {
        "version": version("pipecat-ai"),
        "pipeline": isinstance(Pipeline, type),
        "webrtc": all(isinstance(cls, type) for cls in (
            SmallWebRTCTransport, SmallWebRTCConnection, RTCPeerConnection, AudioFrame
        )),
        "providers": ort.get_available_providers(),
    }


if __name__ == "__main__":
    print(json.dumps(probe()))

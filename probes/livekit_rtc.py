"""Exercise LiveKit's native resampler on one in-memory blank frame."""
from importlib.metadata import version
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    if "--rtc-only" in sys.argv:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/".runtime/livekit/rtc-only"))
    from livekit import rtc
    frame = rtc.AudioFrame.create(16000, 1, 512)
    resampler = rtc.AudioResampler(16000, 24000)
    frames = resampler.push(frame) + resampler.flush()
    n = sum(f.samples_per_channel for f in frames)
    assert n == 768 and all(f.sample_rate == 24000 and f.num_channels == 1 for f in frames)
    print(json.dumps({"rtc": version("livekit"), "input_samples": 512, "output_samples": n}))

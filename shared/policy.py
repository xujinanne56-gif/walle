"""Version-one persona and initial endpoint settings, in seconds."""

from pathlib import Path

_PRESETS = {
    "companion": (0.72, 0.32, 2.50, "情感陪伴。先回应对方表达的感受，给对方留出继续说话的空间。"),
    "fast_qa": (0.50, 0.15, 1.20, "快速问答。直接给出答案，有必要时再用一句话解释。"),
}
_PERSONA = (Path(__file__).parent / "prompts" / "companion.md").read_text(encoding="utf-8").strip()


def _preset(name):
    if not isinstance(name, str) or name not in _PRESETS:
        raise ValueError("unknown policy")
    return _PRESETS[name]


def prompt(preset: str) -> str:
    return _PERSONA + "\n" + _preset(preset)[3]


def policy(preset: str) -> dict:
    threshold, minimum, maximum, _ = _preset(preset)
    return dict(threshold=threshold, min_delay=minimum, max_silence=maximum)

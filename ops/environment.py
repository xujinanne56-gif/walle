"""Load only the declared backend credentials, without exporting them to shells."""

from pathlib import Path

from shared.providers.bailian import MANDATORY


def load(env):
    config = Path(__file__).resolve().parents[1] / ".env"
    if config.is_file():
        with config.open() as source:
            for line in source:
                key, sep, value = line.strip().partition("=")
                if sep and key.strip() in MANDATORY:
                    env.setdefault(key.strip(), value.strip().strip("\"'"))
    return env

"""The Steam client reads these per-user preferences before contacting the VPN service."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .atomic import atomic_write_json

ANIMATIONS = ("prism", "eclipse", "off")
MAX_BYTES = 4096


def _path() -> Path:
    directory = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not directory.is_absolute():
        directory = Path.home() / ".config"
    path = directory / "v-deck" / "library.json"
    if path.parent.is_symlink() or path.is_symlink():
        raise OSError("Unsafe library preference path")
    return path


@dataclass(frozen=True)
class LaunchPreferences:
    animation: str = "prism"
    sound: bool = True

    @classmethod
    def load(cls) -> LaunchPreferences:
        try:
            path = _path()
            if not path.is_file():
                return cls()
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return cls()
            data = json.loads(raw)
        except (OSError, ValueError, RecursionError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        animation = data.get("animation")
        sound = data.get("sound")
        return cls(
            animation if animation in ANIMATIONS else cls.animation,
            sound if isinstance(sound, bool) else cls.sound,
        )

    def save(self) -> None:
        atomic_write_json(_path(), asdict(self))

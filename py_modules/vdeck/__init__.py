"""V-Deck backend package."""

import json
from pathlib import Path

from .models import ConnectionState, DesiredState, Protocol

__all__ = ["ConnectionState", "DesiredState", "Protocol"]
__version__: str = json.loads((Path(__file__).resolve().parents[2] / "package.json").read_text(encoding="utf-8"))[
    "version"
]

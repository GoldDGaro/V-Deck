"""Isolated entry point, always executed by the host's Python with -I -B."""

import asyncio
import os
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "py_modules"))

if __name__ == "__main__":
    if sys.argv[1:] == ["library"] and os.geteuid() != 0:
        runpy.run_module("vdeck.library", run_name="__main__")
    elif len(sys.argv) == 3 and sys.argv[1] == "validate":
        from vdeck.legacy_validation import validate_profiles

        validate_profiles(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "core" and os.geteuid() == 0:
        from vdeck.core import main

        asyncio.run(main(int(sys.argv[2])))
    else:
        raise SystemExit("Invalid V-Deck launch mode or user")

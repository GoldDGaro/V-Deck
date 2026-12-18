"""Generate the two standalone Steam UI assets. Not part of setup or runtime."""

import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from sound import design

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parents[1] / "assets/launch"


def build(name: str, frames: int, hit: float) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["node", str(HERE / "render.cjs"), name, tmp], check=True)
        with ZipFile(ASSETS / f"{name}.zip", "w") as archive:
            for idx in range(frames):
                member = f"{idx}.webp"
                archive.writestr(ZipInfo(member), (Path(tmp) / member).read_bytes())
            audio = design(name, hit, frames / 60)
            archive.writestr(ZipInfo("sound.pcm"), audio, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    build("prism", 120, 0.82)
    build("eclipse", 132, 1.0)

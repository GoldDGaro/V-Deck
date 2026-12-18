#!/usr/bin/env python3
"""Sign the GitHub installers only after comparing them with a trusted local build."""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PUBLIC = PROJECT / "py_modules/vdeck/update-key.pem"


def compare(local: Path, remote: Path) -> None:
    """Allow zlib differences across build hosts. Require identical payloads and launcher."""
    if local.samefile(remote):
        raise ValueError("Provide separate trusted and downloaded builds")
    with zipfile.ZipFile(local) as expected, zipfile.ZipFile(remote) as artifact:
        if expected.namelist() != artifact.namelist() or artifact.comment:
            raise ValueError("Unexpected file list")
        prefix = min(i.header_offset for i in expected.infolist())
        if min(i.header_offset for i in artifact.infolist()) != prefix:
            raise ValueError("Unexpected launcher size")
        with local.open("rb") as a, remote.open("rb") as b:
            if a.read(prefix) != b.read(prefix):
                raise ValueError("Unexpected launcher")
        for x, y in zip(expected.infolist(), artifact.infolist(), strict=True):
            if (
                x.file_size != y.file_size
                or x.external_attr != y.external_attr
                or x.orig_filename != y.orig_filename
                or x.compress_type != y.compress_type
                or x.flag_bits != y.flag_bits
                or x.extra != y.extra
                or x.comment != y.comment
                or expected.read(x) != artifact.read(y)
            ):
                raise ValueError(f"Unexpected content in {x.filename}")
        if artifact.read("V-Deck/py_modules/vdeck/update-key.pem") != PUBLIC.read_bytes():
            raise ValueError("Unexpected update verification key")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--built", type=Path, required=True)
    parser.add_argument("--downloaded", type=Path, required=True)
    args = parser.parse_args()
    key = args.key.resolve(strict=True)
    if key.is_relative_to(PROJECT) or not key.is_file() or key.stat().st_mode & 0o077:
        raise ValueError("Keep the private key outside the repository with mode 0600")
    version = json.loads((PROJECT / "package.json").read_text())["version"]
    files = [f"V-Deck-v{version}{suffix}" for suffix in ("-Setup.run", "-Full-Setup.run", ".zip")]
    with tempfile.TemporaryDirectory() as tmp:
        for name in files:
            payload = Path(tmp) / name
            remote = args.downloaded / name
            if remote.is_symlink() or remote.stat().st_size > 64 * 1024 * 1024:
                raise ValueError("Unexpected release asset")
            payload.write_bytes(remote.read_bytes())
            compare(args.built / name, payload)
            signature = Path(tmp) / (name + ".sig")
            dgst = ["openssl", "dgst", "-sha256"]
            subprocess.run([*dgst, "-sign", key, "-out", signature, payload], check=True)
            subprocess.run([*dgst, "-verify", PUBLIC, "-signature", signature, payload], check=True)
        for name in files:
            destination = args.downloaded / (name + ".sig")
            with destination.open("xb") as out:
                out.write((Path(tmp) / destination.name).read_bytes())
            print(destination)


if __name__ == "__main__":
    main()

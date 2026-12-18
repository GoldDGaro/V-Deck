#!/usr/bin/env python3
"""Build deterministic install and complete corresponding-source ZIPs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import zipfile
from collections.abc import Iterable, Set
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
WORK = PROJECT.parent
DEFAULT_OUTPUT = WORK / "outputs"
EPOCH = (2026, 8, 31, 0, 0, 0)
LAUNCH_ASSETS = ("assets/launch/prism.zip", "assets/launch/eclipse.zip")
NATIVE_NAMES = {"amneziawg-go", "awg", "wireguard-go", "wg", "openvpn", "xray", "premium-api"}
INSTALL_FILES = {
    "main.py",
    "plugin.json",
    "package.json",
    "LICENSE",
    "README.md",
    "SECURITY.md",
    "SOURCE_OFFER.md",
    "THIRD_PARTY_NOTICES.md",
    "CHANGELOG.md",
    "TESTING-0.4.0.md",
    "TESTING-0.5.0.md",
    "backend/versions.json",
    "backend/NATIVE_BUILD.md",
    "backend/premium/BUILD.md",
}
SOURCE_REPOSITORIES = (
    "xray-core",
    "amneziawg-go",
    "amneziawg-tools",
    "wireguard-go",
    "wireguard-tools",
    "openvpn",
    "wolfssl",
)
COMMON_EXCLUDED_PARTS = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        ".token-optimizer",
        "outputs",
    }
)
PROJECT_SOURCE_EXCLUDED_PARTS = COMMON_EXCLUDED_PARTS | {"dist", "bin", "release", "third_party_src", "handoff"}


def _iter_files(root: Path, *, excluded_parts: Set[str] = COMMON_EXCLUDED_PARTS) -> Iterable[Path]:
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().lower()):
        relative = path.relative_to(root)
        if any(part in excluded_parts for part in relative.parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix in {".pyc", ".zip"}:
            continue
        if path.name == "index.js.map":
            continue
        yield path


def _write_file(archive: zipfile.ZipFile, source: Path, name: str, mode: int) -> None:
    info = zipfile.ZipInfo(name.replace("\\", "/"), EPOCH)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (stat.S_IFREG | mode) << 16
    archive.writestr(info, source.read_bytes(), compresslevel=9)


def _install_entries() -> Iterable[tuple[Path, str, int]]:
    for name in sorted(INSTALL_FILES):
        path = PROJECT / name
        if not path.is_file():
            raise FileNotFoundError(path)
        yield path, f"V-Deck/{name}", 0o644
    for directory in ("dist", "py_modules", "bin", "licenses"):
        root = PROJECT / directory
        if not root.is_dir():
            raise FileNotFoundError(root)
        for path in _iter_files(root):
            relative = path.relative_to(PROJECT).as_posix()
            mode = 0o755 if directory == "bin" and path.name in NATIVE_NAMES else 0o644
            yield path, f"V-Deck/{relative}", mode


def build_install(path: Path) -> None:
    with zipfile.ZipFile(path, "w", allowZip64=True) as archive:
        for source, name, mode in _install_entries():
            _write_file(archive, source, name, mode)


def build_setup(path: Path, install: Path, *, compact: bool = False) -> None:
    """Build a full installer or an update referring to unchanged installed files."""
    baseline: dict[str, str] = {}
    if compact:
        baseline = json.loads((PROJECT / "backend/setup-baseline.json").read_text(encoding="utf-8"))["sha256"]
    path.write_bytes(b'#!/bin/sh\nexec /usr/bin/python3 -I -B "$0" "$@"\nexit 1\n')
    with zipfile.ZipFile(install) as payload, zipfile.ZipFile(path, "a") as archive:
        hashes = {}

        def add(name: str, data: bytes) -> None:
            info = zipfile.ZipInfo(name, EPOCH)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            if name.startswith("V-Deck/"):
                hashes[name] = hashlib.sha256(data).hexdigest()
                # files.json always authenticates the actual final bytes. Anything
                # that has changed since the oldest supported core travels in full.
                if hashes[name] == baseline.get(name.removeprefix("V-Deck/")):
                    data = b"V-Deck-Installed-SHA256-v1 " + hashes[name].encode("ascii")
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

        add("__main__.py", (PROJECT / "setup/installer.py").read_bytes())
        add("vdeck/__init__.py", b"")
        for module in ("steam_entry", "release_version"):
            add(f"vdeck/{module}.py", (PROJECT / f"py_modules/vdeck/{module}.py").read_bytes())
        for item in payload.namelist():
            add(item, payload.read(item))
        for filename, target in (
            ("setup/launch.py", "launch.py"),
            ("setup/v-deck", "bin/v-deck"),
            ("setup/v-deck.service", "v-deck.service"),
            ("assets/v-deck.svg", "assets/v-deck.svg"),
        ):
            add(f"V-Deck/{target}", (PROJECT / filename).read_bytes())
        for name in LAUNCH_ASSETS:
            add(f"V-Deck/{name}", (PROJECT / name).read_bytes())
        add("files.json", json.dumps(hashes, sort_keys=True).encode())
    path.chmod(0o755)


def build_source(path: Path, research: Path) -> None:
    with zipfile.ZipFile(path, "w", allowZip64=True) as archive:
        for source in _iter_files(PROJECT, excluded_parts=PROJECT_SOURCE_EXCLUDED_PARTS):
            relative = source.relative_to(PROJECT).as_posix()
            _write_file(archive, source, f"V-Deck-source/V-Deck/{relative}", 0o644)
        # Only the two shipped animation archives belong in source. Ignore other local ZIPs.
        for name in LAUNCH_ASSETS:
            _write_file(archive, PROJECT / name, f"V-Deck-source/V-Deck/{name}", 0o644)
        for repository in SOURCE_REPOSITORIES:
            root = research / repository
            if not root.is_dir():
                raise FileNotFoundError(
                    f"Corresponding source is missing: {root}. Fetch the pinned repositories first."
                )
            for source in _iter_files(root):
                relative = source.relative_to(root).as_posix()
                _write_file(
                    archive,
                    source,
                    f"V-Deck-source/third_party_src/{repository}/{relative}",
                    0o644,
                )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--research-dir", type=Path, default=WORK / "research")
    arguments = parser.parse_args()
    arguments.output_dir.mkdir(parents=True, exist_ok=True)
    version = json.loads((PROJECT / "package.json").read_text(encoding="utf-8"))["version"]
    install = arguments.output_dir / f"V-Deck-v{version}.zip"
    source = arguments.output_dir / f"V-Deck-v{version}-source.zip"
    setup = arguments.output_dir / f"V-Deck-v{version}-Setup.run"
    build_install(install)
    full_setup = arguments.output_dir / f"V-Deck-v{version}-Full-Setup.run"
    build_setup(setup, install, compact=True)
    build_setup(full_setup, install)
    build_source(source, arguments.research_dir)
    sums = arguments.output_dir / "SHA256SUMS.txt"
    sums.write_text(
        f"{_sha256(install)}  {install.name}\n{_sha256(source)}  {source.name}\n{_sha256(setup)}  {setup.name}\n"
        f"{_sha256(full_setup)}  {full_setup.name}\n",
        encoding="utf-8",
        newline="\n",
    )
    manifest = {
        "version": version,
        "install": install.name,
        "source": source.name,
        "setup": setup.name,
        "setup_sha256": _sha256(setup),
        "full_setup": full_setup.name,
        "full_setup_sha256": _sha256(full_setup),
        "install_sha256": _sha256(install),
        "source_sha256": _sha256(source),
        "source_date_epoch": os.environ.get("SOURCE_DATE_EPOCH", "2026-08-31T00:00:00Z"),
    }
    (arguments.output_dir / "release-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

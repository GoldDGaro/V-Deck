"""SemVer ordering shared by the installer and GitHub updater."""

import re

VersionKey = tuple[int, int, int, bool, tuple[tuple[int, int | str], ...]]


def version_key(value: str) -> VersionKey | None:
    """V-Deck tags use SemVer without build metadata. Numeric identifiers sort numerically."""
    if len(value) > 96:
        return None
    match = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9a-zA-Z.-]+))?", value)
    if not match:
        return None
    major, minor, patch, suffix = match.groups()
    parts: list[tuple[int, int | str]] = []
    if suffix:
        for part in suffix.split("."):
            if not part or (part.isdigit() and len(part) > 1 and part.startswith("0")):
                return None
            parts.append((0, int(part)) if part.isdigit() else (1, part))
    return int(major), int(minor), int(patch), not suffix, tuple(parts)

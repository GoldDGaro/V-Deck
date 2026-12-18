from __future__ import annotations

import json
import unittest
from pathlib import Path

from vdeck.binaries import HASHES, VERSIONS, BinaryManager

PROJECT = Path(__file__).resolve().parents[1]


class BundledBinaryTests(unittest.TestCase):
    def test_awg_source_and_display_version_match_build_recipe(self):
        manifest = json.loads((PROJECT / "backend/versions.json").read_text())
        source = manifest["sources"]["amneziawg-go"]
        tag = source["tag"]
        self.assertEqual(manifest["components"]["amneziawg-go"]["version"], tag)
        self.assertEqual(tag, "v" + VERSIONS["amneziawg-go"])
        recipe = (PROJECT / "backend/Dockerfile").read_text().splitlines()
        self.assertIn("ARG AWG_GO_TAG=" + tag, recipe)
        self.assertIn("ARG AWG_GO_COMMIT=" + source["commit"], recipe)
        patch = (PROJECT / "backend/amneziawg-go-version.patch").read_text().splitlines()
        self.assertIn(f'+const Version = "{tag}"', patch)

    def test_runtime_integrity_manifest_matches_release_manifest(self):
        versions = json.loads((PROJECT / "backend" / "versions.json").read_text(encoding="utf-8"))
        expected = {name: details["binary_sha256"] for name, details in versions["components"].items()}
        self.assertEqual(HASHES, expected)
        BinaryManager(PROJECT / "bin").prepare()


if __name__ == "__main__":
    unittest.main()

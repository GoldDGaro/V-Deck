# Signing a V-Deck release

Starting with alpha.5, the updater requires a detached RSA-3072/SHA-256 signature for each installer. The release workflow builds the archives and publishes the preview. The maintainer signs the two verified downloads separately. They become available for in-app update checks when their signatures are present.

1. Review the tag and its build inputs. Build from the same clean source locally with the pinned dependencies. Keep the result outside the repository.
2. Download the corresponding GitHub release assets to a separate directory. Validate the SHA-256 list, the source archive, the installer and the plugin. Use the matching private key on the signing host only. Keep a protected backup. Losing the key requires a manual installation to establish a new trust anchor.
3. Run the signing tool from that reviewed checkout. It compares the local and downloaded launchers and archive contents, then verifies both new signatures with the pinned public key. Upload only the detached signatures.

```sh
tag="v$(node -p 'require("./package.json").version')"
repo=GoldDGaro/V-Deck
gh release download "$tag" -R "$repo" -D "$DOWNLOADED"
(cd "$DOWNLOADED" && shasum -a 256 -c SHA256SUMS.txt)
python3 scripts/sign_release.py --key "$SIGNING_KEY" --built "$BUILT" --downloaded "$DOWNLOADED"
gh release upload "$tag" -R "$repo" "$DOWNLOADED/V-Deck-$tag-Setup.run.sig" "$DOWNLOADED/V-Deck-$tag.zip.sig"
```

4. Verify both public downloads again from a fresh directory. Check the signature using the public key from the trusted checkout. For example, run the following command from the checkout for each installer.

```sh
openssl dgst -sha256 -verify py_modules/vdeck/update-key.pem -signature "$ASSET.sig" "$ASSET"
```

Do not commit the private key or put it in a release, source archive, log or test fixture. Use a separate temporary key pair for test updates.

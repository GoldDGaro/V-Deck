# Security policy

## Threat model and boundaries

V-Deck treats every imported configuration as hostile. Import validation must not execute configuration directives, follow symlinks outside the selected directory, copy absolute/traversal paths, or write to paths selected by the profile. OpenVPN hooks, plugins, user-supplied management settings, logging/output files, and other command-capable directives are rejected.

The unified installer runs the network service as root and the Steam and Decky clients as the selected desktop user.
A direct legacy Decky ZIP still requires the root flag. The unified installer keeps binaries and profiles under
/var/lib/v-deck, with private credentials separate from application files. The first setup accepts legacy profile files
owned by root or by the desktop UID confirmed through the elevation step. It refuses group or world write access,
links and special files. Data controlled by the desktop UID is revalidated offline from a private staging copy before
the service can use it. Legacy files stay in place. An explicit fresh installation skips import, while the same
checks for an active tunnel still apply. Uninstall retains the installed profiles.

Local clients send requests over a Unix socket. Linux peer credentials restrict access to the installing desktop UID
and root. Any process with that UID can request VPN operations. The service accepts explicit operations only, reads
bounded imports by value and keeps the user's home inaccessible in the systemd unit. Setup manages the Steam shortcut
as the desktop user. It skips Steam database edits when Steam is running or no unique account is selected.

Install V-Deck from a trusted source. The initial Setup package or standalone ZIP supplies the public key for
subsequent updates. Check the release digest before opening a downloaded installer. A checksum from the same
download location and the internal file list can detect damage but cannot independently authenticate a publisher.
Manual installation bypasses the running updater's signature checks.

Premium account refresh is on demand. The service stores the subscription summary alongside the local key.
Other devices' full identifiers, configuration data and the provider's raw account response stay out of
the UI, logs and persistent account cache. A device selection is scoped to a subscription, expires after
five minutes and is checked against a fresh account response. The current installation and ambiguous
labels cannot be revoked. After an uncertain result, refresh the list. A retained key can reclaim a slot.
Confirmation in the clients prevents accidental actions. Processes running as the authorized desktop
user can also call the service directly, including listing devices and requesting removal.

Network cleanup is ownership-scoped.

- interface names must match `vdeck-[0-9a-f]{8}`;
- routes are created and deleted with protocol marker `186`;
- firewall rules live only in `table inet vdeck`, whose ownership comment is verified before replacement or deletion;
- DNS is changed and reverted per V-Deck interface;
- processes are stopped only when PID, executable, and Linux process start time still match.

Secrets live in connection credential/config files with mode `0600` under directories with mode `0700`. They are not stored in shared metadata or passed on process command lines. Log and report sanitizers redact WireGuard keys, OpenVPN inline keys/certificates, passwords, tokens, and common credential forms. Public IPs are masked in exported reports.

## Signed GitHub updates from alpha.5

V-Deck checks the public GitHub Releases API for `GoldDGaro/V-Deck` over HTTPS on request. Test releases require
opt-in. The updater only accepts a newer version with the expected asset name, size, GitHub SHA-256 digest and
matching detached signature. It builds the download URL from the validated tag and rechecks release metadata
before downloading. The shared installation uses `-Setup.run`. The standalone plugin uses `.zip`.

V-Deck checks the downloaded bytes against the digest and verifies the accompanying `.sig` with
`/usr/bin/openssl` using RSA-3072 and SHA-256. The trusted public key comes from
`py_modules/vdeck/update-key.pem` in the running installation. Missing signatures, verification failures and an
unavailable verifier block installation. Archive checks include file paths, expanded size, CRCs, application
identity and version. V-Deck rechecks the staged file offline before installation. Disconnecting an active VPN
requires confirming the current session. A session change invalidates the request.

### Shared installation

From alpha.7, signed in-app updates can reference unchanged native tools and launch assets already in the
root-owned application tree. Only fixed paths are eligible. The installer holds the setup lock, checks the
source directory chain, file ownership, permissions, regular type, link count and SHA-256, then links the
verified inode into the staged tree. It never changes that inode in place. Missing or inconsistent files
stop the update before the service is stopped. Use the complete `-Full-Setup.run` for repair. The compact
package does not support first-time installation. Running `--check` only checks the package itself.

The service accepts version and digest identifiers for its own release selection. Local clients cannot supply
a command, an installer path or a download URL. The desktop UID remains a trust boundary for update requests.
A temporary systemd service revalidates the signed installer and runs it outside the VPN service so the latter
can restart. The installer locks the existing installation, checks the owner, components and source and target
versions, and requires an idle network. This path does not migrate profiles or edit Steam shortcuts.

Setup keeps the previous application, panel and service unit until the new services start. It attempts to
restore them on installation or startup errors. This is not a backup against power loss or storage failure.
Keep original configurations and a trusted installer separately.

### Standalone Decky ZIP

Decky receives a local ZIP path and expected digest. Its internal installer controls confirmation, replacement
and reload. Decky 3.3.1 may remove the previous plugin before extraction. Automatic rollback is unavailable.
V-Deck keeps settings outside the plugin folder and clears staged update files on the next plugin startup.

## Reporting a vulnerability

Do not post credentials, full diagnostic archives, VPN profiles, private keys, or unredacted public endpoints in a public issue. Reproduce with a synthetic profile when possible and include V-Deck/Decky/SteamOS versions, protocol, operation, and the stable error code.

Until a project security contact is published, report privately to the release maintainer through the repository's private security-reporting channel. If no private channel exists, publish only a minimal notification asking the maintainer to establish one.

## Operational recovery

If networking is unexpectedly blocked, manually switch the active connection OFF. V-Deck deletes `inet vdeck` only when its ownership marker is present, together with other owned tunnel resources. As a last-resort local recovery from Desktop Mode:

```text
sudo nft delete table inet vdeck
```

Do not flush the global ruleset.

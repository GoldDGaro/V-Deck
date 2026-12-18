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

Only run trusted installer builds. Verify the release digest before opening the installer. The internal file list
detects damaged payloads but cannot authenticate the package publisher. The shared service cannot install arbitrary
ZIPs or update itself through its local socket. Apply a matching Setup package to update both interfaces.

Network cleanup is ownership-scoped.

- interface names must match `vdeck-[0-9a-f]{8}`;
- routes are created and deleted with protocol marker `186`;
- firewall rules live only in `table inet vdeck`, whose ownership comment is verified before replacement or deletion;
- DNS is changed and reverted per V-Deck interface;
- processes are stopped only when PID, executable, and Linux process start time still match.

Secrets live in connection credential/config files with mode `0600` under directories with mode `0700`. They are not stored in shared metadata or passed on process command lines. Log and report sanitizers redact WireGuard keys, OpenVPN inline keys/certificates, passwords, tokens, and common credential forms. Public IPs are masked in exported reports.

## In-plugin updates for the standalone Decky ZIP

Manual checks read the public GitHub Releases API for `GoldDGaro/V-Deck` over HTTPS. Only newer versions with the exact installer filename and a GitHub SHA-256 digest are eligible. V-Deck rechecks GitHub metadata at download time, validates file size, SHA-256, plugin identity, version, archive paths, CRCs and available space. It then revalidates the cached ZIP offline against that selection before disconnecting the explicitly confirmed VPN session. If that session has changed, the request is rejected. The hash and ZIP both come from GitHub. This verifies integrity and still requires trust in the repository and its release process.

Decky receives a local ZIP path and the expected digest. Its internal installer controls confirmation, replacement and reload. Decky 3.3.1 may remove the previous plugin before extraction, so keep original profiles and a known working installer available. V-Deck keeps settings outside the plugin folder and clears staged update files on the next plugin startup.

## Reporting a vulnerability

Do not post credentials, full diagnostic archives, VPN profiles, private keys, or unredacted public endpoints in a public issue. Reproduce with a synthetic profile when possible and include V-Deck/Decky/SteamOS versions, protocol, operation, and the stable error code.

Until a project security contact is published, report privately to the release maintainer through the repository's private security-reporting channel. If no private channel exists, publish only a minimal notification asking the maintainer to establish one.

## Operational recovery

If networking is unexpectedly blocked, manually switch the active connection OFF. V-Deck deletes `inet vdeck` only when its ownership marker is present, together with other owned tunnel resources. As a last-resort local recovery from Desktop Mode:

```text
sudo nft delete table inet vdeck
```

Do not flush the global ruleset.

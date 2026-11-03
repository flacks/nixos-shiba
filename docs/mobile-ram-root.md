# Encrypted root delivery into RAM

`mobile-ram-root-source` extends the qualified device/SSH source. The optional
`mobile.boot.stage-1.ramRoot` module is enabled by `headless-ram-root.nix` and
requires key-only SSH with cgroup retirement, the fixed RAM backing file and
the `mobile-root` mapper. Other profiles leave it disabled.

PID1 creates `/run/shiba-ram-root` on the mounted tmpfs, publishes `ready.json`
and cooperatively waits for delivery while feeding the watchdog and progress
socket. Protocol 1 binds the receipt to a fresh 32-byte kernel RNG nonce,
ciphertext size and SHA256, and the exact expected system store path. It
does not depend on the minimal kernel's absent SYSCTL boot-ID interface.

The receiver checks ownership, permissions, file type, same-tmpfs identity,
link count and bounds before opening files. Held descriptors and inode checks
bind hashing to the payload. Helpers have specific-child waits and deadlines;
failures retire those children before the task returns. Receipt arrival or
helper completion first observed at/after expiry is refused. Only a verified
payload is published as `/run/shiba-ram-root/root.luks`. The LUKS task depends
on delivery; switch-root checks the actual mounted generation before accounting
for an attempt or retiring SSH and transferring watchdog ownership.

`tools/mobile-ram-root-upload.py` requires a read-only, single-link LUKS2 input,
its expected hash, exact generation, receiver attempt ID, pinned known-hosts
file and a fresh host record. Run it with `python3`; `--help` lists its explicit
arguments. It hashes the held input descriptor before admission, streams once
over authenticated SSH, rechecks readiness and submits the receipt. The record
is file- and directory-synced before each remote write admission. An ambiguous
failure retains that admission and performs no automatic retry or remote cleanup.
`completion-submitted` means only that the SSH command returned successfully;
receiver verification, unlock and boot need separate evidence.

The sender closes and makes the payload read-only before publishing it. A
private transfer directory owns the transaction; the completion receipt is
closed before a same-tmpfs rename. BusyBox `mv -n` checks before plain `rename`,
so this is not atomic no-replace protection against a competing privileged
writer. The normal single-uploader contract and staging-absence check apply.

## Verified boundary

Evidence is under
`~/Sources/linux/pixel8-shiba/artifacts/mobile-ram-root-delivery-20261102`.
`device-validation-2` passes 41 maintained host/module controls, including
unchanged identities for the 24 packages at the preceding `b4100e1` baseline.
Deadline controls fail against the old source and pass against the correction.
`native-busybox-2.json` executes the actual corrected task as ARM MRuby PID1
in private namespaces with the selected BusyBox 1.37.0 package. All six valid,
replay/hash/FIFO and timeout cases retire their children and delegated units.
The sender's actual shell fragments run in these fixtures; SSH, cryptsetup
and the root contents are modeled.

These checks do not qualify the final stripped initrd utilities, Dropbear
authentication, a complete LUKS/ext4 root, hardware watchdog transfer or a
Mobile boot. Full-system kernel support and image sizing remain prerequisites:

- SYSCTL is absent; normal systemd journal storage and PrivateTmp need it.
- NETFILTER is absent while the evaluated firewall is enabled.
- The kernel accepts gzip, not xz; the qualified ramdisk window is 15 MiB.
- `/run` currently has a 25% tmpfs cap, below the proposed 3 GiB payload limit.
  Measure the complete generated root, LUKS overhead and remaining RAM before
  setting deployment limits.

The raw ext4 producer is `config.mobile.outputs.generatedFilesystems.rootfs`.
It must contain the system closure, Nix registration and watchdog marker.
No phone partition write or boot is authorized by these source checks. The
separately frozen stage83 cold filesystem reopen trial remains pending.

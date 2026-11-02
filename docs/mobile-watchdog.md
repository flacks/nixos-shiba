# Mobile watchdog ownership on Shiba

The diagnostic init feeds the watchdog for900s. A normal encrypted Mobile boot
needs ownership while waiting for a passphrase and while activating the selected
generation. NixOS runs activation before systemd, so simply closing the stage1
descriptor at exec would leave that work inside a60s hardware timeout.

`mobile-watchdog-source` layers this implementation over the qualified
`mobile-headless-source`. The original Mobile input and existing package outputs
remain available. Nothing enables it in a phone image yet.

For a future `google-shiba` device configuration using this source:

```nix
mobile.boot.stage-1.shibaWatchdog.enable = true;
```

The module requires Mobile stage1, classic NixOS stage2 and the final watchdog
release hook. It rejects stage0/kexec, another device name, another manager
watchdog policy, or commands appended after the release. It does not configure
root storage, SSH keys or encryption.

PID1 opens only the standard Zuma/S3C watchdog once, after verifying its sysfs
identity, device number, driver, compatible, nowayout and60s timeout. The
descriptor stays close-on-exec. Its task precedes udev startup; the scheduler,
synchronous command waits, input waits and SSH LUKS wait cooperatively feed at5s
intervals. This checks owner event-loop liveness, without inventing child-command
progress deadlines. Wrong state or failed readback latches feeding off.

Before switch-root, PID1 validates a read-only marker and bridge executable in
the selected generation. It passes a duplicate of its existing watchdog as the
bridge's stdin. Its full private readiness record is published atomically,
without replacing an existing name. After it proves the child's PID/start time,
parent pings stop. The C bridge feeds through mount moves and activation under
one fixed300s monotonic deadline. Open run/proc directory descriptors survive
the move. Its root-only Unix control checks peer credentials, direct parent1
and process start time; final release also checks retirement through pidfd.

The last postBootCommands line execs the release client. It acknowledges the
bridge's close and retirement before returning to PID1's stage2 script, which
then starts systemd. Manager runtime, reboot and kexec watchdog timeouts are60s
on `/dev/watchdog0`. A failed release parks the client so Bash cannot ignore an
error and continue. A failed bridge stops feeding while retaining its descriptor.

A fatal stage1 error stops its still-owned, unreaped bridge child with SIGSTOP
before diagnostic output, and ensures PID1 parks even when output raises. This
works after mount moves and retains descriptors without a
close keepalive. An exited/unowned child PID is cleared before any later signal.
The hardware watchdog remains responsible for recovery. After an admitted
release, a later acknowledgement failure parks the client while the still-running
nowayout timer expires; it cannot retain a descriptor already closed for release.

Host tests execute the reconstructed Ruby, actual Nix module and actual C
transport. Device/filesystem boundaries are modeled; Unix credentials, proc
identity, pidfd retirement and private-file writes use real host syscalls.
They cover refusal, failure latching, wait hooks, generation compatibility,
handoff ordering, bounded timing, malformed requests and unowned-file cleanup.

Source `f96c7f9` is integrated and privately pushed after independent review.
All21 prior package identities are unchanged. Thirty-six host checks pass. The
realized source changes8 files and adds6, leaving817 other nodes unchanged.

Native Pyrocene builds produced a72,024-byte AArch64 bridge, a72,608-byte
transport model and168,089-byte base init. MRuby2.1.2 compiler/loader and the
bridge/model derivations were reused after the final Ruby correction. All
builds are terminal; source2 took3.12s and userspace2 took2.32s.

Native probe4 passed six steps on private builder RAM: compile the actual owner
plus ABI probe; refuse ordinary-PID adoption while preserving its Error reason;
exercise real File/stat/realpath/monotonic/syswrite APIs and close-on-exec stdin
descriptor duplication through an actual child/wait; refuse all three ordinary
bridge entry modes; and run the real ARM Unix/proc/pidfd transport against
private regular files. The transport forces the readiness publication boundary,
spans a keepalive interval with invalid input and preserves occupied readiness.
Six protected source/ELF/bytecode copies and exact receipts are under
`~/Sources/linux/pixel8-shiba/artifacts/mobile-watchdog-20261102/`.
Independent native assessment accepted these boundaries with no findings,
receipt SHA256
`96803a4dda129e6cb5aa6ccc95a8de238e81f01f8029330c83d5ed5b9ea05ca8`.

Failed probes1–3 are preserved. They stopped at the ordinary-PID guard because
MRuby2.1's bare `raise` creates an empty RuntimeError rather than rethrowing.
Four explicit Error-object rethrows fix that compatibility gap. Native probe4
uses the corrected realized source; earlier failures are not positive evidence.
Source review also found and corrected partial readiness publication and fatal
output preceding ownership stop; their reproductions remain in the evidence.

The base init explicitly uses tasks=[]; it excludes generated Dropbear and a
complete device/root configuration. The native probe does not execute PID1 init,
open a watchdog, mount filesystems or use a phone. Hardware adoption/readback,
switch-root, activation timing, systemd takeover and deliberate failure resets
remain unproven. This slice does not consume the frozen stage83 storage trial.

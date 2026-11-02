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
The hardware watchdog remains responsible for recovery.

Host tests execute the reconstructed Ruby, actual Nix module and actual C
transport. Device/filesystem boundaries are modeled; Unix credentials, proc
identity, pidfd retirement and private-file writes use real host syscalls.
They cover refusal, failure latching, wait hooks, generation compatibility,
handoff ordering, bounded timing, malformed requests and unowned-file cleanup.

Native MRuby compilation and native bridge qualification are pending. Hardware
adoption/readback, switch-root, activation timing, systemd takeover and deliberate
failure resets remain unproven. This source work makes no phone writes or boots
and does not consume the separately frozen stage83 storage trial.

# RAM SSH and PID1 diagnostic, stage68

Prepared on 2026-10-28; not booted on Shiba. This is the first step toward a
stable remote development environment, followed by read-only UFS and encrypted
Mobile NixOS. It does not yet qualify sustained service or an installed system.

The stage67 UART ends its PID1 heartbeat/state sequence at uptime5.66, just
before the synchronous outbound ping. The independent kernel watchdog worker
continues through60.64. A blocked ping is a hypothesis, not an attributed cause
or a whole-kernel-hang diagnosis. Stage68 moves that optional probe into one
background worker, logs entry/exit and process state, and retains independent
PID1 heartbeats. The packed BusyBox timeout also bounds the ordinary command
case; an unkillable kernel wait still needs hardware diagnosis.

The exact stage67 kernel, release, compressed kernel bytes, four-DTB bundle,
USB handoff and watchdog code are reused. The feed window remains60seconds;
afterward the inherited watchdog stays active. This deliberately isolates the
userspace change. It is not the longer watchdog ownership implementation.
Block storage, modules, I2C diagnostics and GPU remain disabled.

`tools/ram-debug-init.sh` sets up RNDIS and starts
`tools/ram-debug-sshd.sh` independently of the diagnostic probe. The link uses
serial `shiba-debug68`, host MAC `02:68:00:00:00:01`, target MAC
`02:68:00:00:00:02`, host172.16.88.1/30 and target172.16.88.2/30.
SSH listens on target port22; the existing RAM HTTP proof remains on8080.

SSH permits the racecar and ruin operator public keys. Password login and TCP
port forwarding are disabled. The Ed25519 host key is generated in RAM under
`/run/ssh`; no private key is built into the initramfs or Nix store. Bind the
client's known-host entry to the public key emitted over the independent UART
capture. Do not substitute unauthenticated host-key acceptance. The image
contains public authorization only, not a disk-unlock credential.

## Verification

`tests/ram-debug-runtime.py` exercises the actual supervisor helper with a
deliberately blocked packet-command boundary. Three heartbeats and supervisor
completion remain runnable. `tests/usb-rndis-init.py --debug` executes the real
gadget setup against a disposable configfs model, covering the expected
identity, wrong-controller refusal and failure before UDC binding. The old
stage67 setup test still passes.

The exact packed userspace was executed natively on Pyrocene in isolated
mount/network/PID namespaces with a disposable RAM chroot. Twelve checks pass:
the real timeout applet, three authenticated SSH commands, wrong-key rejection,
password/none rejection, TCP-forwarding rejection, a live PTY session, private
file permissions, and empty-authorization refusal with no listener. Synthetic
owner/stranger credentials exist only in the temporary native test; this is
not proof of the owner's login or kernel execution on Shiba.

The native harness models `/dev/tty`, which target devtmpfs normally creates,
and replaces kmsg with a RAM file. Its initial PTY failure was traced to SSH's
inherited stdin EOF: master close caused SIGHUP before shell setup. Keeping
client input open resolved the failure on the same candidate. Neither adding
the modeled tty node alone nor changing target kernel code was the fix.

Private artifact root:
`~/Sources/linux/pixel8-shiba/artifacts/mainline-ram-debug-68/`.
Candidate: `image-v1/boot-mainline.img`, 19,599,360bytes,
SHA256 `8ca3a54f41477dc6f5bb596ddda79fffc80a9a5f81abb81fea097ab340f3eca8`.
The14,828,243-byte compressed ramdisk leaves900,397bytes before the DTB load
address. Independent archive review compares all packaged closure files and
symlinks to immutable store content and verifies the legacy header/extents.
The Dropbear ARM package was substituted from the pinned Nixpkgs cache and
executed natively; there was no new kernel compile or local/emulated ARM build.

## Next attended trial

After approval of this exact image: one bootloader entry, one fastboot RAM boot,
temporary addressing of only the identified host RNDIS interface, UART-bound
SSH host identity, repeated SSH commands and a PTY check within the bounded
window. Require heartbeats beyond the outbound probe, matching kernel/trial
identity and process observations. Remove only the host address added for the
test. Keep both jig cables attached through watchdog/stock recovery and verify
GrapheneOS B afterward. No partition, slot, PMIC policy or modem write belongs
to this trial. A persistent installation needs a separate layout and recovery
transaction.

Previous: [First RNDIS link](usb-rndis.md).

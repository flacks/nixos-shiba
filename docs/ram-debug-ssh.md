# RAM SSH and PID1 diagnostic, stage68

On 2026-10-28, one attended RAM boot verified authenticated SSH, repeated
commands and a live PTY on Shiba mainline. GrapheneOS B returned with its
firmware baseline unchanged. This establishes a bounded debug shell; a longer
debug window, read-only UFS and encrypted Mobile NixOS remain next.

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

## Hardware result, 2026-10-28

One bootloader-entry command timed out, but the later exact Fastboot and live
UART checks proved it completed; no second entry was submitted. One fastboot
RAM boot of the reviewed image returned exit0. The host identified USB serial,
MAC and interface index, passed three ICMP exchanges and the exact HTTP proof,
then trusted the SSH host key captured independently over UART.

Three separate operator-key SSH logins returned the exact trial/kernel proof,
with five seconds between logins. Checked reads captured uptime14.24, PID1
status, a successful target-to-host ping and SSH server logs. A live-input PTY
returned its exact proof. All five SSH invocations exited0. The host removed
its own temporary IPv4 address successfully; independent readback confirmed it
absent. The interface had already been UP, so no link-down inverse was owed.

UART recorded twelve watchdog feeds and expiry at60640ms. The complete slice
through expiry passes the maintained observer using the stage68 trial identity.
The extended capture contains28 PID1 heartbeats through uptime136.42, before
stock recovery logs. This proves progress beyond the previous reporting
boundary. It does not establish the old stall's cause: the probe now runs in
background, and the host address also stays present longer for SSH testing.
No claim of hours-long SSH availability or complete USB/power ownership follows.

The first host-tester invocation omitted its directory argument and failed
before attempt reservation or any command. The corrected invocation reserved
and completed the single host test. The image and frozen helpers were unchanged.
The read-only collector closed at the boot-relative240-second deadline with
875,993bytes, no errors and zero serial bytes written; its longer total elapsed
311.43seconds includes preboot capture. No collector process remains.

At20:59:27 UTC ADB verified GrapheneOS2026102101/B, bootcomplete1, bootloader
`ripcurrent-17.0-15681527` and radio `g5300i-260604-260807-B-16036236`, matching
the baseline. The owner reports GrapheneOS unlocked. Reset properties were
`kernel_panic` / `kernel_panic,bug`; the initial reset cause and exact restart
count are not established. No agent return-reboot command was issued.

The stage68 entry/RAM-boot/host-test approval is consumed. No flash, slot,
storage, PMIC-policy, modem or eUICC operation occurred. Preserve the original
manifest and reviewed session artifacts; future trials need a fresh scope.

Next: extend the bounded debug window and qualify read-only UFS access. Keep
GrapheneOS B and its existing firmware/provisioning as the recovery reference.

Previous: [First RNDIS link](usb-rndis.md).

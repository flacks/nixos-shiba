# Pixel 8 Mobile device and encrypted RAM-root profile

The experimental `devices/google-shiba` target evaluates the real pinned Mobile
NixOS and NixOS modules with the qualified Shiba kernel in both stages. It is
headless, uses serial output, and retains the existing USB controller, RNDIS
identity and static `172.16.88.2/30` link to host `172.16.88.1`.

`nix/evaluate-shiba.nix` takes explicit authorized public keys and the qualified
stock DTB. No private key, passphrase or user data belongs in the Nix store.
The board uses Google Zuma hardware metadata rather than the generic ARM device.
Its Android boot header/offsets come from the unpacked, working Shiba image.
Generic Android flash-all scripts are not this port's deployment mechanism.

The profile requests an ext4 root on `/dev/mapper/mobile-root`, backed by the
LUKS file `/run/shiba-ram-root/root.luks`. Automatic partition growth, root
resize and swap are disabled. Stage 1 accepts authorized keys for SSH password
entry; stage 2 uses key-only OpenSSH and one networkd owner for the same USB link.
The [RAM delivery task and host uploader](mobile-ram-root.md) now implement the
delivery dependency before unlock. Full image preparation, sizing and hardware
boot remain unqualified. This profile is not an instruction to format a phone
partition.

## Module compatibility and SSH ownership

The additional Mobile source patch preserves actual NixOS kernel predicates
when explicitly requested, adds typed USB identity/controller/MAC/descriptor
options, and waits for the selected controller before binding the gadget last.
Legacy USB defaults retain their existing command transcript.

For the pinned NixOS version, Mobile supplies its own initrd without setting the
removed scripted-initrd option. LUKS JSON projects only the four fields consumed
by Mobile, avoiding removed option tombstones. The kernel adapter exports its
actual normalized config file for NixOS consumers; this is passthru metadata
and preserves the qualified kernel derivation.

Stage-1 Dropbear daemonizes after binding its socket, then publishes its PID
non-atomically. The task waits for a complete newline-terminated PID, validates
the adopted child against its executable and `/proc` start time, and waits for
that exact child when retiring it. No global process-name kill is used.

Shiba additionally opts into an exclusive cgroup2 SSH scope. The launch script
joins it before executing Dropbear, so connection processes and background
descendants inherit it even when they call `setsid()`. PID1 stays outside.
Before switch-root, the task verifies the captured scope identity, issues
`cgroup.kill`, waits for `populated 0` and the listener's specific child reap,
then removes the empty scope. Failed or ambiguous retirement stops the pivot.
This contains the owned process tree; an authorized root explicitly migrating
out of its cgroup is outside that ownership contract. The option defaults off
for kernels without `cgroup.kill`.

## Verification and remaining boot work

`tests/mobile-device-profile.py EVIDENCE --dtb PATH --authorized-key PUBKEY`
reconstructs the patch with GNU patch, runs the actual Ruby task code over
modeled boundaries, evaluates actual NixOS requirements and full ARM products,
and checks preservation of all existing package identities. It never realizes
the ARM products locally. `tests/mobile-device-ssh-native.py SOURCE RECEIPT`
uses the qualified ARM MRuby on Pyrocene in private PID/mount/user namespaces;
the launcher is modeled by a private AF_UNIX daemon. The cgroup cases use only
an automatically collected delegated user service on that builder.

Current source evidence is under
`~/Sources/linux/pixel8-shiba/artifacts/mobile-device-profile-20261102`.
The integrated source layer realizes natively and exactly matches the reviewed
832-leaf reconstruction (seven modified, one added, 824 unchanged). Fourteen
source/evaluator checks preserve all 24 package identities from the qualified
`b4100e1` baseline. Seven ARM MRuby groups cover actual PID1 adoption, retirement
and delegated cgroup cleanup, with the launch boundary modeled as described
above. The package comparison pins that earlier Git revision, so integration
cannot move its baseline to the candidate itself.
The source/native boundary tests do not prove a complete Mobile boot, actual
Dropbear authentication, watchdog adoption/handoff or stage-2 network takeover.

The delivery layer adds a private attempt nonce, size/hash/generation receipt,
an explicit LUKS dependency and mounted-generation validation. Its maintained
suite also preserves the earlier module, USB and SSH controls. See the delivery
notes for the actual ARM and BusyBox evidence and its limits.

The remaining boot prerequisites are RAM geometry and encrypted-container
qualification. The [separate system profile](mobile-system-kernel.md) now qualifies
the compiled kernel and xz initrd with the needed SYSCTL/firewall support.
The complete generated plain ext4 root is measured, but exceeds the present
tmpfs allowance before LUKS overhead. Align RAM limits and filesystem headroom,
construct the complete encrypted container, then qualify actual SSH unlock,
systemd/OpenSSH, watchdog transfer and USB network takeover. No persistent phone
write is part of this slice.

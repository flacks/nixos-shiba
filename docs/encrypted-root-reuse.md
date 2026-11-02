# Encrypted-root reuse map for Shiba — 2026-10-30

Current November 2: stage82 qualified the encrypted fixture transaction,
ciphertext persistence and original recovery. Stage83's fresh-kernel reopen
packet is reviewed but still awaits its existing owner approval. Separately,
the [read-only stage2 profile](stage2-readonly-kernel.md) now retains all 18
pinned systemd requirements through native ARM64 normalization while disabling
every storage write-test exception. Its full Image now compiles and links
natively, including eight audited driver objects built with warnings as errors.
The separate [headless LUKS source bundle](headless-luks.md) now adds authenticated
SSH password input and passes source/module and native MRuby ABI checks. Its
full positive SSH/TTY unlock, generated init/device integration and hardware
execution remain unproven. Watchdog owner handoff and runtime with the new
kernel profile remain open. The original source mapping below is retained as its
October 30 baseline, including comparisons with the older RAM fixture profile.

Read-only mapping of instantnoodle local6ac5da4 (master was26ahead of origin;
pre-existing daily-apps.nix edit left untouched) and its exact Mobile NixOS
pinb9bc743, materialized at /nix/store/rzhxikpqdwhx7f2jij58jsa5cpqfzn4w-source.
The JSON companion pins inspected source bytes. No OnePlus commands, source
edits or fixture executions were performed.

## Existing contract to preserve

system/mobile/oneplus8/encrypted-root.nix expresses:
ext4backing under/run/initramfs -> encrypted-root.luks loop backing ->
boot.initrd.luks.devices.mobile-root -> /dev/mapper/mobile-root -> ext4root.
It keeps the backing mount alive across switch-root, disables autoResize,
sets fallbackToPassword, and excludes backing/unlock during standalone recovery.
automaticUnlock=true is a OnePlus default tied to Keymaster; it is not a Pixel
key-release implementation. The backing partition UUID is operator-specific.

The pinned generic modules/luks.nix accepts per-mapper fixed argv unlock
providers and prerequisite mounts; successful exit must create a real block
mapping. There is no shell/passphrase argument. Provider failure reaches
password recovery only when fallbackToPassword is enabled. The generic
stage1SSH module provides key-only login, forwarding disabled and a per-boot
RAM host key; its listener is a SwitchRoot dependency.

## Real integration gaps

Pinned modules/initrd-boot-gui.nix asserts GUI for LUKS. boot/init/tasks/luks.rb
unconditionally depends on Splash and asks via Progress.ask; the latter waits
on the progress IPC reply socket. SSH enablement alone supplies no headless
passphrase consumer. Standalone recovery also requires GUI. Shiba currently
has no qualified display/input path, so headless input/recovery is real work.

The pinned boot Task scheduler runs task bodies synchronously. No watchdog
integration is present in boot/. A keepalive only in the outer task-resolution
loop would miss blocking passphrase/cryptsetup/recovery/generation operations.
The new Shiba PID1 watchdog must have an explicit owner and tested handoff into
real stage2; current900s diagnostic policy is not the installed-system policy.

The stage79 Shiba initrd occupies14834509compressed bytes and leaves894131B
before the stock DTB load address. The [compact userspace measurement](crypto-userspace.md)
reduces the same harness plus selected crypto/ext4/SSH tools to8619983gzip bytes.
The full MRuby/headless unlock and NixOS closure still needs measurement.
UFS sustained writes/filesystems and the reviewed
16/32GiB Android/Linux allocation remain separate gates;78only reads storage.

## Reusable verification versus historical transactions

recovery-passphrase.py is an explicit optional hidden-terminal enrollment tool
with independent verification and protected before/after headers. Its current
password launcher and provision/enroll/copy workers bind historical OnePlus
image geometry, firmware and wrapped credentials. Do not replay or generalize
those transactions onto Shiba. Root-worker normal checks cover rendering and
source contracts; actual hidden cryptsetup tests are opt-in. The separately
named mobile-nixos-root-fixture is a dm-verity/squashfs switch-root fixture,
not proof of LUKS password recovery. Its mounted generation/path checks are
reusable patterns.

A narrow first regression for headless Mobile stage1 should prove a configured
password-input backend removes the Splash dependency and reaches unlock only
after authenticated networking, while retaining a protected prompt and real
mapper verification. The current pin fails that capability contract. Pair
future watchdog integration with actual PID1 waiting/slow-child/handoff tests;
keep independent recovery reachable with installed root unavailable. These
are next boundaries, not implemented behavior or hardware acceptance.

## Kernel boundary before stage2

The separate [RAM crypto profile](crypto-ram-kernel.md) adds loop/dm-crypt/ext4,
but it is still a fixture kernel. Compared with pinned nixpkgs' systemd module,
11 of its 18 declared kernel options are off or absent, including cgroups,
inotify, file handles, userspace hash algorithms, autofs, tmpfs ACL/xattrs and
seccomp. Architecture-specific entries such as DMIID need ARM64 Kconfig
resolution rather than a blind enable list. NixOS skips those module assertions
when a supplied kernel exposes `features`; this comparison is not an evaluated
NixOS failure or a runtime test.

The pinned Mobile generic kernel fragment also requests `BLK_DEV_BSG=yes`,
while current `SHIBA_UFS_TEST_SUPPORTED` requires it disabled. Importing that
fragment unchanged cannot preserve the present UFS guard; strict normalization
must reject the lost requested Shiba feature. Reconcile it explicitly when
building the actual system profile. Source hashes and the exact parsed systemd
list are in artifacts/crypto-ram-kernel/stage2-kernel-gap-1.json outside Git.

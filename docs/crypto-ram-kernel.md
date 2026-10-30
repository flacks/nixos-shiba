# Kernel support for a RAM-backed encrypted filesystem

`packages.aarch64-linux.kernel-crypto-ram-config` and `kernel-crypto-ram`
extend the separate watchdog-trace profile with built-in loop devices,
device-mapper, dm-crypt and ext4. Two loop devices are pre-created. Generic
AES/XTS and ARM64 Crypto Extensions are included; the latter registers only
when the CPU supports it. Kernel keys permit ordinary cryptsetup keyring use.
Ext4 includes POSIX ACLs and security-label attributes for later root reuse.
File locking supports cryptsetup's default LUKS2 metadata locks.
The release suffix is `-shiba-crypto-ram1`.

This profile prepares a disposable tmpfs file -> loop -> LUKS2/dm-crypt ->
ext4 test. It retains `SHIBA_UFS_READ_ONLY`, the strict requested-symbol
verifier and the retired-path guard. UFS prefix/block writers, SCSI generic
and BSG interfaces, devmem, CPU idle/hotplug and system sleep stay disabled.
The hardware-qualified trace profile and its package outputs stay unchanged.
No watchdog count, divider, ping or reset control is modified. Stage79's
[unresolved reset behavior](watchdog-stage79.md) still applies.

Before realizing the kernel, require reviewed canonical source, native
aarch64 Pyrocene execution, explicit builders with local jobs disabled, and
the persistent ccache wrapper. Normalize through Kconfig, reject any lost
requested setting, compare `olddefconfig`, then compile/link the complete
Image and inspect its symbols and the five existing strict bring-up objects.

Normalization and compilation establish kernel facilities, not mapped crypto
I/O. The [compact userspace fixture](crypto-userspace.md) has separately
exercised LUKS passwords and ext4 regular files. Actual loop/mapper activation,
mounted filesystem I/O and reopen/wrong-password/cleanup behavior on Shiba
still need a fresh reviewed RAM image and an approved trial. That trial can
leave all physical UFS read-only. UFS filesystem persistence, partition
allocation and a headless Mobile NixOS unlock/recovery/watchdog handoff are
later steps in the [encrypted-root reuse map](encrypted-root-reuse.md).

## Native qualification — 2026-10-30

Source4b5fdaa with unchanged Linuxff7ade81 passed native Pyrocene normalization
and full Image/vmlinux link. All121 requests survive Kconfig and olddefconfig is
unchanged. All previously enabled normalized settings remain enabled. The five
existing bring-up objects pass exact compiler/standalone `-Werror` command and
AArch64 REL checks. Loop, crypt target, ext4 and XTS symbols are present; UFS
data-write paths, SG/BSG, devmem, sleep, idle and hotplug remain disabled.

Qualified output: /nix/store/djjy6jaks06x623sd5gdl91ip5ryvlpd-shiba-crypto-ram-kernel-7.3-rc7.
This is the profile with the existing five strict-object flags/captures added
by the evidence controller. Release7.3.0-rc7-shiba-crypto-ram1; raw Image8335368B,
SHA256 cf7ff1920395ac950afc766d05f83df1e14bfa9c663eebcc4eaf2b293b3fce97.
The explicit builder used localjobs0 and persistent /var/cache/ccache. All seven
pre-existing package derivations are unchanged. No new boot image or phone trial
was produced here. Evidence: ~/Sources/linux/pixel8-shiba/artifacts/crypto-ram-kernel/.

## Stage80 file-locking gap

The first RAM trial reached mainline, RNDIS/SSH and read-only UFS, but LUKS2
formatting failed with `Cannot format device /dev/loop0.` Cleanup completed and
the worker exited. The original qualified config omitted `FILE_LOCKING`; its
actual `__arm64_sys_flock` stub returns `ENOSYS`. Default LUKS2 header writes
require that syscall. The earlier rootless regular-file test used
`--disable-locks`, so it did not cover this kernel dependency.

A fresh packed ARM differential reproduces the same format error when seccomp
returns `ENOSYS` for `flock`; default locking succeeds without the filter, while
`--disable-locks` masks the failure. The crypto profile now requests
`CONFIG_FILE_LOCKING=y` and keeps metadata locking enabled. Native normalization,
full kernel qualification and another reviewed phone trial remain before the
correction is hardware-qualified. The release label is retained; exact config,
kernel and boot-image hashes distinguish the candidates. Later dm-crypt/ext4
I/O can still expose additional dependencies. Evidence:
~/Sources/linux/pixel8-shiba/artifacts/mainline-ram-crypto-80/native-locking-2/.

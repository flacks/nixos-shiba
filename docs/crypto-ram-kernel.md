# Kernel support for a RAM-backed encrypted filesystem

`packages.aarch64-linux.kernel-crypto-ram-config` and `kernel-crypto-ram`
extend the separate watchdog-trace profile with built-in loop devices,
device-mapper, dm-crypt and ext4. Two loop devices are pre-created. Generic
AES/XTS and ARM64 Crypto Extensions are included; the latter registers only
when the CPU supports it. Kernel keys permit ordinary cryptsetup keyring use.
Ext4 includes POSIX ACLs and security-label attributes for later root reuse.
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

# Read-only stage2 kernel prerequisites

The active objective remains full UFS/RNDIS/SSH operation on Shiba, followed by
encrypted Mobile NixOS. Stage83's reviewed cold-reopen packet is frozen and
awaits its existing owner approval. This independent source slice must leave
its code, image bytes, limits, runtime and approval state unchanged.

The qualified restore kernel deliberately lacks cgroups, inotify, file handles,
AF_ALG hashes, autofs, tmpfs ACL/xattrs and seccomp. Those are concrete missing
prerequisites in pinned NixOS's systemd module. A full stage2 root needs them
even after the current encrypted fixture succeeds. Normalizing a separate
profile can resolve that boundary before another phone operation is authorized.

## Choice

Add a distinct `stage2-readonly` profile from the qualified restore request.
Preserve the USB, UFS, normal watchdog, crypto/ext4 and single built-in driver
configuration. Remove the raw restore exception as well as every other write
test, and retain normal disks read-only. Give it a unique kernel release suffix.
Add the pinned systemd requirements and their actual ARM64 Kconfig prerequisites;
in particular DMIID depends on ARM64 DMI, which depends on EFI. EFI support is a
kernel capability, not a claim that this phone boots through EFI or has DMI data.

Changing stage83 would discard a reviewable hardware candidate while its real
proof is still pending. Enabling unrestricted production UFS writes now would
combine kernel prerequisites with the unapproved Android/Linux root allocation.
The separate read-only profile is the next RAM stage2 integration foundation.
It does not replace the cold-reopen or future writable-root qualification.

## Work and evidence

1. Add regression controls to the actual profile verifier: systemd prerequisites
   must be built in, every raw/filesystem write exception must remain disabled,
   and existing filesystem/restore profile behavior must remain valid.
2. Add the complete explicit config request and separate config/kernel outputs.
   Preserve the existing guards and finite watchdog boot-owner policy; do not
   introduce a forever-feeding daemon or claim a stage2 owner handoff.
3. Independently review and integrate the source before any realization. Gate
   the exact native aarch64 config derivation's CC and HOSTCC ccache wrappers
   and persistent cache, then normalize only on Pyrocene with local jobs off.
   Require every explicit request to survive allnoconfig/olddefconfig unchanged.
4. Inspect the actual normalized result against the systemd list and storage
   exclusions. Keep the kernel Image, image assembly and hardware boot unproven
   unless they are separately built, reviewed and authorized.

The source/normalization outcome is progress toward the full objective, not its
completion. Headless Mobile unlock, real stage2 root and watchdog ownership,
writable UFS/root allocation, and physical runtime still need their own work.

November 2 follow-through: both the normalized config and full Image were
separately gated and built on native Pyrocene with persistent ccache. The
Image, final link, eight driver objects/commands and legacy LZ4 round-trip were
checked without a phone action. See the [current result](../stage2-readonly-kernel.md)
for exact artifacts and remaining runtime boundaries. Stage83 remains unchanged
and awaits its existing owner reply.

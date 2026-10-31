# Paired UFS diagnostic kernels

These profiles supply the kernel half of the bounded physical-filesystem test
and fresh-kernel original restore. They are not installation kernels. Both
workers and the receiver/PID1 source have separate native qualification; neither
profile has been booted or built yet in this source slice.

The Linux input is the reviewed private commit
03fedd271ce9b27bc5ea085a10d276f5d68d03cb. Only that lock node changes; Nixpkgs
and Mobile NixOS pins remain unchanged. Existing request fragments are intact.
Both new fragments derive from the qualified crypto request with FILE_LOCKING,
dm-crypt/ext4, RNDIS and normal watchdog ownership.

| Package output | Kernel release | Selected policy |
| --- | --- | --- |
| kernel-ufs-filesystem | 7.3.0-rc7-shiba-ufs-fs1 | FILESYSTEM_TEST=y, READ_ONLY=n |
| kernel-ufs-image-restore | 7.3.0-rc7-shiba-ufs-restore1 | IMAGE_RESTORE_TEST=y, READ_ONLY=y |

Each has a corresponding -config output for native normalization. The other
write modes, legacy watchdog handoff and SG/BSG/inline-crypto paths must remain
n-or-absent. Hidden support and topology guards plus required built-ins must be
y. Generic strict request retention and existing watchdog exclusions still run;
verify-ufs-profile.py adds role/release, inactive-mode and duplicate checks.

The exact Image output adds -Werror for ufshcd, sd, scsi_ioctl, UFS handoff,
normal watchdog handoff, s3c2410_wdt, USB handoff and inherited PERIC1 clock
objects. It retains each object and saved command under audit/ so qualification
can check the actual compiler, flags, source and AArch64 object identity. These
flags and files belong to the exported production derivation, not an unrelated
test override. Config-only builds do not compile those objects.

Before realization, evaluate the exact output and inspect CC/HOSTCC plus the
actual nested ccache wrappers. Require the persistent /var/cache/ccache export,
native Pyrocene scheduling and localjobs0. Configurations must normalize before
Image builds. Verify the four old defaults keep both new write modes off, and
require Image-embedded config to match the qualified normalized config. ELF,
release, strong flock/crypto symbols and eight strict object commands complete
native compile evidence. They cannot prove boot, DMA, command retirement,
persistence or physical watchdog reset timing.

Native normalization/build and generated-image review are pending. Both packed
userspace closures, frozen images, host packet and concrete restore-only failure
route must be prepared before fresh full64 MiB write approval. Stage81 final
GrapheneOS B verification remains pending; its boot/capture actions are consumed.
Keep both jig cables attached. No backup bytes in Git/store, and no Android/OTA
between the proposed filesystem and restore phases.

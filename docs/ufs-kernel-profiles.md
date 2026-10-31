# Paired UFS diagnostic kernels

These profiles supply the kernel half of the bounded physical-filesystem test
and fresh-kernel original restore. They are not installation kernels. Both
workers and the receiver/PID1 source have separate native qualification. Both
kernel profiles now pass native compilation/link and independent artifact
assessment. Neither has been booted on the Pixel.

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

Native builds used standalone source52f487104575c719408967b5ce3050f9984b6ed0
and the reviewed Linux commit above, explicit Pyrocene SSH2222/localjobs0 and
the actual persistent ccache wrappers. All six configs normalized: both new
profiles plus the four existing defaults, which keep both new write modes off.
The new profiles differ in four semantic settings (release, READ_ONLY and the
two role selectors). Disabled symbols may be omitted or explicitly unset;
this semantic comparison is not a claim of identical raw config emission.
Each Image's actual embedded config is byte-identical to its own config-only
normalization. Both link strong flock and crypto support, and all sixteen
returned object/compiler pairs pass the eight-object audit for their profile.

Both raw Images are8335368bytes. Filesystem SHA256:
15ad6ac1cb13f431afcee8d18fda97ae45f9a38597a6f3e3dd0ecc2bc3c2dce0.
Restore SHA256:
db08e25a05da36dc541fae22209d04309af1990a218f0359d37a608c1b7ce006.
Native records and independent assessment are in
~/Sources/linux/pixel8-shiba/artifacts/ufs-kernel-profiles-20261031/.
The [compact utilities](ufs-debug-utils.md) also passed native relocation;
full packed userspace and generated-image qualification remain pending.

Both packed userspace closures, frozen images, host packet and concrete restore-only failure
route must be prepared before fresh full64 MiB write approval. Stage81 final
GrapheneOS B verification remains pending; its boot/capture actions are consumed.
Keep both jig cables attached. No backup bytes in Git/store, and no Android/OTA
between the proposed filesystem and restore phases.

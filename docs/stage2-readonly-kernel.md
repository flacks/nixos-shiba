# Read-only stage2 kernel foundation

The fixture kernels can exercise storage and SSH but omit several capabilities
needed by NixOS/systemd. `kernel-stage2-readonly-config` supplies a separate
request with the pinned systemd module's 18 required symbols built in. Native
ARM64 normalization retained all 137 explicit requests, and `olddefconfig`
made no further change. The release is `7.3.0-rc7-shiba-stage2-ro1`.

The added capabilities include cgroups, inotify, file handles, AF_ALG hash/HMAC/
SHA256, autofs, tmpfs ACL/xattrs, seccomp and its filter. ARM64 DMIID requires
DMI and EFI support. Enabling those kernel capabilities does not establish EFI
boot or the presence of firmware DMI tables on Shiba.

The existing USB/UFS/normal-watchdog and crypto/ext4 configuration is preserved.
The profile configures normal SD disks read-only and disables every write-test
exception, including raw restore. UFS BSG, block BSG and the generic SG character
interface remain disabled; block-node SG_IO retains the existing read-only
command guard. This is a foundation for an eventual RAM-backed
stage2 trial. It does not supply the writable persistent root or replace the
separate encrypted-storage qualification.

Two outputs are exposed in the native aarch64 package set:

- `kernel-stage2-readonly-config`: normalized configuration and kernel release.
- `kernel-stage2-readonly`: the full kernel and audit objects.

Both outputs have been realized natively on Pyrocene. The 129 new verifier
controls and 73 existing-role controls pass. Each realization had its own
exact-derivation CC/HOSTCC ccache gate, with persistent `/var/cache/ccache`
verified in the builder sandbox and local jobs disabled. No cache was cleared;
cache hit metrics were not measured. Config normalization took 137 seconds;
the full Image build took 576 seconds, including transfer. Each output's actual
deriver matches its gated derivation.

The actual normalized config SHA256 is
`948d0cdb510f098ede87a2c2fdf19beca5dd86c44c74c9ca38237683de477894`.
Evidence and protected copies are under
`~/Sources/linux/pixel8-shiba/artifacts/stage2-readonly-kernel-20261102/`:
source review, pinned requirement list, CC/HOSTCC/cache gate, native command and
logs, normalized config/release, and the independent native assessment.
The profile implementation was integrated as `430e7ce`.

The full build used source `706cf0236a1149a959846c11d01d2d9de282355b`
and derivation
`/nix/store/pn071kvp11rskq32r43m778mkxkzgrcl-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Its config is byte-for-byte identical to the accepted normalization. The linked
`vmlinux` and all eight exported driver audit objects are AArch64. Every actual
saved compiler command uses the selected ccache wrapper and standalone
`-Werror`; representative symbols from all eight objects appear in the final
link. These cover UFS core/handoff, SCSI disk/ioctl, watchdog core/driver,
USB handoff and the PERIC1 clock provider.

The raw Image is 8,616,448 bytes, with SHA256
`95a69176bdabab4435c2cfc65d90ffcb2bbeb3aa229c465a03165062bb30678e`.
Its ARM64 header declares 8,978,432 bytes of effective memory, 4 KiB pages,
little endian, and a valid EFI PE signature. This remains a direct ARM64 Image;
the PE metadata is not evidence of EFI boot on the phone. Legacy LZ4 produces
4,295,222 bytes, SHA256
`08ee309893b4384cc028d04fab83c10603d140f73cbccc6087d7283cc71293a7`,
and decompresses to the exact original Image. It fits the compressed-kernel
spacing of the existing Android v2 header. No Android boot image was assembled
or qualified from it.

Full-build logs, the separate native/cache preflight, protected copies of all
21 output files, header/link/compiler checks and compression evidence are under
`~/Sources/linux/pixel8-shiba/artifacts/stage2-readonly-image-20261102/`.
Independent assessment accepted this build boundary with no findings, including
the configs extracted from both Image and `vmlinux`. Its receipt SHA256 is
`bd4843f036c256deb8318f7c1c3e6037a823bf2fcf5755b863970de6058a1128`.

The shared verifier change alters the existing UFS kernel derivation identities
even though their role checks are unchanged. Existing frozen images and stage83
packet bytes are unchanged; their code still matches the maintained tools.
Stage83 remains unapproved, with its existing approval question pending.

No Mobile root has been built from this profile. Systemd, UFS/RNDIS/SSH runtime
and watchdog handoff remain unproven for it. The kernel
retains the 120-second boot-open policy; the separate diagnostic userspace still
has its 900-second feed policy. Full stage1/stage2 ownership and headless unlock
remain in the [encrypted-root reuse map](encrypted-root-reuse.md).

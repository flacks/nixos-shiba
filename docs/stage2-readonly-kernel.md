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
- `kernel-stage2-readonly`: the future full kernel and audit objects.

Only the config output has been realized. The 129 new verifier controls and
73 existing-role controls pass. Native realization used both CC and HOSTCC
through the selected ccache wrappers on Pyrocene, with persistent
`/var/cache/ccache` verified in the builder sandbox and local jobs disabled.
No cache was cleared. The job completed in 137 seconds, including dependency
transfer; its output deriver matches the exact gated derivation.

The actual normalized config SHA256 is
`948d0cdb510f098ede87a2c2fdf19beca5dd86c44c74c9ca38237683de477894`.
Evidence and protected copies are under
`~/Sources/linux/pixel8-shiba/artifacts/stage2-readonly-kernel-20261102/`:
source review, pinned requirement list, CC/HOSTCC/cache gate, native command and
logs, normalized config/release, and the independent native assessment.
The profile implementation was integrated as `430e7ce`.

The shared verifier change alters the existing UFS kernel derivation identities
even though their role checks are unchanged. Existing frozen images and stage83
packet bytes are unchanged; their code still matches the maintained tools.
Stage83 remains unapproved, with its existing approval question pending.

No kernel Image or Mobile root has been built from this profile, and systemd,
UFS/RNDIS/SSH runtime and watchdog handoff remain unproven for it. The kernel
retains the 120-second boot-open policy; the separate diagnostic userspace still
has its 900-second feed policy. Full stage1/stage2 ownership and headless unlock
remain in the [encrypted-root reuse map](encrypted-root-reuse.md).

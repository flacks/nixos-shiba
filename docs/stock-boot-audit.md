# Verify a Shiba factory image against a Linux boot candidate

Use the factory ZIP for the exact GrapheneOS build under study, together with
its detached SSH signature. The audit runs on a Linux host and writes temporary
files under `TMPDIR`. Allow 12 GiB of free scratch space.

```sh
nix run .#shiba-stock-boot-audit -- shiba-install-2026111801.zip \
  --expected-vbmeta-digest 7af2ba2e4dd8dbfda4969f0a0242f319c1f618757522b344c968076b67f1f70e \
  --candidate-dir ./linux-v4 > audit.json
```

By default the signature lives at `<factory>.sig`. Omit `--candidate-dir`
for a stock-only audit. The expected digest in the example belongs to build
`2026111801`. For an installed release, get the digest from that phone's
`ro.boot.vbmeta.digest` and compare the reported signed byte count with
`ro.boot.vbmeta.size`.

The audit pins both factory signing keys in the GrapheneOS signer list.
The list was checked against the previous Ed25519 key using the
[GrapheneOS signer update procedure](https://grapheneos.org/install/cli#obtaining-factory-images).
Keep this check separate from the factory signature when updating the list.

The audit authenticates the ZIP using a GrapheneOS factory signer and
checks the embedded AVB key against the published Pixel 8 fingerprint.
It reconstructs the factory super image, extracts its six logical images and
uses AOSP's verifier to check their hash trees and all six boot-class hashes.
The current Shiba release has a single signed `vbmeta` block. A change to the
key, algorithm, partition descriptor set or flags requires review. [GrapheneOS install guide](https://grapheneos.org/install/cli#verifying-boot) · [Android Verified Boot](https://android.googlesource.com/platform/external/avb/+/main/README.md)

The JSON reports candidate comparisons for `boot.img`, `init_boot.img` and
`vendor_boot.img`. Each uses the salt and byte range in its stock descriptor.
`incomplete` means the file ends before that range ends. The separate
`prefix_matches_stock` field compares the bytes actually present.
`differs` means the entire signed range was available and its digest differed.
A successful exit means the stock verification and requested comparisons
completed. The report also records the rollback index in the release.
Hardware rollback state and normal bootloader behavior require separate evidence.

## Prepare a matching boot image

Use the signed ZIP for the **specific slot** being checked. On the
development handset, A and B held different releases. Confirm the device
and slot, verify the partition is 64 MiB, then measure the entire partition
twice from a trusted Linux boot. For example, on the handset for slot A

```sh
set -eu
part=/dev/disk/by-partlabel/boot_a
test "$(cat "/sys/class/block/$(basename "$(readlink -f "$part")")/size")" = 131072
sha256sum "$part"
dd if="$part" bs=65536 count=1024 iflag=direct status=none | sha256sum
```

After both digests agree, supply the measured SHA-256 on the host.
Use a private output directory outside Git.

```sh
nix run .#shiba-stock-boot-audit -- "$factory" \
  --expected-boot-sha256 "$measured" \
  --export-matching-boot "$HOME/shiba-private/boot_a.img" > "$HOME/shiba-private/audit-a.json"
```

The tool verifies the signed release and all partitions, then checks the
full factory `boot.img` including trailing bytes against the supplied digest.
It publishes a read-only file without replacing an existing path. Repeat
with the other slot's measured digest, release and distinct output names.
The saved images cover only their respective boot partitions. Keep the
full factory archives for broader recovery. The audit never writes to the
phone or changes slot metadata.

## Match the device tree and build from the Mobile RAM image

On this MP1.0 Pixel running build `2026111801`, GrapheneOS B reported
`ro.boot.dtbo_idx=18`. Its live `soc_compatible` children matched only
base 3. The bootloader also logged base 3 and board ID `0x40306`, revision
`0x10000`, in the stage 123 boot that unlocked the installed root.
Use the measured indices for the handset and release under study.

```sh
nix run .#shiba-stock-boot-audit -- shiba-install-2026111801.zip \
  --expected-vbmeta-digest 7af2ba2e4dd8dbfda4969f0a0242f319c1f618757522b344c968076b67f1f70e \
  --device-tree 3 18 > stock-audit.json
nix run .#shiba-v4-platform-ramdisk -- --factory shiba-install-2026111801.zip \
  --audit stock-audit.json --mobile-boot ./boot-physical-root.img \
  --mobile-sha256 ac06c197b1080b7578f831e239514d3d7e1c49714a7c991dc17fe63a5a9be596 \
  --output-dir ./linux-v4-platform
```

The audit checks the table's board ID and revision against the overlay, applies
it to the selected base and reports the model, merged digest and reserved-memory
children. Android exposed all 48 reservation names from the November tree
and three additional names. Its shell could read the directory names but
could not read the full runtime FDT. The two signed, merged trees for
`2026100601` and `2026111801` each contained 2,307 nodes. Only the three
EEPROM nodes changed. Each gained `transaction-thread-priority = <99>`.
[Android DT table format](https://source.android.com/docs/core/architecture/dto/partitions)

The packer takes the kernel, command line and complete XZ initramfs from the
digest-pinned v2 image. It compares the v2 DTB bundle with the factory
`vendor_kernel_boot`. It places the early files and the module-directory
handoff in `init_boot`, and puts the Nix store in the original vendor platform
fragment. It takes the Android v4 headers and stock ramdisk from the supplied
factory release. A different Mobile input needs its own known digest.
The tool publishes all three verified images together in a new output directory.

For build `2026111801` the direct build reproduced every byte of the stage 131
candidate. Both `boot` and `init_boot` carry the factory's `2026-11` patch
level. Repeating the build with the signed `2026100601` factory and the same
Mobile input produced both October headers with `2026-10`. The stage 131 VM
result and serial traces apply to the November image hashes.
The Pixel bootloader's normal handoff to Linux remains a hardware check.
The historical slot A proposal predates the [current slot observations](handheld.md#slot-ownership).

## Repack an existing two-fragment rehearsal

The two-fragment rehearsal contains the stock platform ramdisk and a second
platform ramdisk called `nixos_store`. To put the store in the original
platform slot, use the audit JSON generated for those input images.

```sh
nix run .#shiba-v4-platform-ramdisk -- --factory shiba-install-2026111801.zip \
  --audit audit.json --candidate-dir ./linux-v4 --output-dir ./linux-v4-platform
nix run .#shiba-stock-boot-audit -- shiba-install-2026111801.zip \
  --candidate-dir ./linux-v4-platform > platform-audit.json
```

The packer combines the complete stock and Mobile store CPIO archives in one
legacy LZ4 stream. It checks both archives after unpacking the output and
compares the bootconfig and the raw v4 header and table entry. Only the two
payload length fields differ. The original slot name, type and board IDs
are preserved. `boot.img` and
`init_boot.img` are copied from the audited rehearsal. The packer emits three
unsigned host images and prints their SHA-256 digests. [Android vendor boot format](https://source.android.com/docs/core/architecture/partitions/vendor-boot-partitions) · [Linux initramfs buffer format](https://docs.kernel.org/driver-api/early-userspace/buffer-format.html)

The VM test takes an existing arm64 Linux `Image` with PL011 console and LZ4
initramfs support. Its host dependencies are Python 3, `unpack_bootimg` and
`qemu-system-aarch64`. It boots the extracted fragments in both vendor-image
orders and checks for the original Mobile NixOS stage 1 banner. A third run
uses the stock platform without the Nix store and expects the kernel to
report that it could not execute `/init`. All three guests have RAM and a
serial console. The handset bootloader and UFS are outside this test.

```sh
python3 -I -B tests/v4-initramfs-vm.py --factory shiba-install-2026111801.zip \
  --audit platform-audit.json --candidate-dir ./linux-v4-platform \
  --vm-kernel "$ARM64_IMAGE" --output-dir ./platform-serial
```

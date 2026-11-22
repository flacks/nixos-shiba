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

The audit authenticates the ZIP using the GrapheneOS factory signer and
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

## Rehearse the stock platform fragment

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

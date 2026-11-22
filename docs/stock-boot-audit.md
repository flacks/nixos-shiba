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

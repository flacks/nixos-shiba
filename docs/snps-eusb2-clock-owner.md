# SNPS eUSB2 reference-clock error ownership

The reusable SNPS eUSB2 driver reports unsupported reference rates through
`phy->phy->dev`, but probe never assigned `phy->phy`. Both the Exynos and
Qualcomm helpers could dereference NULL instead of returning `-EINVAL`.
Kernel source `7da29857c619a0b674d2b4f6682bf6a647bbf0c5` saves the generic
PHY after successful creation and before publishing driver data. Supported
rate tables, register operations and hardware policy are unchanged.

The test executes the actual probe and both reference-clock helpers under
UBSan with modeled kernel boundaries. Before the fix, 11 of 19 cases fail:
the missing owner and ten NULL accesses. Afterward all 19 pass. Unsupported
rates log through the created PHY without helper register writes; all seven
supported rates and failed creation are covered. Independent review adds
provider/publication checks, rejects four ownership mutations and confirms
all supported register/mask/value traces match the parent.

```sh
python3 tests/snps-eusb2-clock-owner.py /path/to/linux
```

Native pyrocene compilation passes with `KCFLAGS=-Werror`, persistent
`/var/cache/ccache`, an explicit ARM builder and local jobs disabled. All 89
compile-only requested settings survive Kconfig normalization. The returned
object is a 12,224-byte AArch64 ELF, SHA256
`17d819aab1272654befee450b1d69d00d8e243e096d0621763576bca2b3c9c4a`.
Its exact stored source matches the reviewed commit. The focused derivation is
`/nix/store/63gyann7vkpxd7ii8izx34gnfl005mgn-shiba-snps-clock-owner-compile-review-7.3-rc7.drv`.

This is a source-only fix ahead of the TUSB2E11 provider and Zuma variant.
The production kernel pin and its
qualified boot configuration remain at stage22; SNPS does not bind on Shiba.
No new boot image, hardware trial or USB-function qualification is implied.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-snps-clock-owner-23/`.
The following provider design is grounded in stage22's
`usb2-next-implementation-audit.md`, including exact Android16 source,
readiness timing, deferred port disable, software-reset bit handling and
truthful failed-cleanup ownership.

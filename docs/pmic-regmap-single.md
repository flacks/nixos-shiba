# ACPM single-byte regmap dispatch

Stage60 routes one-byte sec-acpm raw reads/writes through the existing ACPM
read_reg/write_reg callbacks. Previously even count-one accesses selected
BULK_READ/BULK_WRITE, which the Shiba single-register hardware trials did not
qualify. Two-to-eight-byte transfers retain BULK; update_bits still uses the
firmware UPDATE operation. Existing argument validation, bank/register/Speedy/
IPC-channel routing and errno propagation remain. No error fallback or retry.

The actual provider populates both scalar callbacks before publishing its
handle. Existing read_reg can change the output before returning a firmware
error; callers must honor errno. This shared change also affects existing
sec-acpm platforms; the host checks do not establish their hardware behavior.

Kernel commit: `89227803f245a8464f921b813e3a6749fdc61926`.
Host verification compiles the actual bus functions and protocol interface with
UBSan: 8,321 maintained cases plus 132 independent controls; baseline and three
compiled dispatch/value/channel mutations reject. Independent source findings
are empty. Native complete-object qualification is recorded with stage61.

This changes a reusable frontend, but does not add S2MPG14 descriptors, MFD/
regulator children, IRQ or sustained power ownership. The frontend stays
unbound in the RAM candidate. Larger BULK operations remain unqualified on
Shiba. Regulator control registers are volatile in the existing S2MPG10 map;
regmap_update_bits therefore calls the existing firmware UPDATE callback.
Stage61 prepares its separate fixed wire canary; no host RMW substitution.

```sh
python3 tests/pmic-regmap.py /path/to/linux
```

Private raw evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-regmap-single-60/`.
Previous: [hardware WRITE ACK/readback](pmic-write-ack.md).
Next: [masked selector UPDATE result](pmic-update.md).


Native qualification: explicit Pyrocene AArch64 build, local jobs disabled,
persistent `/var/cache/ccache`, actual ccache compiler commands and target
`-Werror` for the probe and isolated sec-acpm object. All 100 requested settings
survived Kconfig; full Image/vmlinux linked. Cache hit counts were not measured.
The sec-acpm object is compiled separately and is absent from the trial link.
No hardware execution is established by these checks.

Candidate `7.3.0-rc7-shiba-pmicupdate1`: 5734400 bytes,
SHA256 `91521f32b2d136e3f1a5d27bada58224e20a7b2286ad62a70c5cd737f89f39c8`.
Raw header/extents, legacy LZ4 round trip, gzip/static AArch64 BusyBox initramfs,
and the complete unchanged four-DTB stock bundle pass independent validation.
Production kernel pin/config/lock/derivation remain unchanged. Stage61 now
qualifies the fixed firmware UPDATE ACK/readback and verifies GrapheneOS B
return; see [the result](pmic-update.md). Its one-RAM/UPDATE approval is consumed.
The generic sec-acpm frontend remains unbound and absent from that trial link.

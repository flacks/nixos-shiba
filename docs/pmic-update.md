# Fixed LDO19 masked UPDATE candidate

Stage61 prepares the operation used by regulator masked changes: one fixed
IPC2/Speedy0/bank1 register0x3d READ, one FUNC_UPDATE(value0x3c, mask0x3f), then
an independent READ. Both reads must equal0xfc. The selector mask excludes the
mode bits7:6. This is a default-off nested SHIBA_PMIC_LDO19_UPDATE option under
the existing fixed batch, with distinct sequence53/54/55 and log prefix.

The three requests share the existing immutable250ms/cutoff-minus5s budget,
original route/mask, layout, per-MMIO IRQ/deadline checks, response validation
and owned response consume/ACK. At most24 IPC stores and one actual masked PMIC
UPDATE request. Any error is terminal: no retry, repair, rollback or provider.
The original fixed WRITE, rail and CHIPID modes retain their behavior.

The vendor protocol defines FUNC_UPDATE2, value atbits15:8 and mask atbits23:16:
request word1=0x003f3c02. Status-only ACK with low24zero is a conservative
expected shape; UPDATE firmware behavior has not been observed. This test does
not prove firmware atomicity, hardware compare-and-swap, voltage or transients.
An intervening change to selected bits may be overwritten; outside-mask mode
changes are preserved by the host firmware model, then mismatched readback
stops without repair. A published UPDATE may apply even after a later error.

Host verification: 2,516 actual-C UBSan cases, including prior-read mismatch,
all low24 ACK bits, readback mismatch, shared deadline, ownership/context and
no-retry behavior. Existing WRITE2,515/rails2,623/CHIPID737 cases also pass.
The strict parser passes1,920 transcript controls and all3,440 incomplete
prefixes. Actual synthetic UART watcher/freezer/error/recovery tests retain
35s mainline freeze and attached read-only recovery until verification/240s.
Independent review found no blockers: 536 additional modeled cases, three
compiled mutation rejections, and an actual-C diagnostic-to-parser control.
Kernel commit: `fd3e0f87b198327686729155ce98f5f038509d65`.
No stage61 device action has occurred; fresh exact-image approval is required.

```sh
python3 tests/pmic-update.py /path/to/linux
python3 tests/pmic-update-observe.py
```

Private artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-update-61/`.
Previous: [single-byte regmap dispatch](pmic-regmap-single.md).
Next after wire qualification: real S2MPG14 descriptor/regulator integration
and explicit power/IRQ lifetime, then USB supply/reset ownership. Repeater3.3V
is LDO19; repeater1.8V and software RESETB remain unproven. RNDIS is pending.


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
Production kernel pin/config/lock/derivation remain unchanged. One temporary
RAM boot, one masked UPDATE and physical recovery require fresh owner approval;
no stage61 device action has occurred. Keep both jig sockets attached.

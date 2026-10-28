# Fixed LDO19 same-value write — 2026-10-27

Stage58 prepares the missing PMIC write primitive for USB supply handling.
Stage57 actually read LDO19 control3d=fc: selector60/3.3V, requested normal mode.
The new default-off SHIBA_PMIC_LDO19_REWRITE performs only this fixed batch:

| Operation | IPC command | Request word1 | Required result |
|---|---|---|---|
| Read bank1 LDO19 3d | 0038013d | 00000000 | bytefc |
| Write bank1 LDO19 3d | 0039013d | 0000fc01 | status00 plus strict payload echo |
| Independent readback | 003a013d | 00000000 | bytefc |

Pinned Google soc/gs057ab18 ACPM encodes FUNC_WRITE=1 in word1 bits7:0 and
WRITE_VAL in bits15:8. The source caller checks RETURN bits31:24; it does not
establish write-payload echo. This canary additionally requires low24bitsfc01,
command/reserved/timestamp echoes. A firmware response without that extra echo
will stop the batch rather than being treated as a proven failed PMIC write.
[Vendor write implementation](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/soc/google/acpm/acpm_mfd.c).

An initial byte other thanfc prevents the write. Readback mismatch or any
transport/context/status/time error is terminal: no retry, rollback, repair or
reopening. All three requests retain the original mask/seven CMU words and one
immutable250ms/cutoff-minus5s deadline. The next operation follows only a matched
response, owned bit2 ACK/flush and ring/context/layout/status/time rescan. The
existing CHIPID and four-read modes are unchanged and mutually excluded.

At most3requests,24 IPC stores and **one real PMIC-register write** of fixedfc.
There is no mailbox-mask/CMU/PMU/persistent write, IRQ or reusable regulator/ACPM
provider. Publication flags describe issued stores, not proof of a physical
operation. Firmware may act after a published request fails host validation.

The preceding read is not a hardware compare-and-swap or firmware fence. A
concurrent firmware control change can be overwritten; the host model explicitly
demonstrates that limitation. Readbackfc does not measure voltage, prove no
transient or establish sustained ownership. The shared software window cannot
abort hung MMIO/NMI. This is the bounded protocol step before a real regulator
backend, not a complete USB supply/reset driver.

2489 actual-C UBSan cases cover the three-operation path, all255 unexpected
initial/readback bytes, write-response echo faults and inherited access/ring/
context/deadline/error boundaries. The2623 rail-read and737 CHIPID cases pass.
Three behavioral RED/GREEN cycles establish fixed write encoding, precondition
and independent readback; strict checkpatch is0/0/0.
Kernel source: `347c0e6d055aea40929348359a789d1cb3ce5c20`. Independent review adds296 controls and
rejects four compiled mutants (first-value, readback, write-echo and terminal-error
guards); findings[]. The strict UART observer passes1665 cases/all3444 truncated
prefixes, including every packet bit, fixed write opcode/value and LF/CRLF framing.
Actual watcher/freezer/recovery/error controls pass against synthetic UART.
Native aarch64 Pyrocene build passed with persistent ccache, target object-Werror
and full Image/vmlinux link. All99 requested settings survived Kconfig; the
production derivation is unchanged. Release`7.3.0-rc7-shiba-pmicrewrite1`.
RAM candidate5734400 bytes,
SHA256`5f4e04be62278136edba2f9ce9c0fe3214996091d7744bc43aae06a9eaf5e449`. Independent raw boot-header/extents,
LZ4 round-trip, CPIO/devices and unchanged four-DTB bundle checks pass.
Hardware execution remains unproven.

No stage58 hardware action or approval exists. Stage57's one-RAM approval is
consumed. A later trial needs fresh exact-image approval explicitly including
this one PMIC-register write. Keep the jig attached through recovery; retain the
35s mainline window/240s recovery capture and physical Fastboot/Start route.
Production pin/config/lock remain unchanged.

Repeater3.3V maps to LDO19, but stock DT/source does not name its1.8V supply or
software RESETB. TI requires both supplies and allows an externally pulled-up
RESETB; gpp21-3 is configured as input, not a reset output contract. Do not invent
that wiring or bind the generic repeater with dummy supplies. Next use the
qualified PMIC read/write path for real supply handling and then combine HSI0,
repeater, PHY/glue/DWC3 and DMA/IOMMU toward USB2/RNDIS. Stage39 ALV/genpd remains
specific to its prototype, not a universal early-boot gate.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-rewrite-58/.

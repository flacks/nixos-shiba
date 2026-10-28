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
Hardware result follows below.

Stage58's approved one-RAM trial and fixed PMIC write have now been attempted;
that approval is consumed. Any further trial needs fresh exact-image approval
explicitly including the PMIC-register write. Keep the jig attached through recovery; retain the
35s mainline window/240s recovery capture and physical Fastboot/Start route.
Production pin/config/lock remain unchanged.

## Stage58 RAM result: status-only WRITE reply

The first read returnedfc at705ms, with phase9, eight IPC stores and owned RX
consume/ACK. The WRITE request at708ms was published and its doorbell issued:

| Packet | word0 | word1 | word2 | word3 |
|---|---|---|---|---|
| WRITE request | 0039013d | 0000fc01 | 00000000 | 000002c4 |
| WRITE response | 0039013d | 00000000 | 00000000 | 000002c4 |

Command, reserved word and timestamp matched; RETURN was zero. Firmware cleared
word1 rather than echoing the requested function/value. The extra payload-echo
guard rejected this at phase6 with EPROTO(-71), before consuming RX, ACK or
independent readback. The write **may have applied**. There was no retry,
rollback or readback, so its physical effect is unverified. The complete footer
records attempted2/completed1,14 IPC stores and write_published1. No reusable
PMIC provider or USB supply ownership was qualified.

The frozen failure window is27298B, SHA256
`b2d1f836e50fded651206638e55e78c0f63330719a7dc00880a52ae4440ceb0e`,
stopped at12.895 host seconds, mid-route diagnostic line. It is rejected, not a
successful qualification. A later selected28214B diagnostic prefix, SHA256
`71633974a4add3536aae633523a6ed27668692ce0c20ddae40470e2a4218ff09`,
contains the complete failure footer, mainline init and heartbeat0.91s. It does
not replace the frozen window or turn the batch into a pass.

The sole read-only UART collector stayed attached through recovery and closed
at240.304 host seconds after submission:849985B, no collector errors and zero
serial writes. Selected byte order shows handoff expiry, last mainline heartbeat
136.02s, two LK welcomes, stock6.1.177, a GPU firmware-load fatal panic and
the third LK welcome. Frames include kbase_csf_firmware_load_init,
kbase_device_firmware_init_once and kbase_open. This is not a complete reset
count, timing, cause or jig-causality proof. Android return is tracked separately.

Owner reported GrapheneOS unlocked. Final ADB at2026-10-28T00:59:10.573302Z
verified GrapheneOS2026102101 on B, boot_completed1, unchanged bootloader
ripcurrent-17.0-15681527 and radiog5300i-260604-260807-B-16036236. Reset reasons
were kernel_panic / kernel_panic,bug. One ADB bootloader-entry command timed out,
then the expected endpoint appeared; no entry retry. One RAM boot exited0.
No agent return reboot or host ADB reset after the candidate. Owner physical
reset action was not reported. No persistent/slot/firmware/modem write.

The next source correction should accept the observed status-only zero word1
for WRITE while retaining exact command/reserved/timestamp matching, RETURN
checks, terminal errors, the original route/mask and shared deadline. First
reproduce this actual reply against the current C guard. Keep readback mandatory:
a zero WRITE status is an acknowledgement, not a returned voltage/control byte
or proof of sustained regulator ownership.

Repeater3.3V maps to LDO19, but stock DT/source does not name its1.8V supply or
software RESETB. TI requires both supplies and allows an externally pulled-up
RESETB; gpp21-3 is configured as input, not a reset output contract. Do not invent
that wiring or bind the generic repeater with dummy supplies. Next use the
qualified PMIC read/write path for real supply handling and then combine HSI0,
repeater, PHY/glue/DWC3 and DMA/IOMMU toward USB2/RNDIS. Stage39 ALV/genpd remains
specific to its prototype, not a universal early-boot gate.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-rewrite-58/.

Next: [status-only WRITE ACK correction](pmic-write-ack.md).

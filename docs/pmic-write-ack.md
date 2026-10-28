# Status-only PMIC WRITE acknowledgement — 2026-10-27

Stage58 read LDO19=fc, published one same-value WRITE and received a matched
command/reserved/timestamp response with RETURN0 and zero payload. Its extra
fc01 payload-echo guard rejected that response before RX consume/ACK/readback.
The write may have applied; no retry or rollback was attempted. The negative
trace and verified GrapheneOS B return remain in [pmic-rewrite.md](pmic-rewrite.md).

Stage59 changes only the WRITE response contract and its reporting. A WRITE
response must have zero low24bits; RETURN remains independently checked. Read
responses still carry a valid byte in bits15:8. Commands remain0038013d,
0039013d,003a013d and request word1 remains0/fc01/0. Command, reserved word and
timestamp matches, ring rescan/owned bit2 ACK/flush, original mask/seven route
words and the one immutable250ms/cutoff-minus5s budget are retained. Any error
is terminal, including status error or final readback mismatch. No retry,
rollback, ring repair, reopen, provider or new MMIO write target.

The WRITE footer reports ack_valid and requested_value=fc. It never presents
zero response payload as a valid read byte. The UART observer separately
requires the first readfc, status-only WRITE ACK and independent readbackfc,
then mainline init and a later heartbeat under the watchdog. Its values list
has None for WRITE; only the two reads enter the selector decode.

The actual-C RED test reproduced the precise stage58 failure: EPROTO(-71),
2requests/14IPCstores/one modeled PMIC write. After the correction,2515 actual-C
UBSan cases pass, including every nonzero low24 payload bit and the oldfc01
reply, unexpected initial/readback bytes and inherited terminal/context/time
boundaries. The2623 rail-read and737 CHIPID regressions pass. The new observer
has its own behavioral RED/GREEN,1665 cases and all3460 truncated prefixes.
Actual inherited watcher/freezer/recovery/error controls pass with synthetic
UART. Strict checkpatch reports0errors/0warnings/0checks.

Kernel source: `df8a38e70c78d7855b2a5b22692ebb1e22796e97`. Independent review findings[];
287 additional actual-C cases,14 observer controls and three guard/status/log
mutants rejected. Zero low24 is a narrow guard for the observed reply, not a
universal firmware payload ABI.
Native Pyrocene aarch64 build passed with persistent ccache, local jobs0,
target-object Werror and full Image/vmlinux link. All99 requested settings survived
Kconfig. Release`7.3.0-rc7-shiba-pmicwriteack1`. RAM candidate
5734400B, SHA256`5b8d771d14b82b01554517f69059cc1c8b61ce0a48a3d7150c6eb1089ee8949d`.
Raw header/extents, legacy LZ4 round-trip, gzip CPIO/static Busybox/devices and
the unchanged four-DTB bundle validate. Hardware results follow below.

Stage59's approved one-RAM trial and fixed PMIC write have been executed. That
approval is consumed; any further trial requires fresh exact-image approval
including its PMIC-register writes. Keep the jig attached through recovery;
sole read-only UART,35s mainline freeze and up to240s recovery capture, no agent
return reboot.

The initial read is not a hardware compare-and-swap or firmware ownership fence:
a concurrent control change can be overwritten. Status0 and readbackfc do not
measure voltage, exclude transients or prove sustained regulator ownership.
No crossboot stale-firmware/ABA/coherence/lifetime fence or hung-MMIO/NMI abort.
The production kernel pin/config/lock/derivation remain unchanged.

## Stage59 RAM result: matched ACK and independent readback

The fixed batch passed on the Pixel, with one published WRITE request:

| Operation | Uptime ms | Request word1 | Response word1 | Completion |
|---|---|---|---|---|
| Read LDO19 bank1/reg3d | 705 | 00000000 | 0000fc00 | bytefc |
| Fixed same-value WRITE | 705 | 0000fc01 | 00000000 | RETURN0, ACK valid |
| Independent readback | 708 | 00000000 | 0000fc00 | bytefc |

All three command/reserved/timestamp matches passed, followed by phase9,
eight IPC stores, owned RX consume/ACK and post-ACK checks each. The original
mask and seven sequential route words stayed unchanged. The footer records
requested3/attempted3/completed3,24 IPC stores and write_published1. Mainline
reached init and heartbeat0.99s. This validates the narrow observed status-only
WRITE contract and fixed read/write/readback path in this boot handoff.

The accepted window is29123B, SHA256
`eb607f90aba42924c0aae0491bae8835e58921f0688c1921f0d1e906f66e922d`,
frozen at13.120 host seconds. The observer reports values[252,None,252]: the
WRITE reply is an acknowledgement, not a returned control byte. LDO19's
programmed selector remains60/3.3V with normal mode requested; physical voltage,
absence of transients, firmware exclusion and sustained ownership are unproven.

Recovery stayed on the attached jig. The collector closed at240.179 host seconds
after submission:839572B, SHA256
`09d40d1d9a877c34fa47a43693ff4a5ff6b85406a4c7c69b55066e1c21e259cd`,
with no collector errors and zero serial writes. Selected byte order shows
handoff expiry, last mainline heartbeat136.10s, two LK welcomes and stock6.1.177.
Near the capture end, stock uptime39.718s reports a Mali warning at
kbase_hwcnt_backend_csf_on_before_mcu_cold_boot+0x2fc/0x350. The bounded capture
ends after module-list output; it contains no full stack or Kernel panic marker.
Do not label this stage's observed suffix a completed panic, or infer a full
reset count, timing, cause or jig dependency.

Owner reported GrapheneOS unlocked. Final ADB at2026-10-28T12:25:41.531704Z
verified GrapheneOS2026102101 on B with boot_completed1, unchanged bootloader
ripcurrent-17.0-15681527 and radiog5300i-260604-260807-B-16036236. Reset reasons
were kernel_panic / kernel_panic,bug; this later report does not add a complete
panic record to the bounded UART capture. One ADB bootloader-entry command
timed out, then the expected endpoint appeared; no entry retry. One RAM boot
exited0. No agent return reboot or host ADB reset after the candidate. Owner
physical reset/cable actions were not reported. No persistent/slot/firmware/
modem write. The earlier pending-recovery snapshot is superseded by this
verified stage59 return.

Next use the qualified command/status/readback contract in real PMIC/regulator
support and resolve the repeater supply/reset contract before USB2 activation.
This fixed late-init canary remains separate from a reusable ACPM provider. The
current sec-acpm regmap forwards even single-byte access through bulk_read/
bulk_write, and reg_update_bits uses UPDATE; those paths are not qualified by
this single READ/WRITE batch. Use the qualified primitives explicitly or test
the actual commands required by the S2MPG14 backend.

For USB2/RNDIS, repeater3.3V maps to LDO19; its1.8V
supply and software RESETB remain unproven. Do not invent rails or dummy
supplies. Stage39 ALV/genpd is specific to that prototype.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-write-ack-59/.

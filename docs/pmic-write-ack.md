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
the unchanged four-DTB bundle validate. Hardware execution remains unproven.

No stage59 hardware execution or approval exists. A future trial needs fresh
exact-image approval explicitly including at most one real fixedfc PMIC-register
write. Keep the jig attached through recovery; sole read-only UART,35s mainline
freeze and up to240s recovery capture, no agent return reboot.

The initial read is not a hardware compare-and-swap or firmware ownership fence:
a concurrent control change can be overwritten. Status0 and readbackfc do not
measure voltage, exclude transients or prove sustained regulator ownership.
No crossboot stale-firmware/ABA/coherence/lifetime fence or hung-MMIO/NMI abort.
The production kernel pin/config/lock/derivation remain unchanged.

Next qualify this fixed write/readback path, then implement real regulator and
USB supply/reset handling toward USB2/RNDIS. Repeater3.3V maps to LDO19; its1.8V
supply and software RESETB remain unproven. Do not invent rails or dummy
supplies. Stage39 ALV/genpd is specific to that prototype.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-write-ack-59/.

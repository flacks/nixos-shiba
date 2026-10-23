# HSI2C11 one-shot product-ID experiment

Continue the qualified USI11 adapter toward real transactions. Existing pinned
MAX77759 driver explicitly reads TCPC_PRODUCT_ID (0x02) as one byte and knows
PID0x59 (MAX77759) /0x79 (MAX77779). Source pin: soc/gs
057ab18a9cc0e318538b419eafc565a7fbe1d320, tcpci_max77759.c:3592.

Use a separate DEBUG_KERNEL option and dedicated internal IRQ transfer path.
The exported normal/atomic I2C callbacks stay rejected, class0/no clients and
no i2c-dev. Exactly one combined transaction per boot: address0x25, TX pointer
0x02 length1 without STOP, then RX length1 with STOP. No retry, scan, manual
recovery clocks or peripheral data/policy writes. A boot-wide atomic gate must
survive a failed platform probe and prevent repeated pointer writes.

Initialize an online CPU mask, exclude CPU8, reject empty/set-affinity errors,
and use irq_set_affinity without retaining a stack hint. Preserve vendor FS
address master-ID7 and unrelated bits. Require seven-bit mode and the qualified
idle controller/FIFO/timing state before any transfer.

Preload the single TX byte; request DONE/error IRQs. RX requires one byte plus
DONE in either order. FIFO/transfer errors win over simultaneous DONE/data;
never consume more than the one expected byte. Preserve repeated START between
phases. Each phase has one100ms deadline; final MASTER_BUSY-clear must use the
remaining RX deadline, with no fresh timeout. Zuma's low state1 is not generic
Exynos7 idle0. Mask/readback under the IRQ lock, unlock, synchronize, then retire
state; an expired phase must never admit more data access.

Reset and verify the controller after the attempt. Reset/readback failure
prevents adapter registration. Reset does not prove that an interrupted TCPC
transaction released the physical wires; report that failure boundary honestly.
Persistent device-managed context outlives IRQ synchronization/freeing.

Implement actual-C fault/ordering tests first; retain all adapter-off checks.
Compile changed objects with -Werror and build natively on pyrocene with verified
persistent ccache/local jobs0. Integrate source and declarative pins before a
coordinated RAM boot. Capture phase outcomes, delivered IRQ counts, PID, reset
readbacks and unchanged topology/clock/pinctrl boundaries. Expected successful
identity is0x59 or0x79; the observed silicon, not its DT node name, guides the
subsequent TCPC driver. No Mobile NixOS/USB support claim from this experiment.

Source candidate11192efbb196d375c91086f9ceb17511316f7fbd, tree
ec314bcf938792ba6c9c109404042af782f202db passed independent review. The
actual-header harness passes50 cases; the baseline adapter passes31, and the
ID-enabled probe/cleanup harness passes33 with the diagnostic boundary mocked.
Review reproduced expired-IRQ RX access and a two-read jiffies underflow; both
have RED/GREEN regressions. Deadline arithmetic uses one clock snapshot and
expired phases stop before MASTER_RUN or FIFO access. Masked raw TX-empty may
accompany a real event, but cannot complete a phase alone. USI16 and topology
41+29 construction-fault cases remain green. Host tests do not prove wire recovery or IRQ routing.

Pre-boot build/image record — hardware result follows below

All 83 requested settings survive normalization. Four objects compile with
-Werror on pyrocene; full Image build passes in623.1s, with persistent
/var/cache/ccache and local jobs0. Strict/full normalized configs match.
Fleet and standalone reproduce `/nix/store/y21qr56lcp8alsgd7gxrbr03frjchn72-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Output: `/nix/store/axmif3p4qcc4id8yjbvkaw28j4080vma-pixel8-kernel-bootstrap-7.3-rc7`.
RAM-only image5730304bytes, SHA256
`2151651f8da3b1a22fb0077150bb967829e271b07b53fd3513342697e0bd683d` passes AOSP unpack and independent raw-header,
extent/address, LZ4, CPIO/ELF/config checks. Unchanged stock SoC DT bundle.
Observer86 negative cases/21 actual CLI cases and315 additional independent
checks pass; required incomplete ID records cannot accept. Source, package and
helper reviews passed. Final image/session review is separate.

No probe12 boot issued. Exact GrapheneOS2026102101/B was verified over ADB.
Owner screen owns ttyUSB0; coordinate its closure and fresh physical readiness
before starting the private sole-reader capture.35s host stop/45s owner fallback;
no agent return reboot. All result artifacts live under
`~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi2c11-id-read-12/`.

Hardware result — 2026-10-23 21:11:13 UTC

The one fixed combined transaction succeeds on Shiba: address0x25/reg0x02
returns PID0x59, consistent with downstream MAX77759. TX completes with one IRQ
(status00000080, DONE1/data0); RX with one IRQ(status00000082, DONE1/data1).
Final result0/reset0/idleIRQ0, byte valid. Stable LinuxIRQ87/GICv3hwirq691
(SPI659) vectors[2,0,0,0,0,0,0,0,0] match phase counts and exclude CPU8.
All 11 post-reset readbacks, USI CON0/OPTION1, six disabled clients, seven blocked
controllers, both inherited clocks, 13 pinctrl/56 banks/ranges, watchdog feed,
RAM init and heartbeat remain accepted. Host capture 15.923s / init uptime 3.47s;
no panic, WARNING/BUG splat or subsequent reset in the captured mainline window. This short capture
did not observe watchdog expiry or the subsequent Android recovery.
The initial-console warning is present in both probe11 and probe12.
The kernel reports unable to open an initial console; RAM init and /dev/kmsg
output succeed. Ordinary tty-console operation remains unqualified.

One ADB entry timed out after its sole submission; exact fastboot gates passed
and the one fastboot RAM-boot submission returned exit0. Collector closed before disconnect cue;
no remaining UART FD, no serial bytes written. Raw window 45027B, SHA256
`f8d6dd33ba45efab6288b37ae7d78b5b94d72f4cb9d9c6afa7044e4656d84d3f`, mode0600.
Owner reports jig detached and awaiting GrapheneOS. Final Android return is
pending ADB verification; physical detach timing was not observed. No agent
return reboot, flash, slot or firmware/calibration/eUICC writes. Independent
runtime review reproduced acceptance without claim blockers at this scope.

This qualifies one addressed one-byte transaction and IRQ delivery, not generic
I2C callbacks, multi-byte/block messages, TCPC interrupt routing/policy, USB,
charging or PM. Exported callbacks still reject. Next: bounded multi-byte
identity/revision reads and a reusable error-propagating transfer path, then
TCPC/repeater/PHY/DWC3 toward RNDIS.

Recovery follow-up

Owner confirms repeated visible restarts with the jig detached; a Power-only
restart did not restore GrapheneOS. The booted kernel during those off-UART
restarts is unknown. Do not identify them as Android panics or RAM re-entry
without a fresh trace. The one-shot transaction latch is per kernel boot; it
does not constrain firmware starting that kernel again after a reset.

At21:21:19 UTC, owner-entered Fastboot reports B selected, bootable and marked
successful; A unbootable, snapshots none, bootloader/radio unchanged. Only
bounded read-only variables were queried; no host return reboot or slot write.
Owner was asked to detach the Pixel-facing jig and select Start physically.
That return is still awaiting confirmation/ADB; further kernel tests stopped.
Recovery artifacts: sibling mainline-hsi2c11-id-read-12-recovery/.

Final return — 2026-10-23

Final ADB at 21:25:50 UTC verifies GrapheneOS 2026102101/B, boot-complete
and unlocked, unchanged bootloader/radio. Owner observed repeated off-jig
restarts; a Power-only restart did not resolve them. Owner entered Fastboot;
bounded read-only queries confirmed B bootable/successful, snapshots none and
unchanged firmware. Detaching the jig and physically selecting Start returned
GrapheneOS. Latest Android reset reason is kernel_panic; origin unqualified.
The off-UART restart sequence and kernel identities were not observed.
Automatic return is not qualified; owner-assisted bootloader Start recovery
is verified. No agent return reboot or additional candidate boot was issued.

Next tests should explicitly plan owner-assisted Fastboot Start recovery until
automatic return is explained. No additional kernel boot is queued.

Retained crash evidence: the newest SYSTEM_LAST_KMSG entry (17:25:40 EDT)
identifies stock 6.1.177-android14-11-gce3dfc2513b1, isPrevious=true and
TRUNCATED. Independent review finds stock-associated panic metadata with PC/LR
__list_add_valid, but no useful caller. Repeated PANIC metadata is not a crash
count; do_idle is a different CPU's trace, and Mali text is not causal proof.
This does not identify every off-UART restart or link the fault to the PID
probe. Private retained logs and retained-crash-review.json are in the sibling
mainline-hsi2c11-id-read-12-recovery directory. No further device actions.

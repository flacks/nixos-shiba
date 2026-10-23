# HSI2C11: adapter ownership

Probe12 now qualifies one combined address0x25/reg0x02 read returning PID0x59,
with one TX/one RX IRQ and successful reset. [Detailed result](hsi2c11-id-read.md).
This supersedes older transfer/IRQ-unqualified status below for that exact
transaction; exported callbacks, other message shapes and peripherals remain
unqualified. Final ADB verifies GrapheneOS 2026102101/B after owner-assisted
bootloader Start off-jig; automatic return and latest kernel_panic origin
remain unqualified.

Probe13 qualifies one two-byte BCD_DEV read instead of PID, returning0x0002.
ADB verifies owner-assisted GrapheneOS B return, unchanged firmware and latest
watchdog reset. [Revision result](hsi2c11-revision-read.md).


The stock consumer stays disabled. Probe11 qualified its replacement with an
empty Zuma adapter; probe12 extends that result for the one transaction above. A clock-name alias
would select the old Exynos5 hardware model, not Zuma's modern interrupt and
bitmap-timing layout. Start from the mainline AutoV9 variant and explicitly
qualify the differences against pinned downstream soc/gs
`057ab18a9cc0e318538b419eafc565a7fbe1d320`.

The probe10 provider required the flat stock consumer, 0x1000 resource and
stock clock names. Probe11 updates its gate with the USI/I2C topology and
requires a successful early adaptation before exposing clocks.

USI-v2 ownership:

- SYSREG `0x10c21000 + 0x0c`: mask `0x7`, I2C mode `BIT(2)`.
- USI reset: active-high bit0 at `0x10cb00c4`.
- A mainline `exynos-usi` parent needs `0x10cb00c0/0x20`; shrink the I2C child
  to `0x10cb0000/0xc0`. The stock `0x1000` resource otherwise overlaps USI.
- Supply `samsung,sysreg`, `samsung,mode`, and `pclk`/`ipclk` intentionally.
  `samsung,clkreq-on` also changes OPTION, and USI cleanup asserts reset;
  neither behavior should be copied without an ownership decision.

Before requesting IRQ SPI659 (level high), initialize variant/software state,
mask controller interrupts, reset and clear pending state with clocks present.
Mainline currently requests IRQ before setting variant/reset; its handler also
assumes a non-NULL message. Downstream resets first and guards idle interrupts.
Inherited interrupts must not enter a NULL variant/message path.

For adapter-only qualification, disable every DT child: TCPC25, chargers57/69,
fuel-gauge36, PMIC66, repeater3e. Registration immediately creates children;
`maxim,max77759` on the stock fuel gauge also matches a mainline PMIC driver.
Do not rely on today's config exclusions. Leave overlapping SPI/UART disabled,
no userspace I2C interface, no transfers or scans. Pins are gpp21-0/1 function2.

Timing is unresolved: downstream requests 200MHz input and 400kHz bus, writes
FS1/FS2 bitmap fields, and uses floor(ipclk/(16*rate)). Mainline AutoV9 writes
FS3 and subtracts one. At source-calculated399.36MHz these imply ~396.19 kHz
versus ~402.58kHz. Neither is a measured bus rate. Mainline transfer startup
can issue recovery clocks, so even a later register read is a bus-traffic test.

Initial acceptance: one adapter, initialization readbacks, no unsolicited IRQs
or transactions. Transfer completion, IRQ delivery and peripheral support are
later gates. Source review evidence is in probe09/source-audit.md.

## Probe10: inherited-state preflight

Before enabling the adapter, `SHIBA_HSI2C11_SNAPSHOT` records two samples of
14 explicitly allowed HSI2C11/USI/SYSREG registers, separated by at least
100ms. It requires the stock resource/USI mapping and qualified inherited
CCF clocks, reserves both MMIO regions, and releases all resources afterward.
No FIFO data reads, clock enables, register writes, DT changes or transfers.
The host harness executes the actual C across 34 fault cases and rejects
FIFO-read, cleanup, clock-gate, sample-count and write mutations. Probe10
qualified this read-only snapshot on hardware; adapter ownership is next.

The audit also found two ownership hazards in the generic USI driver: cleanup
always changes OPTION even if initialization preserved it, and populated
children need removal before the parent resets/unmaps. The eventual Zuma
variant must preserve OPTION on both paths and order child teardown first.

Downstream preserves unspecified timing bits. At inherited399.36MHz, its
400kHz calculation gives divider 62, SCL-high bitmap0xe0 and start-hold
bitmap0xf0 (~396.19 kHz calculated); mainline AutoV9 is not equivalent. The
read-only baseline cannot prove reset defaults or electrical timing.

Adapter-only qualification must explicitly reject normal and atomic transfer
callbacks before clock/MMIO activity, use class0 and keep I2C_CHARDEV disabled.
Mask and synchronize/free the IRQ while clocks/mappings are still available;
propagate clock/timing initialization failures and guard idle interrupts.

## Probe10 hardware baseline — 2026-10-22

Kernel `08cc18ade279` (`-shiba-hsi2c-diag1`) produced two identical samples
at 652/856 ms. Raw collector capture passed the complete observer, including
all 13 pinctrl providers / 56 banks/ranges, both CCF clocks and eight blocked
HSI2C consumers. No I2C/USB adapter registered.

| Register | Both samples |
| --- | --- |
| CTL | `0x00000048` |
| INT_ENABLE | `0x00000080` |
| INT_STATUS | `0x00000000` |
| FIFO_STATUS | `0x01000100` |
| CONF | `0x980110ff` |
| AUTO_CONF | `0x00030001` |
| TIMEOUT | `0x000000ff` |
| TRANS_STATUS | `0x00080001` |
| TIMING_FS1 | `0x01f0ff00` |
| TIMING_FS2 | `0x030003e0` |
| TIMING_FS3 | `0x003e0000` |
| USI_CON | `0x00000000` |
| USI_OPTION | `0x00000001` |
| USI11_SW_CONF | `0x00000004` |

USI mode 4 selects I2C and CON reset bit 0 is clear. OPTION is 1; preserve its
unspecified bit 0. CTL has master/RX channel enabled, both FIFOs are empty,
AUTO_CONF MASTER_RUN and TRANS_STATUS busybits are clear. Do not claim full
idle: TRANS_STATUS low state 1 and bit 19 remain to be interpreted.

INT_ENABLE=0x80 confirms inherited transfer-done IRQ enable, although status is 0.
Mask/read back before IRQ registration. Observed FS3 divider 62, FS2 high bitmap
0xe0 and FS1 hold bitmap 0xf0 match the planned vendor-style masked updates. The
~396.19 kHz rate remains calculated, not measured. Reset defaults, real IRQ
delivery, FIFO capacity and transactions remain unqualified.

First screen-based capture lost arbitrary chunks; only 12/28 complete records
and no banner survived. The unchanged image then passed with the raw collector
after reconnecting the debug cable. The exact cause of loss is unproven.
Use the raw collector plus a separate sole-reader audit. Its TIOCGICOUNT
fields stayed zero despite 302289 received bytes, so they cannot prove absence
of physical errors. Both attempt directories remain under the kernel workspace:
`artifacts/mainline-hsi2c11-state-10/` and `mainline-hsi2c11-state-10-recapture/`.

Final ADB at 23:08:26 UTC verifies GrapheneOS 2026101601/A, unlocked and
boot-complete, unchanged bootloader/radio, latest watchdog reset. Recovery
was off-UART; the exact reset count/sequence was not observed.
First return had kernel_panic,bug, unattributed off-UART. Both returns
verified unchanged GrapheneOS/firmware; two RAM boots, no persistent writes.

## Probe11 candidate: controller ownership

Kernel `39be8cabeb449f52f25aecb1cc4edb21cf7b886b` adds a bounded
`SHIBA_HSI2C11_ADAPTER` experiment. Source review, native final build and hardware adapter initialization passed;
evidence is recorded in the trial artifacts.
No peripheral or USB support is claimed by adapter registration.

- An early initcall validates the bootloader-fixed live tree, disables all six
  original clients and their flat adapter, and creates USI `10cb00c0/20` with
  empty I²C child `10cb0000/c0`. The resolved GIC parent/SPI659 route is checked
  and copied. Memory/reservation fixups and signed input DT bundle remain intact.
- OF notifiers/device registration have not begun. Successful application sets
  a shared latch required by CCF, USI and I²C. Apply failure panics rather than
  continuing with uncertain topology. Construction failure defers changeset
  destruction until the device-link workqueue exists. Up to seven unapplied
  replacement status properties can remain allocated until reboot on this
  exceptional failure path; do not claim complete allocation cleanup.
- Default pin binding programs the validated PERIC1 gpp21-0/1 function2,
  pull3, drive0, power-down function3 and power-down pull0. `!PM_SLEEP` does
  not suppress the latter pinconf writes. No GPIO value/recovery-pulse operation.
- USI preserves OPTION on initialization and cleanup, rejects `clkreq-on`, and
  removes even partially populated children before reset/unmap. Readback failure
  asserts reset while clocks are still held.
- Zuma uses downstream-style masked bitmap timing (divider62/high0xe0/hold0xf0
  at inherited399.36MHz), CTL8, interrupt masking before and after reset, and
  explicit readbacks before requesting IRQ. Clocks remain enabled for this
  adapter's lifetime. Cleanup masks/synchronizes, frees IRQ, unmaps, then releases
  clocks. Timing/reset errors propagate; an idle IRQ cannot dereference a message.
- Adapter class0, no child nodes and no I2C_CHARDEV. Both normal/atomic transfer
  callbacks return EOPNOTSUPP before clock/MMIO/IRQ activity; functionality0.
  Cached stock aliases remain untouched: discover the adapter by its OF path,
  not an assumed Linux bus number.

Host verification executes actual driver functions: 31 I²C cases, 16 USI cases,
41 topology cases, 29 construction failure points and 11 CCF gate checks.
The existing 105 inherited-clock callback/MMIO cases remain green. Independent
review repeated the new tests and found no blockers in the frozen commit.
These mocks do not prove electrical timing, hardware reset defaults, IRQ delivery,
FIFO capacity or transactions. First physical acceptance requires one adapter,
11 initialization readbacks, USI OPTION1 preserved, two zero-count IRQ samples,
six disabled old clients, seven blocked old controllers, inherited clocks,
pinctrl inventory, init/heartbeat and clean watchdog handoff.

The path to USB remains: adapter initialization → constrained addressed
transactions → TCPC/repeater/USB PHY and DWC3 dependencies → gadget/RNDIS.

## Probe11 hardware qualification — 2026-10-23 UTC

Kernel `39be8cabeb449f52f25aecb1cc4edb21cf7b886b`, release
`7.3.0-rc7-shiba-hsi2c-adapter1`, passed full adapter acceptance with an init-only
recapture. One `zuma-hsi2c-adapter-only` adapter has OF path
`/usi@10cb00c0/i2c@10cb0000`; USI and I2C both bind. All eleven initialization
readbacks pass: CTL8, INT_ENABLE0, INT_STATUS0, FIFO_STATUS01000100,
CONF980110ff, AUTO_CONF000300ff, TIMEOUTff, TRANS_STATUS00080001,
FS1 01f0ff00, FS2 030003e0, FS3 003e0000. USI CON0/OPTION1 preserved.
Two samples of GICv3 SPI659 (hwirq691, Linux IRQ87) have nine zero counters.
This proves quiet samples, not delivered IRQs or electrical bus timing.

Six old clients are disabled; seven other old controllers remain blocked.
All 13 pinctrl providers / 56 banks/ranges, inherited399.36MHz/66.624MHz CCF
outputs, bounded watchdog feed, init and heartbeat pass. Accepted at host15.58s,
RAM-init3.45s. No captured mainline panic, WARNING/BUG splat or subsequent reset. Native pyrocene build
9m49s, 82 config settings and strict -Werror object checks passed.

Initial capture stopped before RAM boot when a staged GrapheneOS OTA selected
B despite Android still running 2026101601/A. The owner booted Android off-jig;
2026102101/B completed. Fastboot then verified B bootable/successful and
snapshot status none; A was marked unbootable, consistent with Android's merge
cleanup. Signed old/new DTBO payloads and SoC DTB bundles are byte-identical,
as are signed bootloader/radio images. This is release comparison, not a direct
partition readback. Preserve both slots' observed metadata; no slot repair or
snapshot commands were issued.

First actual RAM boot initialized the adapter, but the init looked under the
obsolete `/sys/class/i2c-adapter` path. Its observer also assumed one IRQ CPU
counter. The original failed record remains immutable; offline interpretation
establishes quiet IRQ samples, while adapter count/OF identity remain missing.
Recapture uses `/sys/bus/i2c/devices/i2c-*` and requires nine quiet counters.
65 negative observer cases, 13 actual CLI/deadline cases and four host-fixture
checks exercising the actual init inventory pass. A subsequent independent review repeated the recapture host checks, verified
packed image boundaries and found no blocker. The kernel source and first-run
interpretation were independently reviewed.

Two RAM boots, three ADB bootloader entries; no workflow flash/slot/firmware/
snapshot writes. GrapheneOS itself performed its OTA. First return verified the
new B cohort with kernel_panic,bug; origin unqualified. Final ADB at 20:16:45 UTC verifies GrapheneOS 2026102101/B, boot-complete and unlocked, unchanged bootloader/radio, latest watchdog reset. Recovery was off-UART; the exact reset count and detach timing were not observed.

Corrected image SHA256
`00624d9db1b154d14d5ad256ae7f096dad29aa3c7d5725c7cb137fbdd43d6bbc`
(5730304 bytes); original image
`6421b26e0727145787075fcbcc2125d57f64433c5adeea13f5f7c543cd98d406`.
Artifact folders in the kernel workspace: `mainline-hsi2c11-adapter-11/`
(deferred entry), `mainline-hsi2c11-adapter-11-post-ota/` (incomplete inventory),
`mainline-hsi2c11-adapter-11-inventory/` (accepted capture).

## Addressed-transfer work after adapter qualification

Audit the Zuma path explicitly before enabling the generic Exynos transfer
callbacks. In the pinned source, `exynos5_i2c_message_start()` calls bus-check,
which can emit manual recovery clocks; exclude that from the first addressed
identity-read experiment. Generic IRQ handling gives TRANS_DONE precedence
over error bits, whereas downstream checks errors first. Exercise combined
DONE/error status, partial RX, TX FIFO progress and timeout cleanup against the
actual C before hardware. Clear the message pointer only after masking/flushing
and synchronizing the IRQ; late interrupts must not touch an expired buffer.

Downstream Zuma excludes CPU8 from transfer IRQ affinity. The present quiet
IRQ samples cannot validate delivery on any CPU. First transfer qualification
must prove bounded completion/error handling and real IRQ delivery separately.
Keep all six clients and i2c-dev disabled, prohibit scans/recovery pulses/retries,
and establish MAX77759's readable identity registers from its pinned driver
before choosing a register-pointer write plus read at address 0x25. Mainline's
Maxim TCPM match is `maxim,max33359`; no alias proves MAX77759 parity.

The first addressed transactions are now qualified: probe12 PID0x59, probe13
revision0x0002, and probe14 replay of the same RX2 through the extracted
internal message engine. Public callbacks still reject; larger messages have
host-model coverage only. See [hsi2c11-bounded-transfers.md](hsi2c11-bounded-transfers.md)
for engine limits, wire proof and the streaming-TX/TCPC work boundary.

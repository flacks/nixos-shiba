# HSI2C11: next adapter boundary

The clock provider must leave the stock consumer blocked. A clock-name alias
would select the old Exynos5 hardware model, not Zuma's modern interrupt and
bitmap-timing layout. Start from the mainline AutoV9 variant and explicitly
qualify the differences against pinned downstream soc/gs
`057ab18a9cc0e318538b419eafc565a7fbe1d320`.

The bootstrap provider currently requires the flat stock consumer, 0x1000
resource and stock clock names. Update its DT gate together with the USI/I2C
layout, after explicitly disabling child devices.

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
all 13 pinctrl providers/56 banks/ranges, both CCF clocks and eight blocked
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

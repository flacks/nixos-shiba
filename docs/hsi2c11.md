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
FS3 and subtracts one. At source-calculated399.36MHz these imply ~396.19kHz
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
FIFO-read, cleanup, clock-gate, sample-count and write mutations. Hardware
qualification is pending.

The audit also found two ownership hazards in the generic USI driver: cleanup
always changes OPTION even if initialization preserved it, and populated
children need removal before the parent resets/unmaps. The eventual Zuma
variant must preserve OPTION on both paths and order child teardown first.

Downstream preserves unspecified timing bits. At inherited399.36MHz, its
400kHz calculation gives divider62, SCL-high bitmap0xe0 and start-hold
bitmap0xf0 (~396.19kHz calculated); mainline AutoV9 is not equivalent. The
read-only baseline cannot prove reset defaults or electrical timing.

Adapter-only qualification must explicitly reject normal and atomic transfer
callbacks before clock/MMIO activity, use class0 and keep I2C_CHARDEV disabled.
Mask and synchronize/free the IRQ while clocks/mappings are still available;
propagate clock/timing initialization failures and guard idle interrupts.

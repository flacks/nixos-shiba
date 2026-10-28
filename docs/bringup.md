# Driver work

## Stage60/61: scalar ACPM dispatch and fixed UPDATE hardware pass

Scalar raw reads/writes select the existing single-register operations;
larger BULK and firmware UPDATE dispatch remain. Stage61's one-RAM trial
qualified READfc/UPDATE(value3c,mask3f)/status-only ACK/independent READfc,
all24 IPC stores, init and heartbeat. GrapheneOS2026102101/B return is verified.
The attached recovery trace captures a stock Mali cleanup BUG and fatal Oops;
its initial cause and full reset sequence remain unqualified. The one-RAM/
UPDATE approval is consumed. Reusable S2MPG14 regulator and USB ownership remain
next. See [pmic-update.md](pmic-update.md) and
[pmic-regmap-single.md](pmic-regmap-single.md).

## Stage59: status-only PMIC WRITE ACK

The RAM trial passed readfc, a matched status-only WRITE ACK and independent
readbackfc at705/705/708ms. All three reached phase9/consume/ACK,24 IPC stores
and mainline init/heartbeat; route/mask checks stayed unchanged. One-RAM
approval consumed. Result and limits: [pmic-write-ack.md](pmic-write-ack.md).

## Stage58: fixed LDO19 write protocol

The first read returnedfc; one fixed WRITE request received a matched status0
reply with zero word1, then the extra payload-echo guard stopped before ACK or
readback. The write may have applied. One-RAM approval consumed; no retry.
Next reproduce the actual ACK contract and keep independent readback mandatory.
See [pmic-rewrite.md](pmic-rewrite.md).

## Stage57: USB supply control reads

The RAM test returned3d=fc/33=e6/32=24/44=4f with all four matched replies,
32 IPC stores and init/heartbeat. Programmed selectors are3.3/1.2/0.75V, all
normal mode; physical outputs are unmeasured. No rail write or reusable provider.
Result and recovery: [pmic-rails.md](pmic-rails.md).

## Stage56: fixed S2MPG14 CHIPID canary

Mainline returned CHIPID0x03 from one fixed IPC2/Speedy0/type0/register0x0b read,
with matched timestamp echo, preserved mask and ordered init/heartbeat. The
one-RAM approval is consumed. No PMIC rail write or reusable provider. Evidence: [pmic-id.md](pmic-id.md).

## Stage55: mailbox boot-handoff capture

The RAM candidate booted and completed two AP mask/raw/masked/mask samples
at713/816ms, all zero, under a verified watchdog feed and unchanged sequential
route controls. It reached init and a later heartbeat; no PMIC request was sent. Stage39's external ALV/genpd requirement
is specific to that retained-owner prototype; it does not block bounded early
PMIC work. This enabled the fixed channel-2 PMIC-ID canary in stage56, with
transport-wide deadline checks. See [mailbox-handoff.md](mailbox-handoff.md).

## Source stage 39: retained APM mailbox PCLK

The default-off provider holds a real PLL_ALV_DIV2_APM input and attached
real powered domain, then only the FUNC/mailbox gate fields. It preserves
the captured FUNC/FUNCSRC/NOC/QCH route and reports the actual parent rate.
No board wiring or clock/IRQ/firmware ownership is invented. Real upstream
owners and asynchronous mailbox IRQ/mask lifecycle still precede activation;
see [apm-mailbox-clock.md](apm-mailbox-clock.md).

## Hardware stage 38: APM configuration capture

One RAM boot captured equal seven-register samples at 705/808 ms plus init,
heartbeat and watchdog feed. ADB verifies GrapheneOS 2026102101/B return with
unchanged firmware and watchdog reset reason; physical return method/count
were not observed. The route selects PLL_ALV_DIV2_APM/NOC divide 1; vendor
nominal 400 MHz is not measured. See stage 39 documentation for decoded policy.

## Source stage37: CMU_APM clock observation

A default-off seven-register CMU_APM observer is modeled/reviewed and compiled
natively. It supplies no clock or power hold and does not touch mailbox IRQs
or queues. Pinned source distinguishes APM from TOP, nominal parent rates,
system-power restoration and the vendor asynchronous IRQ owner. Next is a
separately frozen, owner-coordinated RAM capture before selecting a real
clock/power/IRQ contract; see [apm-clock-observation.md](apm-clock-observation.md).

## Source stage36: ACPM mailbox lifetime contract

Typed provider results, persistent message storage and TX-locked direct
retirement resolve the stage35 retained/retried request hazard. Actual core
integration, waiting-writer/free/rebind tests, independent review and both
native -Werror objects pass. No restricted compatible is selected. Next is
real mailbox parent/gate/QCH, power lifetime and IRQ/firmware-mask ownership;
see [acpm-mailbox-lifetime.md](acpm-mailbox-lifetime.md). Earlier SRAM
publication and normal response-reader quiescence remain separate limits.

## Source stage35: inactive mailbox policy and core lifetime boundary

An optional provider policy preserves INTMR and checks admitted polling bits,
with legacy GS101/850 behavior retained. No compatible selects the mode.
Actual mailbox-core replay shows provider errors are queued/retried and can
outlive ACPM's stack-local message. Resolve that error/lifetime contract,
then real clock/power/IRQ ownership, before activation. See
[mailbox-polling-policy.md](mailbox-polling-policy.md).

## Source stage34: explicit ACPM channel admission

An optional match-data mask admits only validated normal polling queues;
unopened buffer/late-init/SACPM entries receive no client transport, and the
public API rejects unopened channels before MMIO. Clock and DT child choices
are independent; GS101 behavior is preserved. No Zuma compatible is selected.
Mailbox provider power/clock/IRQ-mask ownership remains next before protocol
activation. See [acpm-channel-policy.md](acpm-channel-policy.md).

## Stage33: restore init kmsg logging

The minimal RAM init returns to the qualified kmsg sink while reusing the
exact stage32 kernel. One RAM capture passes all init/heartbeat/watchdog/
descriptor gates at host14.123s, with target heartbeat1.77s. ADB verifies
GrapheneOS2026102101/B return with unchanged firmware. The latest kernel_panic
reset reason is off-UART and unattributed; owner reports2–3 reboots after
watchdog reset before GrapheneOS returns. See [acpm-init.md](acpm-init.md).

## Source stage32: resident ACPM descriptors

A default-off diagnostic reads two bounded AP channel-table observations,
without following queue/indirect offsets or enabling protocol/mailbox support.
One RAM boot captures16 identical descriptors at705/808ms, including PMIC2
qlen5/size16 and mixed buffer/SACPM channels. Full acceptance remains false
because init output was absent. ADB verifies GrapheneOS2026102101/B return
with unchanged firmware and latest watchdog reset. See [acpm-descriptors.md](acpm-descriptors.md).

## Source stage31: ACPM per-profile queue headroom

RX-front spacing is selected by match data; GS101 keeps one entry/minimum
two. The future two-entry/minimum-three policy is tested through modeled
match inputs and actual C, without adding a Zuma compatible. TX-rear and
publication stay +1. See [acpm-queue-headroom.md](acpm-queue-headroom.md).

## Source stage30: ACPM SRAM discovery bounds

The existing core validates the header, descriptor table, index words and
payload spans before using firmware offsets. Captured values drive pointer
setup; every channel is discovered before mailbox acquisition. Unusable
geometry skips saved buffers, and transport releases before buffers.
Spatial bounds do not establish firmware coherence, ownership or a Zuma
profile. See [acpm-sram-bounds.md](acpm-sram-bounds.md).

## Source stage29: ACPM request and live-index bounds

Three existing functions now reject empty/overflowing requests, missing RX
storage, unsupported geometry and invalid observed ring indices before unsafe
access/publication. Existing queue spacing is preserved. The vendor audit
matches several ABI fields but identifies SRAM/discovery, two-element
headroom and mailbox/child ownership gates before Zuma activation.
See [acpm-transfer-bounds.md](acpm-transfer-bounds.md).

## Source stage28: retained HSI0 USB2 clocks

The default-off provider holds real oscillator/ALT inputs and an attached
power domain, validates the inherited PLL/mux/divider/QCH profile, and holds
eleven USB2 gates without retuning routes. Four CCF outputs keep REF, LINK,
APB and control BUS distinct. Unknown rates and invalid snapshots fail;
atomic callbacks avoid sleeping APIs. This is a limited handoff owner, not
full Zuma CMU/PMIC or suspend support. Real upstream clock/domain providers,
repeater 1.8 V/RESETB and combined board qualification remain next.
See [hsi0-usb2-clocks.md](hsi0-usb2-clocks.md).

## Source stage27: Zuma USB2 BLKCON/DWC3 glue

The default-off peripheral/high-speed glue now owns BLKCON and one synchronous
DWC3 core, retaining real clocks/domain while bound. Physical VBUS and TCPM
data grants drive an independent UDC gate; hardware connection failures latch
reuse disabled, with callback drain before teardown. Board activation and
RNDIS remain pending. See [zuma-usb2-glue.md](zuma-usb2-glue.md).

## Source stage26: error-aware TCPM physical VBUS

BLKCON/DWC3 design work found signed controller-read errors converted into
VBUS-on. TCPM now validates event/init samples and exposes a separate physical
`PRESENT` snapshot that returns errors; charge `ONLINE` remains unchanged.
Reset/publication/teardown validity is explicit. Glue and board activation
remain next. See [tcpm-vbus.md](tcpm-vbus.md).

## Source stage25: Zuma minor0 eUSB2 PHY

The default-off Zuma provider owns a separate eUSB register window, real
clock/rate references, a required repeater and a bound-lifetime genpd hold.
It checks inherited UTMI isolation and prevents power-on after incomplete
cleanup. BLKCON glue and Shiba activation remain separate gates.
See [zuma-eusb2.md](zuma-eusb2.md).

## Source stage24: TUSB2E11 PHY provider

A default-off, per-device I2C/generic-PHY provider owns real supply references,
optional reset, readiness, masked register control and error cleanup. Board
binding remains gated on real rails/reset and Zuma consumer/glue ownership.
See [tusb2e11-provider.md](tusb2e11-provider.md).

## Source stage23: SNPS eUSB2 clock-error ownership

The kernel fork now retains the successfully created PHY for unsupported-clock
error reporting. Actual-C host, independent and strict native ARM object
checks pass. Production pins and the stage22 hardware qualification remain
unchanged. See [snps-eusb2-clock-owner.md](snps-eusb2-clock-owner.md).

## Stage22: HSI0 clock and power observation qualified

The single RAM boot captures two read-only HSI0 clock snapshots through the
existing provider's owned TOP mapping. It checks PMU power/status before each
sample and tuple stability afterward; a failure preserves the qualified I2C
provider. Host/native checks and hardware capture pass: 52 identical CMU
registers, PMU1/1/3, inherited repeater03/RX1 retained; GrapheneOS B return
verified. The selected physical link uses ALT. See
[hsi0-clock-state.md](hsi0-clock-state.md).

## Stage21: fixed repeater revision probe qualified

One default-off diagnostic reads address3e/registerb0/RX1 through regmap and
the registered bounded adapter. It replaces the TCPC identity read, consumes
one attempt, and synchronously removes its temporary client. Host/native
checks and the single RAM boot pass: revision03, RX1, result/reset0, stable
IRQ accounting; GrapheneOS B return verified. No repeater policy, supply,
reset, tuning or PHY operation is introduced. See `repeater-revision.md`.

## Source stage20: MAX77759 register profile

The existing MAX77759 compatible now selects chip-specific init: vendor banks
masked, POWER_CTRL fields preserved with bleed enabled, vendor VCONN300mA and
extended-status ordering. Legacy MAX33359 writes remain unchanged. UNINIT
defers probe before writes; common reset-fault clear uses one byte. Host checks
and native strict/full builds pass; all Shiba clients remain disabled.
See `max77759-init-profile.md`.

## Source stage19: contaminant errors and field recovery

Contaminant checks return errno and preserve the previous classification on
measurement or re-arm failure. A chip mutex serializes checks; mutating failures
attempt all owned-field restores and keep the primary error. IRQ errors reach
quarantine; the void callback reports without clean/IRQ disable. Host regressions
and native strict/full builds pass; TCPC remains disabled/unbound. See `tcpc-contaminant-errors.md`.

## Source stage18: explicit vendor completion and hardware-init errors

The Maxim error sentinel is replaced by explicit vendor completion. TCPM
checks hardware init before Type-C exposure and reports reset errors without
restarting init policy. Existing register sequences and disabled clients
remain unchanged. Host regressions and native strict/full builds pass. See
`tcpc-init-contract.md`.

## Source stage17: TCPC initialization and ALERT bounds

Maxim initialization errors now reach all direct callers. The changed direct
IRQ handlers stop on transport/reset failure; ALERT drains have a pass/time
budget and sticky host IRQ quarantine. RX header access is bounded. Host fault
checks and native nine-object strict/full builds pass. All Shiba TCPC clients
remain disabled, with no new phone action. See `tcpc-init-alert.md`.

Next: explicit USB2 peripheral owners, TX32/ALERT wire proof as needed,
and repeater/PHY/DWC3 toward RNDIS.

## Probe16: fixed regmap/I2C-core revision read qualified

UTC 2026-10-24T15:55:36.066079+00:00; kernel `4c02452a6f40aa59d23579e7dc3e9ae21b1f6ad0` / -shiba-regmap1; RAM candidate ece60d52.
The one address25/pointer04/RX2 operation returned0002 through generic regmap,
I2C core and the normal adapter callback. Marker result0, bytes2/valid1,
TX1IRQ/status80 and RX1IRQ/status82; reset0, idle0. Temporary dummy client
removed; no I2C clients remain. IRQ87/GIC691 stable on nine CPUs [2,0,0,0,0,0,0,0,0],
CPU8zero. Retained eleven readbacks, USI OPTION1, seven blocked buses,
inherited clocks,13 pinctrl controllers/56 banks/ranges and watchdog/init pass.

Frozen capture 45102B SHAdbb2b3cfff528df77038fee48d9b83f729bf32e003d3b76bdbac88db7d0a9546, raw0600.
Host15.906s/init3.5s. Collector closed before
disconnect cue, TX0/errors[], root serial FD audit empty. Independent runtime review passes. Only the known initial-console warning
was captured; no panic, WARNING/BUG splat, subsequent reset or watchdog expiry.

One ADB entry timed out after15s; exact read-only fastboot and correlated UART
gates subsequently passed. One RAM boot exit0, no retry. Host functions.store
rejected undefined session_id after the boot runner completed immediately;
its saved boot-result proves exit0 and the device command was not repeated.

ADB at 2026-10-24T16:29:06.145595+00:00 verifies GrapheneOS2026102101/B boot-complete with
unchanged bootloader/radio. Owner reports the screen unlocked and jig reconnected.
Boot reasons: `watchdog,apc,early` / `watchdog`. The off-UART reset sequence was
not observed, so automatic return remains unqualified. No agent return reboot,
flash/slot/partition/firmware/eUICC changes. The fixed RX2 path is the qualified
operation; streamed TX32/other shapes, TCPC policy, ALERT and USB remain pending.

Probe14 kernel `73dc1316c06d` qualifies the extracted internal message engine
for the same pointer04/RX2 operation: revision0002, result/reset0, idle IRQ0,
one TX and one RX IRQ with stable nine-CPU totals. The remaining inventory
guards pass. Larger TX1..16/RX1..64 shapes remain host-model coverage only;
public transfers and all clients stay gated. Native build and independent
source/package/image/session/runtime reviews pass. ADB verifies GrapheneOS
2026102101/B returned with unchanged firmware. Latest kernel_panic,bug was
outside the capture; failing kernel and cause are unqualified.
See [hsi2c11-bounded-transfers.md](hsi2c11-bounded-transfers.md).

Streamed TX32 now passes actual-C host and native strict/full checks; public callbacks and all clients
remain gated. Larger writes still need wire proof. See
[hsi2c11-streamed-tx.md](hsi2c11-streamed-tx.md) for FIFO/error/completion bounds.

Probe12 hardware accepts one TCPC PID read: 0x59 at address 0x25/register 0x02, one TX and one
RX IRQ, reset/readbacks pass. See [hsi2c11-id-read.md](hsi2c11-id-read.md).
Generic transfers, TCPC policy and USB remain unqualified. Final ADB verifies
GrapheneOS 2026102101/B after owner-assisted bootloader Start off-jig. Repeated
off-jig restarts preceded that return; latest reset reason kernel_panic is
unattributed, and automatic return remains unqualified.

Probe13 kernel136ba1b63a90 qualifies one two-byte BCD_DEV read at0x04,
returning0x0002 with valid phases/reset and stable delivered IRQ totals. All
retained inventory guards pass. ADB verifies GrapheneOS2026102101/B returned,
firmware unchanged, latest watchdog reset; off-UART recovery unobserved. See
[hsi2c11-revision-read.md](hsi2c11-revision-read.md). Public transfers still reject.


| Area | Current evidence | Next |
| --- | --- | --- |
| Core | Nine CPUs, PSCI, GICv3, timer and RAM init through 132s | Longer driver probes |
| Watchdog | 12 bounded CL0 reloads and 60s expiry proven | Proper clock/secure-PMU watchdog driver |
| UART | Earlycon works; normal UART unbound | Zuma binding/clock/pinctrl |
| Pinctrl | 13 providers / 56 GPIO banks and ranges qualified | GPIO IRQ delivery |
| PERIC1/I2C | Fixed PID/revision/RX2 qualified; TX32/RX64 host coverage; fixed regmap path qualified; clients stay disabled | TCPC initialization/ALERT and board parity; see hsi2c11-streamed-tx.md |
| USB | Repeater revision03/RX1 qualified; no UDC/PHY/role/Type-C devices | Repeater/PHY clock, power and reset ownership, then DWC3/RNDIS; see usb2-phy-owners.md |
| Mobile NixOS | Not booted on Shiba | Stage 1 and authenticated USB SSH |
| UFS/display/modem/audio | Not qualified | After sustained debug transport |

Probe11: `39be8cabeb44`, `-shiba-hsi2c-adapter1`, booted and passed full
adapter qualification after an init-only recapture. One adapter at the new OF
path, eleven readbacks, USI OPTION1, two zero-count nine-CPU IRQ samples, six
disabled clients, inherited clocks/pinctrl and RAM heartbeat all pass. Quiet IRQ
samples do not prove delivery; all transfers remain rejected. Native build
9m49s, 82 settings and strict object checks passed.

First entry found a staged GrapheneOS OTA selecting B; no candidate was booted.
GrapheneOS completed 2026102101/B, snapshot none, B successful and A unbootable.
First actual RAM boot established driver initialization but missed sysfs adapter
identity because the init used an obsolete class path; its observer also assumed
one CPU IRQ counter. Both defects were corrected without kernel changes. That
attempt remains accepted=false. The corrected image passed at host15.58s,
RAM-init3.45s. No captured mainline panic, WARNING/BUG splat or subsequent reset. First return reported
kernel_panic,bug; its origin is unqualified. Final ADB at 20:16:45 UTC verifies GrapheneOS 2026102101/B, boot-complete and unlocked, unchanged bootloader/radio, latest watchdog reset. Recovery was off-UART; the exact reset count and detach timing were not observed.
See `hsi2c11.md` and the three `mainline-hsi2c11-adapter-11*` artifact folders.

Probe10: `08cc18ade279`, `-shiba-hsi2c-diag1`, booted and captured two
identical 14-register HSI2C11/USI-v2 samples at 652/856 ms. See `hsi2c11.md` for
values and ownership implications. Raw UART capture passed all inherited
pinctrl/CCF/watchdog/I2C guards; no captured panic/reset. The first screen-based
attempt was incomplete; the same image passed with the raw collector after
debug-cable reconnection. Native build 9m45s, 80 settings, strict object compile,
34 C cases/five mutations and 39 observer rejections/13 CLI cases passed.
Final ADB at 23:08:26 UTC verifies GrapheneOS 2026101601/A, unlocked and
boot-complete, unchanged bootloader/radio, latest watchdog reset. Recovery
was off-UART; the exact reset count/sequence was not observed.
First return was verified on the same cohort with kernel_panic,bug; its
panic is unattributed. Two RAM boots total; no flash/slot/firmware writes.

Probe09: `44a6d8320bb2`, `-shiba-peric1-clk1`, booted. Read-only PERIC1
provider passes stock clock lookup/prepare/enable and reports calculated
399.36MHz IP / 66.624MHz PCLK through CCF. No clock/USI/I2C writes or
transactions. The incompatible stock I2C consumer stays blocked. Native
pyrocene build7m54s,79 settings retained;54 decoder/105 callback cases and
four rejected mutants. All pinctrl banks/ranges still pass. Three watchdog
feeds and heartbeats through12.23s captured; no mainline panic/reset.
Host observer corrected offline for normal removal of waiting_for_supplier
after binding; original record preserved,26 rejection cases pass. ADB at
22:10:30UTC verifies GrapheneOS 2026101601/A, unlocked/boot-complete, unchanged
firmware and watchdog reset. Recovery was off-UART. Evidence: `artifacts/mainline-peric1-provider-09/` in
the kernel workspace. Next: `docs/hsi2c11.md`.

Probe08: `50bea4828f79`, `-shiba-cmu-diag1`, booted and captured two identical
23-register clock samples at 453/716 ms. All 13 pinctrl providers, 56 bank
identities and 56 GPIO ranges passed; first watchdog feed and RAM heartbeat
observed. Eight HSI2C controllers still fail clock lookup. Native pyrocene
build: 7m55s, 78 settings retained. No clock/USI/I2C writes. See `docs/clocks.md`;
evidence is under
`~/Sources/linux/pixel8-shiba/artifacts/mainline-peric1-clock-08/`.
Final ADB at 21:32:51 UTC verifies GrapheneOS 2026101601/A, unlocked and
boot-complete, unchanged bootloader/radio, latest watchdog reset. Capture
stopped after the detach cue; the recovery sequence was off-UART.

Probe05 (`a58f5fdfe405`): CL0 WTCON=0x1af39, WTDAT=0xffaf,
WTCNT=0xf81a -> 0xf799 over 119 ms, WTMINCNT=0x8000. Reset on;
window/interrupt off. CL1 WTCON=0x18021, data/count/window=0x8000,
count unchanged over 114 ms. Its enable bit does not prove PMU counter enable.

Probe06 candidate (`2a6d439dd887`, `-shiba-wdt-feed1`): reload only CL0 WTCNT
every five seconds for 60 seconds. Require the observed control/reload/window
and decreasing count before each feed. Stop on expiry or unexpected state.
Native ARM build passed. Hardware confirmed 12 reloads from 0.556 to 56.800s,
expiry at 60.640s, RAM init alive through 111.34s; no mainline panic captured.
GrapheneOS 2026101601/A returned with unchanged firmware. Owner saw two restarts;
latest reset is kernel_panic, with retained stock Android surfaceflinger
__list_add_valid BUG metadata (truncated log). Clean recovery remains open.
Host checks cover 45 predicate, six worker and eight capture-monitor cases.
This bridge will be replaced by proper watchdog/provider support.

Source: Google soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`s3c2410_wdt.c`; Zuma PMU fields differ from GS101.
Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-watchdog-05/` and
`mainline-watchdog-handoff-06/`.

Agree capture timing before boot. Keep the jig attached during capture and
GrapheneOS recovery. Several intervening watchdog recovery reboots are expected
regardless of the jig; a complete trace is needed to attribute later panics.

Probe07 (`9b20f182879f`, `-shiba-pinctrl1`): all 13 pinctrl providers bound and
56 GPIO OF bank identities match. All eight HSI2C probes reach clock lookup
and fail with `-ENOENT`; no adapters or USB classes yet. Native pyrocene build
took 8m20s; 77 Kconfig requests retained. Twelve bounded watchdog feeds,
expiry at 60.640s and RAM-init heartbeats through 131.94s; no mainline panic captured.

The inventory glob missed the `-samsung-pinctrl` directory suffix, so GPIO
range geometry was not captured and full observer acceptance remains false.
The next init template fixes that glob. Runtime IRQ delivery remains unproven.
See `docs/pinctrl.md` for driver scope, stock DT defects and the UFS regulator
exclusion. Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-pinctrl-07/`.

Final ADB at 20:46:17 UTC verifies GrapheneOS 2026101601/A, boot-complete,
unlocked, with unchanged bootloader/radio and reset reason `watchdog,apc,early`
(`sys.boot.reason=watchdog`). Capture continued after the disconnect cue;
physical detach timing was not observed. No panic captured in the later stock
boot segment, but this does not establish a fully observed single-reset return.

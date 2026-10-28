# Shiba mainline RNDIS RAM trial

Stage67 boots mainline on Shiba and exposes working RNDIS. One attended RAM
boot passed three ICMP exchanges and an exact HTTP proof transfer. GrapheneOS B
returned and its build, bootloader and radio baseline were verified unchanged.
This qualifies the bounded bootloader-handoff path; sustained ownership remains
separate work.

Kernel source: `2fda40ab27d8e4077b44d959d44262def7cf7d4a`.
Release: `7.3.0-rc7-shiba-rndis1`.
Candidate: 5,623,808 bytes, SHA256
`2d89ace3969bbef5280b877e2ff660f633e78d0fc83c55c975659a833125548b`.
Private artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-usb-rndis-67/`.

The signed-release four-DTB bundle stays byte-identical to the qualified boot
recipe. ABL applies its normal slot overlay and runtime reservations. An opt-in
early changeset validates the stock Shiba USB/PHY/PMU/GIC resources, disables
the old USB parent, child and combined PHY, and creates the generic topology
described in [the USB DRD notes](zuma-usbdrd.md). Detached phandles exist before
attachment; the existing PMU selects only `google,zuma-pmu`, avoiding a premature
raw syscon regmap. GIC SPI402 retains its four-cell encoding.

This peripheral/high-speed experiment inherits rails, repeater, HSI0 clocks
and DMA translation state. Its fixed 19.2 MHz metadata is a nominal reference,
not a measured rate or permanent clock owner. Generic SNPS reset/timing and
actual DMA still need Shiba testing. The qualified 60-second watchdog handoff
and CPU power exclusions remain; feed1 need not precede USB probe. Block
storage, modules, GPU, I2C/PMIC diagnostics, mailbox and Type-C policy are off.

Native Pyrocene build and verification pass all 92 requested settings and the
full Image/vmlinux link. The handoff, DRD and SNPS objects use the persistent
ccache wrapper and exact `-Werror`. The packed static BusyBox was executed
natively to verify required applets and init syntax. Raw header/extents, LZ4,
newc modes/devices, nonoverlapping load addresses and unchanged DT bundle pass.
Production kernel pin/config/recipe/lock/derivation remain unchanged.

RAM init creates one RNDIS function with serial `shiba-rndis67`, host MAC
`02:67:00:00:00:01` and target MAC `02:67:00:00:00:02`. Target address is
`172.16.88.2/30`; host is `.1`. This avoids the OnePlus `172.16.42.0/24`
network. A RAM-only HTTP service exposes `/proof.txt` on port8080.

The host tester requires the exact USB serial, VID/PID and MAC, reserves one
attempt, configures only that interface, and requires three ICMP replies plus
the exact HTTP response for this trial/release. Each forward command shares a
75-second boot-relative deadline. Cleanup intent is recorded before a command
can apply, and inverse host changes require the same interface identity.
UART must separately attribute the release, topology, armed/feed1 sequence,
init/bind/address order and configured UDC with RX/TX. Newline framing, pending
tails, malformed producer records and bounded fields are checked explicitly.

Focused tests execute actual topology C with OF boundary models, real gadget
setup on a temporary configfs model, and actual host/session code with command
and target boundaries modeled. These cover error-after-effect cleanup,
exclusive attempts, stream framing and session digest binding. Independent
controls and preserved RED reproductions are in the artifact directory.

## Hardware result, 2026-10-28

The approved image booted once with fastboot exit0. Host `enp10s0f2u1` matched
the trial serial/MAC/VID/PID. All three ICMP replies arrived with 0% loss
(0.182–0.647 ms); HTTP returned exactly:

```text
SHIBA_RNDIS_PROOF trial=mainline-usb-rndis-67 release=7.3.0-rc7-shiba-rndis1
```

UART independently recorded the same kernel, init, gadget binding and address,
then UDC `configured`, RX28/TX10 at uptime5.66. The host removed its temporary
IPv4 address successfully; the interface was already UP, so no link-down
inverse was owed. All twelve watchdog feeds and expiry at60.64s were captured.

The live assessor incorrectly rejected the legitimate initial UDC state
`not attached`, whose space was missing from its modeled grammar. This froze
its mainline report early, but the same read-only collector continued through
watchdog expiry and recovery. The original negative summary is preserved.
A RED/GREEN regression and explicit `usb_state_string()` enumeration fix now
accept that transition and reject invented states. Post-run analysis of the
exact raw byte range through expiry confirms the configured packet counters;
the independent host packet/proof result carries traffic success.

Open debugging detail: PID1 stopped emitting heartbeats after5.66 around its
optional target-to-host ping. The cause is unproven; watchdog work continued
through60.64, so this does not establish a global kernel hang. The bounded
smoke test does not prove sustained service or full power management.

UART closed cleanly at the 240-second boot-relative limit with zero serial
bytes written. At19:52:52 UTC ADB verified GrapheneOS2026102101/B, bootcomplete1,
bootloader `ripcurrent-17.0-15681527` and radio
`g5300i-260604-260807-B-16036236`. Reset reason was `kernel_panic`; its initial
cause is not attributed from that property. The one-boot approval is consumed.
No flashing, slot, modem firmware, eUICC or persistent-install change occurred.

Next: turn this proven first link into a longer lived debug environment, track
the PID1 reporting boundary, and replace inherited supply/clock/domain/Type-C
state with real ownership as driver parity develops. Keep both jig cables
attached for later captures and permit intervening stock recovery restarts.

Previous: [Zuma USB DRD lifecycle](zuma-usbdrd.md).

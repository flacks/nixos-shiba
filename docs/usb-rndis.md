# Shiba mainline RNDIS RAM trial

Stage67 prepares the first generic USB/RNDIS boot candidate. It has passed
native build and host image checks. USB enumeration and traffic on Shiba are
still unproven; do not infer them from the test fixtures or an init marker.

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

Next: one artifact-scoped RAM boot after owner readiness/approval, then inspect
UART and actual host traffic and verify return to GrapheneOS B. Keep both jig
cables attached throughout; no unplug sequence. Multiple recovery restarts
can occur. No flashing, slot changes, firmware, eUICC or persistent install is
part of this trial. Record runtime evidence here before claiming RNDIS works.

Previous: [Zuma USB DRD lifecycle](zuma-usbdrd.md).

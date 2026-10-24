# TCPCI vendor completion and TCPM hardware-init errors

Source stage18 follows the init/ALERT hardening in `tcpc-init-alert.md`.
Maxim's registers are still initialized by probe, start-toggling and its
custom hard-reset paths. Its init callback now returns positive completion
instead of the deliberate negative sentinel. Generic TCPCI retains the
common readiness/fault preamble, then interprets vendor init as negative
errno, zero to continue, positive to skip the generic register tail. No
Maxim register values, masks, matches or client states change. Existing
RT1711H/MT6360/MT6370 callbacks use zero-success/negative-error semantics.

TCPM hardware initialization is separate from its policy initialization.
Registration requires the callback and runs it with the port mutex held
before creating the Type-C port/altmodes or setting registered. Failure
returns the exact errno through existing PD/role/debug/workqueue cleanup;
it does not invoke the bus-writing port reset. The earlier power-supply
registration and port allocation remain device-managed. This is not a
general claim about all asynchronous framework lifetimes.

Reset keeps its public void API, reports hardware-init failure and does
not enter the initialization policy sequence on failure. Already queued
policy work and an existing connection are not quiesced; partial hardware
writes are not rolled back. Global reset recovery and electrical safety
remain separate work. Generic TCPCI registration also propagates its
previously ignored auto-discharge setup write error before acquiring a
connector fwnode or registering TCPM.

Tests execute the actual TCPCI init/register and TCPM init/register/reset C
functions with modeled framework and register boundaries. They cover vendor
completion versus zero/missing callback,24 callback/register errors, a
readiness timeout,4 auto-discharge errors and fwnode unwind,5 TCPM hardware
errors, successful ordering/once-only init, reset errors and missing callback.
The existing Maxim fault and I2C tests still pass. Real workqueues, sysfs,
regmap and hardware timing are outside these host fixtures.

```sh
python3 tests/tcpci-init.py /path/to/linux --maxim
python3 tests/tcpci-init.py /path/to/linux --register
python3 tests/tcpm-init.py /path/to/linux
python3 tests/tcpm-init.py /path/to/linux --no-init
```

All Shiba clients remain disabled. No phone command, Android boot image/session or
boot belongs to stage18. Before binding: contaminant errno propagation,
MAX77759 register/regulator/reset parity, TX32 and gpa8-3 ALERT wire proof.
Then eUSB repeater, PHY and DWC3 toward Mobile NixOS stage1/RNDIS.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-tcpc-init-contract-18/.

## Native verification, 2026-10-24

Kernel `d3e6492cc37aeff3900c0194f2bc33163c9ec3dc`, standalone code pin `600ff8a817bbfe7069ac7fdfca8873a543ac4678`,
fleet `29b48b8e0b2ae884587b433ea2ce7bae96e22764`. Both evaluate to `/nix/store/pq3hrzbzabb1nmflb73cz7z25j9i9mz2-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Release `7.3.0-rc7-shiba-tcpc2`; Image 6993928 bytes,
SHA256 `4aab4118f93af202f89cf06957a8c915fb8e855a7abf22a8b4053d10e365a91c`. Nine strict AArch64 objects pass
`KCFLAGS=-Werror` (150.409s); full Image passes (482.578s).
All87 explicit requests survive; strict/full/embedded configs agree. Builds
run natively on pyrocene with `/var/cache/ccache`, explicit builder and local
jobs0. No new Android boot image/session or boot was created. TCPC remains unbound.

Independent source checks add16 adjacent registration-failure cases and56
parent/final generic-vendor register-trace comparisons under ASan/UBSan.
Strict checkpatch is0 errors/0 warnings/0 checks. The rate-limiter boundary
is modeled as a reporting attempt; the fixture does not test Linux's rate
limiter, real workqueues, concurrent sysfs or hardware reset recovery.

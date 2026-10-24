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

All Shiba clients remain disabled. No phone command, RAM image/session or
boot belongs to stage18. Before binding: contaminant errno propagation,
MAX77759 register/regulator/reset parity, TX32 and gpa8-3 ALERT wire proof.
Then eUSB repeater, PHY and DWC3 toward Mobile NixOS stage1/RNDIS.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-tcpc-init-contract-18/.

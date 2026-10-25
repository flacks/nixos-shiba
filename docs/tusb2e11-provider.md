# TUSB2E11 generic-PHY provider

Source stage24 adds a per-device I2C/generic-PHY driver for TI TUSB2E11
B0/B1 revisions (02/03). `CONFIG_PHY_TUSB2E11` is default off. It matches
only `ti,tusb2e11`; no Shiba client, board binding, production source pin
or boot configuration changes. This prepares the repeater owner needed
before Zuma eUSB2/DWC3 and USB2 peripheral networking.
Kernel source: `f5da9c0e55c812440ea00337b25edb723c4829aa`.

The provider uses `phy_init()`/`phy_exit()`, matching the existing SNPS
consumer interface. Probe acquires resources without enabling rails,
changing reset direction, or accessing I2C. Both supply phandles must exist;
missing board rails cannot quietly become dummy regulators. RESETB is
optional only for hardware where software does not control it. The
binding deliberately does not invent Shiba's rail or GPIO mapping.

Initialization owns supply references separately, asserts an owned reset
for at least 10 us while powered, and waits at least 3 ms after the later
of valid rails and reset deassertion before I2C. It checks revision before
requesting port enable. An uncached 8-bit regmap permits reads only at
revision B0 and GLOBAL_CONFIG B2, and writes only at B2. Writes preserve
GPIO2 bits4/3, clear reserved bits, never replay reset bit7, and verify all
writable fields. Observing reset returns `-EBUSY` without a register write.
There is no tuning, UART policy, role forcing, IRQ handler or debugfs.

`DISABLE_P1` readback confirms a request, not link idle: the device may wait
for disconnect. The consumer must stop the USB link before exit. Failed
init performs its own cleanup because the generic-PHY core will not call
exit. A transport or reset failure retains known supply references and
enough state for retry, including writes that took effect despite an error.
Failed exit retains the core's `init_count`; the consumer must resolve that
exit before reuse. Another `phy_init()` could otherwise skip the callback.

Regulator errors have a stricter boundary. A failed enable acquires no
successful local reference, but upstream rollback may fail invisibly.
A failed disable can occur before **or after** the core consumes the local
reference. The driver unwinds known references where possible, marks power
ownership uncertain and returns `-EUCLEAN` on later attempts, avoiding an
automatic double-enable or double-disable. It does not claim the previous
operating state survives a failed exit. Such failures need external recovery.

Callbacks and removal share a private mutex. Manual bind/unbind attributes
are suppressed. Forced removal is best effort: a successfully asserted,
owned reset may substitute for failed I2C disable, but a failed reset cannot
justify releasing rails. Unresolved resources are reported. Devres still
releases the consumer on forced detach and the regulator core may warn;
ownership is not retained for recovery after driver destruction.

The actual-C harness executes the full provider and the exact kernel's
generic-PHY `phy_init()`/`phy_exit()` under UBSan. It covers all 256 initial
GLOBAL_CONFIG values, both supported revisions, optional reset, other
revision rejection, dependency failures, readiness ordering, reference
sharing, accepted-but-error I2C/GPIO writes, readback faults, partial cleanup,
failed-exit retries, early/late regulator errors and forced removal. Kernel
resource APIs and transport are modeled; this is not electrical validation.
All 1,330 cases pass. Independent review passes 432 more combined failure
cases (1,762 total) and rejects eight broken variants. Driver-only strict
checkpatch is clean; the combined binding/code commit has two nonblocking
patch-organization/help-length warnings.

```sh
python3 tests/tusb2e11-provider.py /path/to/linux
```

Native pyrocene compilation passes with `KCFLAGS=-Werror`, persistent
`/var/cache/ccache`, an explicit ARM builder and local jobs disabled. All 90
requested settings survive normalization. The returned built-in object is
a 10,192-byte AArch64 ELF, SHA256
`27aecd8e34861e3cba4d535e3226c180f713ad6c53ccc09fe773c419bb179c7e`.
The exact stored source matches the reviewed commit. Focused derivation:
`/nix/store/1if01ava9n8rkj7fn8ffyacf78nz1nxh-shiba-tusb2e11-provider-compile-review-7.3-rc7.drv`.
This qualifies the object only; it does not test module linking or a new Image.

Next binding gates: identify real Shiba 1.8/3.3 V supplies and RESETB policy;
replace the temporary revision client before binding address3e; implement
Zuma SNPS resource/clock/domain/BLKCON ownership; fix the consumer's ignored
repeater-exit errors and teardown ordering before activation. Then bring
up DWC3 in USB2 peripheral mode and qualify RNDIS. Generic tuning parity,
runtime PM and suspend remain later work. No new phone action occurred here.

References: pinned TI RevE datasheet table6.7 and table10-14; downstream
soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`references/downstream-eusb-repeater-android16.c` (SHA256 `6441bbba325b2fd7e5b4a7fbb992632da704a8d1af8c3f5c0c6ef818de7e728b`).
Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-tusb2e11-provider-24/`.

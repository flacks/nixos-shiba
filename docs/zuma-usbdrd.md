# Zuma USB DRD link path

Stage66 adds the generic Exynos2200-family Zuma USB DRD variant and qualifies
its lifecycle in source and a native build. It is the selected route for a
future bounded bootloader-handoff USB experiment. Board activation and Shiba
USB enumeration remain pending.

## Route and ownership

The generic link provider owns BLKCON at 0x11100000 and uses the secure PMU
0x3eb0 bit0 for isolation. A separate Synopsys eUSB2 provider owns 0x11110000;
DWC3 at 0x11210000 will consume UTMI index0 from the link provider. The public
[Husky reference](https://github.com/derekross/omarchy-mobile/blob/6362a695215989de316542c227c8b606a6fbf1ad/device/husky/BRINGUP-M1.md)
reports a working debug network through that layout while inheriting bootloader
power/clocks and repeater state. This is Pixel8Pro evidence, not Shiba proof.
A connected PC and fixed peripheral operation are experiment prerequisites;
the generic link's forced VBUS-valid bits do not establish TCPM/PD ownership.

Our existing phy-zuma-eusb2 and dwc3-zuma providers retain their real-domain,
clock, repeater and physical-VBUS/data-role contracts. They stay unchanged and
inactive. A candidate must choose one owner for each block. The public
Zuma-to-Exynos2200 eUSB fallback is deliberately omitted: its first compatible
would select our separate full-owner driver and conflict with that binding.
The experiment will use the existing samsung,exynos2200-eusb2-phy compatible.

The generic SNPS sequence is not identical to our vendor-derived minor0
sequence: reset-bit handling and settling delays differ, and the generic
48 MHz divider handling is outside this experiment. Use nominal 19.2 MHz only
for the initial path, distinguish stand-in metadata from measured rate, retain
inherited supplies/repeater state explicitly and qualify the actual Shiba
PHY/core reset and enumeration. This does not replace permanent supply,
clock, domain or Type-C drivers.

## Implemented behavior

Three GPL reference commits preserve their authors and signoffs:
Brett-Michael Green's Zuma variant `b641022d7e3b8d9245f0bfdf0a28253c2349123d`
and reset pulse `da56cbe9ff2fe18da6ce9ade0664795302d9fc0f`, and W4HO's child
initialization/exit fix `97b97fc58937e1c313fbb9f19b2c7a3953f27d17`.
The match-table context is adapted beside GS101 because this upstream has no
GS201 match; no GS201 code is imported. The control binding is based on the
control portion of Brett-Michael Green's `b4550c879ed2a03786e5f4cbd59eaec54e470751`.

The Exynos2200-family callbacks now check isolation errors before link MMIO or
child init, preserve the primary init error and report isolation-cleanup errors.
Successful SMC status is accepted without an independent isolation readback.
An error can follow an applied operation; there is no atomic rollback claim.
The calibration mux is replaced with the eUSB-only value rather than ORed onto
stale bits. Exit pulses link reset for 10 us and releases it, following the
reference's observed whole-phone rebind freeze fix on Husky.

Per-instance state records child ownership, completed link stop and readiness.
A failed exit retains the generic PHY reference; retry releases a successful
child only once and skips link MMIO after stop completes, including an isolation
error returned after its effect. A caller ignoring failed exit can cause generic
PHY to skip the next init; power-on then returns -EUCLEAN. This is a readiness
guard, not proof that hardware stopped or that forced devres destruction retains
recovery ownership. Generic-PHY core mutexes serialize these callbacks.

Exynos2200 and Zuma create/expose only their one configured UTMI instance.
Index1 is rejected instead of referencing a nonexistent PIPE configuration.
The zero-count legacy default keeps its two-PHY layout. Named single-region
probe maps only phy for this family; older multi-region paths still map PCS/PMA.
GS101 callbacks and the standalone secure PMU policy are unchanged.

## Verification and next step

The maintained UBSan fixture passes 95 cases using actual driver callbacks,
match/config data, translator and generic-PHY init/exit/power functions. It also
executes the actual probe resource branch and creation loop. Devres, MMIO,
clocks, regulators, PMU, runtime PM and locks are host models; the full probe and
physical bus/power are not executed. Named/unnamed resources, legacy creation,
reference cycles, register-field preservation, error-before/after-effect,
cleanup retry and ignored-error reuse are covered. Each corrected failure has
a compiled RED snapshot. The PMU 327,711 and SNPS clock-owner 19 checks still pass.

```sh
python3 tests/zuma-usbdrd.py /path/to/linux
```

Binding meta-schema and compiled original/Zuma/Exynos2200 examples pass,
including named single-region Zuma. Three invalid resource/clock/child
variants are rejected. Each imported commit and separate local code/binding
patch passes strict checkpatch. Independent source review passes the final
95-case fixture and checks the preserved full-owner and GS101 scope.

Native Pyrocene qualification passes for exact source `8a67380e326b03d838e5e5370c74ac17db4f79a6`:
all 81 requested settings, full Image/vmlinux, five AArch64 modules/MODPOST.
The generic DRD and SNPS eUSB2 objects compile with exact `-Werror` and the
verified persistent `/var/cache/ccache` compiler wrapper. Local jobs0; cache
hit counts unmeasured. Release `7.3.0-rc7-shiba-usbdrd1`. Image
7,262,216 bytes, SHA256 `9e3bda0bfc0464d1be8c7bacc572d13658ad27847fa5b4beed0e75ebcc524f48`.

Derivation: `/nix/store/7clrrb7sayvkxnhxq002q6jcm8b28bgh-shiba-zuma-usbdrd-normal-kernel-7.3-rc7.drv`.
`native-result.json` retains exact object/output/config/module identities.
Production kernel pin/config/lock/recipe/derivation remain unchanged.
No Android boot image, device boot, module load or hardware runtime occurs.

Next prepare a dedicated handoff USB candidate with the qualified watchdog
boundary, explicit DT adaptation, no storage or PMIC writes, and a RAM init that
reports UDC/gadget state. Validate its boot-image layout and ask for one
artifact-scoped temporary boot. Observe UART, USB enumeration and RNDIS traffic
before claiming a usable Mobile NixOS debug link. No phone command occurs here.

Kernel source: 8a67380e326b03d838e5e5370c74ac17db4f79a6.
Previous: [secure Zuma PMU](zuma-secure-pmu.md).
Private evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-zuma-usbdrd-66/`.

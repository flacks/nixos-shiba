# Zuma minor0 eUSB2 PHY

Stage25 implements a separate Zuma PHY provider at kernel source
`4c15bd7b354b589d6c116a8ce6a4d0b137e931b9`. It follows the pinned
Android16 minor0 register fields and timing without changing legacy SNPS
families. `CONFIG_PHY_ZUMA_EUSB2` defaults off and excludes system sleep.
Shiba board clients, production pins and the boot configuration stay at the
last hardware-qualified stage22 revision. No phone action occurred.

The provider owns exactly `0x11110000/0x200`. Probe rejects the old six-resource
stock layout, a wrong address/size, a missing domain and an absent repeater.
It acquires real `ref`/`bus` clocks and a PMU syscon, enables runtime PM before
creating its generic PHY, and retains a genpd usage reference while bound.
Platform core performs domain attachment; there is no second attachment.
The domain owns the internal PHY rails; the repeater owns its board supplies.

UTMI de-isolation is separate from domain power. Initialization, cleanup
and power-on check PMU `0x3eb0` bit0 through its syscon. The driver never
writes isolation or assumes that a powered domain establishes it. The domain
provider must preserve the checked inherited prerequisite while active.
This is a limited initial profile, not complete PM/isolation ownership.

Initialization exclusively holds a supported reference rate (19.2/20/24/26/48
MHz), enables clocks, validates isolation and initializes the required
repeater before touching PHY registers. It preserves unrelated fields and
minor0 PLL bias, uses the correct shifted reference divider, and checks masked
write readback. It waits 10 us after IDDQ release, 10 us after PHY reset release,
then 1000+28+2500 us before releasing UTMI reset. No board tuning parser,
combo-PHY, BLKCON or DWC3 register access is introduced.

Cleanup establishes disabled/reset/IDDQ state before repeater exit, then
releases clocks and rate protection. Failed initialization owns its unwind.
MMIO/readback, PMU or repeater-exit failures retain tracked dependencies
for retry while bound, preserving the primary error and preventing a second
repeater init reference. The reference rate remains protected until cleanup
succeeds. `power_on` rejects an unready provider and rechecks isolation.

This guard matters because DWC3 currently ignores PHY-exit errors. Generic
PHY keeps `init_count` after failed exit; a later init can skip the provider
callback. The provider becomes unready before cleanup, so a subsequent
power-on fails with `-EUCLEAN`. The consumer must still stop its link before
exit and resolve lifecycle errors. The guard does not repair DWC3 refcount
ownership or qualify reconnection, autosuspend or role switching.

Forced removal is best effort and logs failed cleanup. Manual bind/unbind
attributes are suppressed. Devres destroys the PHY and eventually drops the
bound PM reference even on failure; unresolved clock/repeater resources do
not constitute retained recovery ownership after destruction.

The actual-C harness executes the complete provider plus the exact kernel's
generic-PHY init/exit/power callbacks under UBSan. All 716 cases pass,
covering nonzero fields across all supported rates, exact delays, unsupported
rates with no PHY MMIO, modeled LIFO devres callbacks registered by the actual
driver, probe/PM/clock/PMU failures, write loss/bad readback, combined init/cleanup failures, failed exit
and attempted reuse, and forced removal. Kernel resource/transport boundaries
are modeled; this does not validate electrical timing or physical clock rates.

```sh
python3 tests/zuma-eusb2.py /path/to/linux
```

Independent review passes the final 716 cases and binding validation. Its
earlier 2,246-case stress run and eight rejected mutants bind the same final
driver bytes. Source review has no blocking findings.

Native pyrocene compilation passes with `KCFLAGS=-Werror`, persistent
`/var/cache/ccache`, an explicit ARM builder and local jobs disabled. All 93
requested settings survive normalization. The returned built-in object is
an 11,840-byte AArch64 ELF, SHA256
`f0510abcec88b31825de15e25b13ef47ee77549c63fd8e68247a93a4f95cd631`.
The exact stored source matches the reviewed commit. Focused derivation:
`/nix/store/5g159wbajim7ffm7vk59f5s7wxigynfj-shiba-zuma-eusb2-compile-review-7.3-rc7.drv`.
This qualifies the object only, with no module-link or new Image claim.

Next: explicit BLKCON glue at `0x11100000/0x200` and DWC3 ownership at
`0x11210000/0x10000`. The glue needs a physical VBUS/data-role contract and
USB2-only pipe-clock/calibration routing, with cleanup before releasing its
own dependencies. Synchronous DWC3 core glue APIs are available; populating
a child alone does not prove core binding. Preserve separate resource owners.
Real Shiba repeater rails/RESETB, selected CCF paths and genpd ownership still
gate binding, along with removal of the temporary address3e diagnostic.
Then qualify USB2 peripheral/RNDIS, DMA/IOMMU/security and later PM/tuning.

Source references: pinned soc/gs `057ab18a9cc0e318538b419eafc565a7fbe1d320`,
`references/downstream-phy-exynos-eusb-android16.c` and register headers.
Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-zuma-eusb2-25/`.

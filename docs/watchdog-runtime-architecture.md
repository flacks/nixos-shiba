# Moving Shiba from bounded feeding to a normal watchdog

In the inspected baseline, enabling `WATCHDOG` alone disables the USB and guarded UFS
profiles. A four-case Kconfig probe reproduces this using the actual watchdog,
USB and storage definitions with external prerequisites from the native stage75
config. Replacing the ten-minute feeder needs coordinated configuration, DT,
clock, PMU and watchdog ownership work. Extending its timer is not that replacement.

This map inspects linux-shiba `b0238a7831817b57882ff2f79b6ca00ec01fbf58` and
nixos-shiba `2d9e9bb2123ae9b145ef99a0785d5e7d47b0d163`. It changes no runtime
source or stage75 binding. Subsequent stage76 diagnosed the root-compatible
list gate and stage77 passed the normal bounded write/flush/read/restore plus
RNDIS/SSH test, with GrapheneOS B recovery verified. All those approvals and
preparers are consumed. The new [watchdog-core source slice](watchdog-core.md)
is implemented in feature worktrees and passes focused host checks; native
build, PID1 integration and hardware acceptance remain pending.

## Current owners and boundaries

```text
ABL inherited CL0 state
  -> shiba-boot-wdt-handoff device_initcall
  -> exact-state/count checks -> WTCNT reload every 5 seconds
  -> verified-feed publication -> boot IPC diagnostic cutoff consumers
  -> stop feeding/unmap at configured 60..600 second cutoff
```

`drivers/soc/samsung/shiba-boot-wdt-handoff.c` owns the CL0 MMIO region at
0x10060000/0x100. It checks control0x1af39, reload0xffaf, window0x8000 and a
decreasing positive count, writes only WTCNT, checks readback, then publishes
`shiba_boot_wdt_deadline_ns()`. The header explicitly defines that value as a
software stop-feeding cutoff, not hardware expiry. Unexpected state/readback
withdraws publication and retires the worker. There is no watchdog class device.

The current source predicate passes45 host cases; the actual worker passes6
modeled-MMIO/time/IRQ cases at600seconds, including no late write. These are
manually invoked maintained tests, not watchdog framework or hardware proof.
The historical probe06 demonstrated12 reloads and60second cutoff; later storage
images compile the600second profile. Neither establishes indefinite ownership.

`drivers/soc/samsung/Kconfig` requires `!WATCHDOG` for the bounded bridge.
`SHIBA_USB_HANDOFF` requires that bridge, and `SHIBA_UFS_TEST_SUPPORTED` requires
both. With `WATCHDOG=y`, both RO and normal-block policy requests resolve off.
The native config verifier should catch those lost requests; bypassing it would
lose the topology/data-guard configuration. The existing storage-only103case
test models the bridge as an external prerequisite; the new combined probe
includes its real `!WATCHDOG` dependency and the real USB definition.

`shiba-mailbox-handoff.c`, `shiba-pmic-id.c` and `clk-shiba-apm-boot.c`
capture the published cutoff and
require it to remain nonzero/unchanged, with a five-second margin and their own
transaction deadline. A normal-watchdog migration must preserve or deliberately
replace this boot diagnostic contract. Do not reinterpret its return value as
time left or manufacture a distant timestamp after ownership changes. Current
USB/storage profiles exclude those diagnostic producers, but other configurations
still reference the API.

## Saved topology and the normal driver

All four saved stock DTBs have identical watchdog metadata. This is saved-image
metadata, not a fresh live-DT or measured clock observation; ABL changes some DT
properties, including the root compatibility used by the Shiba guards.

| Property | CL0 | CL1 |
| --- | --- | --- |
| Node | `/watchdog_cl0@10060000` | `/watchdog_cl1@10070000` |
| Compatible | `google,zuma-cl0-wdt` | `google,zuma-cl1-wdt` |
| Region | 0x10060000/0x100 | 0x10070000/0x100 |
| Interrupt cells | 0,767,4,0 | 0,768,4,0 |
| Vendor index | 0 | 1 |
| Clock names/order | rate_watchdog,gate_watchdog | rate_watchdog,gate_watchdog |
| Provider arguments | 1,1253 | 1,1254 |
| timeout-sec | 30 | 30 |
| Vendor extra | enable-cl0-fiq | use_multistage_wdt |

Both clocks reference `/clock-controller@26040000`, compatible
`samsung,zuma-clock`, one clock argument. When enabled, the inspected
`clk-shiba-peric1.c` driver binds that node as `shiba-peric1-inherited` but serves
only USI11 IDs0x585/0x57c. The actual lookup rejects watchdog IDs1/1253/1254 with
ENOENT; seven host UBSan controls cover those rejections, both existing clocks
and malformed argument counts. The qualified75/77profile has this partial
provider disabled. Its TOP MMIO claim and OF provider must be
coordinated when extending clock support; a second driver/provider cannot simply
claim the same node. Existing APM/HSI0 bridges also cover specific consumers,
rather than implementing the complete stock CAL clock provider. The saved
DTBs do not publish its rate as a fixed `clock-frequency`. The probe05 two-sample
counter estimate is explicitly conditional; do not use it as a qualified source
frequency or advertise a timeout from it.

Mainline `drivers/watchdog/s3c2410_wdt.c` and `samsung-wdt.yaml` currently support
`google,gs101-wdt`, not these Zuma compatibles. They use
`samsung,cluster-index` and the names `watchdog` (bus) and `watchdog_src` (rate).
A stock-tree adapter must translate the index and **transpose the clock tuples**
as well as names; simply renaming the two vendor names reverses bus and source.
Clock ownership/rate, interrupt routing, non-windowed operation and the vendor
FIQ/multistage properties need explicit treatment rather than a compatible alias.
In probe05 CL1's enable bit was set but its count did not move; it is not proven
to be an independently running second watchdog.

The upstream probe also reprograms the heartbeat and, by default, stops a timer
left running by firmware. With `tmr_atboot` it starts one instead. It does not
preserve the inherited boot state merely by binding. Its MMIO claim would
conflict with the current bridge until the latter has synchronously retired.

## Reusable secure PMU support and the Zuma delta

The existing `gs101-pmu.c:zuma_pmu_data` already exposes the four correct watchdog
PMU registers through the restricted secure regmap, plus read-only reset status.
`zuma_pmu_update_bits()` enforces the table before the accelerated Tensor update.
This work needs a Zuma watchdog variant and ordering, not a new PMU SMC ABI or a
raw-MMIO fallback. The USB adapter already replaces stock PMU compatibility with
`google,zuma-pmu` without `syscon`; retain that secure provider boundary.
`exynos_get_pmu_regmap_by_phandle()` provides provider-aware deferred lookup and
is a candidate seam for the new variant; the watchdog currently uses generic
`syscon_regmap_lookup_by_phandle()`.

The pinned downstream driver at Google soc/gs commit
`057ab18a9cc0e318538b419eafc565a7fbe1d320` defines:

| PMU field | Zuma CL0 | Zuma CL1 | Existing GS101 difference |
| --- | --- | --- | --- |
| Counter enable register | 0x1220 | 0x1520 | GS101 CL1 uses0x1420 |
| Counter enable bit | 4 | 4 | GS101 uses8/7 |
| Reset routing register | 0x1244 | 0x1544 | GS101 CL1 uses0x1444 |
| Reset routing bit | 2 | 2 | Same bit; enabled polarity must remain correct |
| Reset status | 0x3b44,bit0 | 0x3b44,bit1 | Reset status is read-only |

The secure regmap's register allowlist does not make a wrong bit mask safe.
Reusing GS101 variant data would touch the wrong counter bit and CL1 offsets.
The downstream window-enable bit is WTCON bit20; current mainline code has no
corresponding window handling. Its normal start/timeout path must not assume
that an arbitrary inherited window setting is off.

## Ownership and first implementation boundaries

The normal path should use the Linux watchdog core and its standard device ABI,
with an explicit boot-to-userspace contract. The core can feed a driver that
reports `WDOG_HW_RUNNING` before userspace opens it, under
`WATCHDOG_HANDLE_BOOT_ENABLED` and `watchdog.open_timeout`. `WATCHDOG_OPEN_TIMEOUT=0`
means no open deadline; it does not diagnose a stuck stage1. Once userspace owns
the device, keepalive/timeout policy belongs to that owner. Reuse normal NixOS
watchdog integration for stage2; a second forever-feeding shell daemon would
leave ownership ambiguous across unlock/switch-root.

The narrow first RED is a combined Kconfig contract: request normal watchdog
support together with the qualified USB and guarded UFS profile and require all
three to remain enabled; retain the existing legacy configuration and exclusion
tests. Current source fails the new coexistence case, as the saved four-case
probe demonstrates. A common explicit ownership selector must retain the old
diagnostic's bounded semantics and default-off behavior.

The driver slice then needs actual-C controls for Zuma CL0/CL1 selection, exact
PMU offsets/masks, secure-provider defer/errors, correct clock roles, window
state and failure ordering. Prove one MMIO/feed owner, no registration gap or
unverified start/stop and no stale readiness publication. Keep CL1/multistage
activation separate until its actual role is established. Compile/link affected
ARM objects natively with persistent ccache before proposing an image.

Target acceptance must cross the old600second software boundary with continuing
counter/owner evidence and live RNDIS/SSH, then demonstrate the intended standard
userspace handoff. Opening a class device or a short SSH session is insufficient.
Controlled watchdog expiry/recovery, suspend and any new control/PMU writes each
need a concrete candidate and their appropriate physical test scope. None is
authorized by stage75's prefix-write approval request.

Artifacts and reproducible read-only probes:

```text
~/Sources/linux/pixel8-shiba/artifacts/watchdog-runtime-architecture/
  source-identities.json
  decode-stock-watchdogs.py -> stock-watchdog-topology.json
  probe-policy-dependencies.py -> policy-dependencies.json
  clock-provider-lookup.c -> clock-provider-lookup.json
```

The Kconfig probe uses the pinned x86 Python/kconfiglib environment and models
only external prerequisites from the native config. It is not a full native
normal-watchdog build. No kernel/runtime implementation, phone/serial/network
action or stage75 artifact change was made by this mapping.

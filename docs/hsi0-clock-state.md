# HSI0 clock state before USB2 PHY support

Stage22 adds a default-off observation of the inherited HSI0 clock tree. The
stage21 repeater read remains unchanged: that qualified one address/register/
length, but established neither the USB clock owners nor a working PHY.

The pinned Android16 CAL tables distinguish these paths:

| Consumer | Physical parent/control |
| --- | --- |
| eUSB PHY reference and suspend | `MUX_CLK_HSI0_USB20_REF` |
| Physical USB link, SUBCTL and eUSB control | `MUX_CLK_HSI0_NOC` |
| eUSB APB, PHY APB and reset synchronizer | `DIV_CLK_HSI0_EUSB`, from the NOC mux |
| Vendor `GATE_USB32DRD_LINK` CCF abstraction | LINK Q-channel, with `MUX_HSI0_USB32DRD` parent |

The last row is not the physical link gate's parent. Capture both chains before
assigning clocks to a Zuma PHY variant. The snapshot includes TOP SHARED1 PLL
and the HSI0 ALT gate because the NOC mux also has those branches. It reports
raw state, without inventing clock rates or aliases for Exynos2200's names.

After the existing PERIC1 provider passes its clock self-check, it passes its
owned CMU_TOP mapping to the diagnostic. The helper reserves and maps only
CMU_HSI0 (`0x11000000/0x8000`); it never reclaims or unmaps the TOP resource.
The exact stock DT gates check CMU_TOP, PMU and HSI0 domain resources and
`cmu_id`. PMU syscon creation is allowed only with the stock width/endianness
and no clocks, resets or hardware locks, since generic syscon lookup can
otherwise acquire those resources and change state.

Each of two samples reads PMU configuration `0x2a80`, status `0x2a84` and UTMI
isolation `0x3eb0` before and after 52 allowlisted CMU registers. Configuration
and status bit0 must be set before any CMU read. A read error, powered-off
domain or changed PMU tuple stops qualification. The tuple is an observation,
not an atomic domain hold against firmware. Samples are 100 ms apart. A failed
observation leaves the qualified USI11 clock provider available. The helper
remains callable after init because platform probes may be retried later.

No PMU/CMU write, clock registration, supply/reset operation, PHY/DWC3 access
or new peripheral operation is introduced. All stock clients remain disabled;
this is a temporary bring-up diagnostic, not a complete clock or PHY driver.

The fixture independently extracts 52 offsets from Google's soc/gs
`057ab18a9cc0e318538b419eafc565a7fbe1d320` CAL tables. Actual diagnostic C runs
against modeled DT/resources/MMIO/syscon: 59 cases cover exact allowlisted
reads, borrowed-resource lifetime, malformed topology, syscon side-effect
properties, power-off, PMU read failures and before/after state changes.
No write API is declared in the harness. Existing PERIC1 decoder/callback and
repeater host checks also pass. These models do not prove wire timing or
firmware power stability.

```sh
python3 tests/hsi0-clock-snapshot.py /path/to/linux
```

The native build and RAM capture below qualify this observation. Next: use
the selected HSI0 paths to ground the minimal USB2 clock/PHY provider, then
DWC3/RNDIS. See [usb2-phy-owners.md](usb2-phy-owners.md).

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi0-state-22/`.

## Native build

Kernel `d9f87efe33507dbcce01f3eef92ab1b3c99f4173` builds as `7.3.0-rc7-shiba-hsi0state1` on native
AArch64 pyrocene with persistent `/var/cache/ccache` and local jobs disabled.
Ten focused objects pass warnings-as-errors; the full Image passes as well.
All 87 requested settings survive normalization, and strict/full/embedded
configurations agree. The Image is 6993928 bytes, SHA256
`b9cbc966d147ac0dda1a59f3039e4f79e51391cf50884f7e81b71fd5b18cd1ce`.

Standalone `4cdc4f653344500b40cf21a5f2d1b742e0fd5d3e` and fleet `41a4c04eac2bc732762df57c1990b956d1367c90` evaluate the same kernel:
`/nix/store/xnhzp9gp4jdmwrj6p6ll2pdl8ra76jmq-pixel8-kernel-bootstrap-7.3-rc7.drv`. TCPC/repeater drivers remain unbound. Native compilation verifies
the implementation/build boundary; runtime observation is recorded separately.

## RAM qualification

One temporary boot of image `ce02f245258deee4eeada9c32bf180f1971c2c8486aea550285e111abe4f6eb0` (5734400
bytes) reached init and passed the retained inventory/repeater checks at
`2026-10-25T03:15:28.248671+00:00`. Both samples contain all 52 allowlisted CMU registers and
match exactly. The four PMU tuples agree: configuration/status/UTMI `1/1/3`.
HSI0 bit0 remained on through both before/after observations; UTMI bit0 was
set, matching downstream's de-isolated state. This is a bounded observation,
not a power-domain hold or a measurement of delivered clock edges.

The physical link/SUBCTL/eUSB control path selects HSI0_NOC -> ALT_USER ->
CLK_HSI0_ALT. The eUSB APB path uses its EUSB divider field1. PHY reference
and suspend select DIV_HSI0_USB (divider field31) from PLL_USB, whose captured
fields are enabled/stable, P4/M200/S1/F0. The vendor QCH clock parent also
selects that USB divider; it remains distinct from the physical link path.
All captured physical USB2 gates have CG_VAL1. The five captured QCH words
are `2` (ENABLE0/CLOCK_REQ1/IGNORE_FORCE_PM_EN0). No numeric clock rate is
claimed; the ALT fixed-rate model and global CAL input alone are insufficient
to establish actual source frequencies. Full raw values and named fields are
in artifact `clock-fields.json`/`clock-fields.md`.

The retained regmap/I2C-core read returned repeater revision03/RX1 with
result/reset0, one TX and one RX IRQ, stable IRQ accounting and temporary
client removal. The existing pinctrl56-bank, clock-provider, watchdog and init
checks pass. The frozen 54102-byte UART window has SHA256
`011a76e2a5419933204ce3e74bc7f559a325914c54b3a695c7069a87103510f5`. The collector closed at
16.719 host seconds, with no captured panic/reset,
serial TX or collector errors. Runtime independent review reports no findings.

The capture classifier was tested against malformed/partial records and stale
pre-banner evidence. HSI0 and inherited results are scoped to the same complete
target release banner, so an old observation cannot qualify a later boot.
Host models and native compilation remain separate from this hardware result.

## Return to GrapheneOS

The one ADB entry timed out, then fresh read-only checks proved the expected
Fastboot cohort and live APC UART. It was not retried. The single RAM boot
returned zero. UART closed before the disconnect cue. Recovery used the
owner-assisted off-jig physical Fastboot/Start protocol; exact detach timing
and the intervening restart sequence were not observed. Automatic return is
not qualified.

ADB verified GrapheneOS `2026102101`
on slot B, boot complete, at `2026-10-25T03:29:04.036127+00:00`, with unchanged bootloader and
radio. Boot reasons: `reboot` /
`reboot,userrequested`. The session and entry/boot attempts
are consumed. No partition, slot, firmware, eUICC or calibration write was issued.

ADB verification was delayed by missing target enumeration. The owner reported
a stale host ADB server and restarted it; the expected Pixel endpoint was then
available for this exact verification. Missing ADB alone did not establish an
Android boot failure. The agent issued no server restart or additional reboot.

No repeater configuration, PHY initialization, DWC3, USB gadget or RNDIS is
qualified by this observation. Follow the selected paths and real power/reset
owners through the next USB2 implementation rather than inventing Exynos2200
clock aliases or dummy supplies.

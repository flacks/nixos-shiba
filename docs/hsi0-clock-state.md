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

Source and host preparation are recorded here; native compilation and a fresh
RAM capture remain separate. Stage21 is still the last hardware qualification,
with GrapheneOS2026102101/B return verified. Next: use actual HSI0 state to
ground the minimal USB2 clock/PHY provider, then DWC3/RNDIS. See
[usb2-phy-owners.md](usb2-phy-owners.md).

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi0-state-22/`.

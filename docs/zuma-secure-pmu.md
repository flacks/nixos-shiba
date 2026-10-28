# Zuma secure PMU and the initial USB path

Stage65 adds the secure PMU match and restricted register map needed for USB PHY
isolation. It also fixes an accelerated regmap UPDATE path that bypasses the
write table. The provider is source-only: no board node is enabled, no Android
boot image is produced and no phone operation occurs here.

## Reference and scope

The [Omarchy Mobile Husky bring-up](https://github.com/derekross/omarchy-mobile/blob/6362a695215989de316542c227c8b606a6fbf1ad/device/husky/BRINGUP-M1.md)
reports USB NCM/ACM and SSH through the eUSB2 PHY while retaining bootloader HSI0
power/clocks and repeater rails/state. That offers a shorter first-debug-link
experiment than completing ACPM ownership first. This is the author's Pixel 8
Pro evidence; our Pixel 8 has not qualified that path. Their fixed 19.2 MHz
clock and dummy supplies do not establish real clock or regulator parity.

Three GPL kernel commits by Brett-Michael Green are imported with authorship
and original signoffs preserved: binding `740c46cd5a425a20dda14a170ee58931d4d7ffc5`,
secure match `4fd842bead2d7dfc71e5fbd9a3fcb010ba8d28c1`, and restricted map
[`18b508005dc9d9f0b611e76febdc36f3dce2d316`](https://github.com/derekross/linux-omarchy-mobile/commit/18b508005dc9d9f0b611e76febdc36f3dce2d316).
The match-table hunk is adapted beside GS101 because our upstream lacks the
reference's GS201 match. No GS201 support or Zuma CPU hotplug/idle hooks are
imported. GS101 behavior stays unchanged.

## Access contract

Nine offsets can be read. Seven permit writes and masked updates; other offsets
and public SET/CLR alias addresses are denied. Reset and HSI0 status stay
read-only:

| Offset | Purpose | Access |
| --- | --- | --- |
| 0x0810 | SYSIP_DAT0 reboot mode | read/write/update |
| 0x1220, 0x1244 | cluster 0 watchdog control | read/write/update |
| 0x1520, 0x1544 | cluster 1 watchdog control | read/write/update |
| 0x3b44 | reset status | read |
| 0x2a84 | HSI0 power status | read |
| 0x3eb0 | USB2 PHY isolation | read/write/update |
| 0x3ec0 | UFS PHY isolation | read/write/update |

The reference write table rejects ordinary writes to status registers. Actual
regmap core dispatch nevertheless calls an accelerated UPDATE callback for a
readable volatile register without checking writability. The imported provider's
HSI0 status UPDATE therefore reaches one modeled SMC and reports success.
An optional per-SoC callback now checks the same allow/deny ranges and word
alignment before calling the existing Tensor helper. Direct callback denial is
-EACCES; the normal core may reject an unreadable offset first with -EIO.

The helper uses SMC 0x82000504: SYSIP_DAT0 uses one RMW call, while the other
permitted updates use per-bit SET/CLR aliases. Multiple changed bits are separate
calls. A later failure can leave an applied prefix; an error may also follow an
applied failing call. There is no transaction-wide atomicity or rollback claim.
Register-level access is not authority to change arbitrary fields on the phone.

## Verification

The actual-C fixture extracts the PMU match table, probe, access tables, secure
helpers and regmap UPDATE dispatch. Baseline missing-match and imported read-only
UPDATE failures are reproduced before correction. The final UBSan fixture passes
327,711 cases: probe/callback wiring, all offsets across and just beyond the
64 KiB map, status/alias/unaligned denial, SMC arguments, masks/values, high bit,
cache-only and errors before/after effects. MMIO, devres, CPU setup and EL3 are
host models. Normal read/write entry boundaries are modeled; UPDATE dispatch is
actual core C. This does not execute EL3 or measure hardware power.

```sh
python3 tests/zuma-pmu.py /path/to/linux
```

Binding meta-schema validation, the original extracted/compiled example, Zuma
and GS101 positive examples, and two negative interrupt-syscon cases pass.
Each imported commit and the separate guard patch pass strict checkpatch.
Independent source review replays the full fixture plus 463 focused controls
and rejects two compiled guard-bypass mutations.

Native Pyrocene qualification passes for exact source `3144303f4f28cb81601411d3dc5e35738af2e9f4`:
all 80 requested settings, full Image/vmlinux, five AArch64 modules and MODPOST.
Both changed PMU objects compile with `-Werror`; their recorded commands use
the verified persistent `/var/cache/ccache` wrapper. Local jobs are disabled;
cache hit counts are not measured. Release: `7.3.0-rc7-shiba-secure-pmu1`.
Image: 7,262,216 bytes, SHA256
`67daedfe74908dfb06b5030349e33cee8af2781bfa62ee702b9919a05a524443`.

Derivation: `/nix/store/zfikb6ccm4dd3kn4d2snii70h2f9lry0-shiba-zuma-secure-pmu-normal-kernel-7.3-rc7.drv`.
Exact output/object/module/config identities are in `native-result.json`.
Production pin/config/lock/recipe and production derivation remain unchanged.
No Android boot image, device boot, module load or runtime qualification occurs.

## Next driver slice

Compare our existing eUSB2 PHY, HSI0 glue and DWC3 ownership paths against the
reference's Zuma USB DRD variant. In particular, check its link-reset exit fix:
leaving LINK_SW_RST asserted froze later DWC3 access during rebind. Also retain
the child-UTMI lifecycle fix: propagate phy_init errors and balance successful
initialization with phy_exit. Its reference validation is host/native only. Prepare a
bounded handoff experiment with explicit inherited clocks/rails, the secure PMU
and only the USB2 path needed for the debug link. Then qualify enumeration and
network traffic on Shiba before sustained drivers, suspend or persistent install.
The ACPM/regulator work remains useful for full ownership; the stage39 ALV/genpd
prototype requirement is not a universal prerequisite to initial USB.

Kernel source: 3144303f4f28cb81601411d3dc5e35738af2e9f4.
Previous: [mailbox receive IRQ locking](mailbox-irq-context.md).
Private evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-zuma-secure-pmu-65/`.

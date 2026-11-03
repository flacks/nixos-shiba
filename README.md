# Shiba Mobile NixOS

Pixel 8 / Zuma driver bring-up. Kernel source stays in private `jean/linux-shiba`;
this repo owns its Nix build, board integration and working notes. The parallel
OnePlus 8 port stays in `nixos-instantnoodle`.

[Stage77](docs/watchdog-runtime-architecture.md) qualifies the bounded normal
64 KiB UFS write/flush/read/restore, with the full boot_a hash restored.
[Stage79](docs/watchdog-stage79.md) passes sustained RNDIS/SSH/PTY and read-only
UFS inventory/reads, with GrapheneOS B return verified. Its counter/reset
behavior remains unresolved. Encrypted Mobile NixOS is the next objective.

The separate [RAM crypto kernel profile](docs/crypto-ram-kernel.md) adds loop,
dm-crypt and ext4 while keeping physical UFS read-only. The
[compact userspace](docs/crypto-userspace.md) fits the existing ramdisk window.
Stage82's fixture qualifies mapped encrypted I/O and encrypted bytes surviving a
kernel reset, followed by original restoration and GrapheneOS B return; actual
cold filesystem reopen remains stage83's pending trial. The
[headless LUKS source](docs/headless-luks.md) and
[watchdog owner/activation bridge](docs/mobile-watchdog.md) now have host/native
qualification. Full configured Mobile boot, positive unlock and hardware
watchdog transfer remain to prove. Earlier driver entries below are historical
checkpoints.

The [encrypted RAM-root delivery layer](docs/mobile-ram-root.md) now has host,
module and native ARM/BusyBox checks. Full-system kernel support and measured
initrd/root/RAM geometry are the next prerequisites for a Mobile boot.
The separate [system kernel profile](docs/mobile-system-kernel.md) supplies the
configured boot-ID, IPv6 firewall, namespace and xz requirements; native Image
and full-boot qualification remain open.

Recovery captures now keep the USB-Cereal attached. The owner corrected the
earlier unplug requirement: several reboots before GrapheneOS returns are
expected regardless of jig presence. Historical detach instructions describe
the procedure used, not a prerequisite for recovery. Capture the intervening
boots on future trials; see [docs/acpm-inventory.md](docs/acpm-inventory.md).

The hardware-qualified baseline boots a RAM initramfs, registers all 13 Zuma
pinctrl controllers / 56 GPIO banks, and supplies both inherited USI11 clocks.
Probe10 captured two identical 14-register HSI2C11/USI-v2 snapshots.

Probe11 qualifies USI11/I²C controller initialization: one empty adapter,
eleven expected readbacks, preserved USI OPTION and two quiet IRQ samples
across nine CPUs. Six stock clients remain disabled and both transfer callbacks
reject every request. Seven other I²C controllers remain blocked at clock lookup.
Probe12 qualifies one combined TCPC PID read at0x25/0x02, returning0x59.
Its return required owner-assisted Fastboot Start with the jig detached;
automatic return is unqualified. Probe13 now qualifies one two-byte BCD_DEV
read at0x04, returning0x0002 with successful phases/reset and stable IRQ totals.
ADB verifies its owner-assisted return to GrapheneOS2026102101/B, with unchanged
firmware and latest watchdog reset; the off-UART sequence was not observed.
See `docs/hsi2c11-revision-read.md`. Probe14 now replays that exact transaction
through the extracted message engine, with matching revision, IRQ and reset
results. Other supported message shapes have host-model coverage only;
public callbacks and clients remain gated. See
`docs/hsi2c11-bounded-transfers.md`. Its owner-assisted GrapheneOS B return is
verified; latest kernel_panic,bug is outside the captured window and unattributed.
Streamed TX32 has host coverage; larger writes remain unqualified on hardware.
Native strict/full kernel checks pass. See `docs/hsi2c11-streamed-tx.md`.
Probe16 qualifies one revision04/RX2 read through generic regmap, I2C core and
the normal callback: revision0002, reset0, stable IRQ accounting and temporary
client cleanup. Independent runtime review passes. Other transfer shapes and
streamed TX32 still need wire proof. ADB verifies the return to GrapheneOS2026102101/B with unchanged firmware. See
`docs/hsi2c11-regmap.md`. TCPC clients remain disabled.
TCPC initialization errors and ALERT bounds now have host regression coverage
and passing native strict/full builds;
see `docs/tcpc-init-alert.md`. This is source qualification with the driver
unbound. The vendor/TCPM init contract now has explicit completion/error handling
with passing host/native checks;
see `docs/tcpc-init-contract.md`. Contaminant errors now preserve the prior
classification and reach callers; serialized best-effort field recovery has
passing host/native checks. See `docs/tcpc-contaminant-errors.md`. The MAX77759
register profile now has specific match data, host fault/field coverage and
passing native strict/full builds;
see `docs/max77759-init-profile.md`. Shiba clients remain disabled.
Probe21 qualifies a read-only repeater revision read (03/RX1, clean reset
and stable IRQ accounting) with verified GrapheneOS B recovery; see
`docs/repeater-revision.md`. USB2 board owners and repeater/PHY/DWC3 integration
remain next toward RNDIS; see `docs/usb2-phy-owners.md`.
Probe22 qualifies two identical 52-register HSI0/TOP clock snapshots with
stable PMU1/1/3 and verified GrapheneOS B return. The physical link selects
the ALT path; PHY reference uses PLL_USB/divider. See `docs/hsi0-clock-state.md`.
Source stage27 adds the default-off Zuma USB2 BLKCON/DWC3 glue and independent
VBUS/data-grant gating; see [docs/zuma-usb2-glue.md](docs/zuma-usb2-glue.md).
Source stage28 adds retained HSI0 USB2 clocks with real input/domain holds;
see [docs/hsi0-usb2-clocks.md](docs/hsi0-usb2-clocks.md). Upstream clocks,
genpd/PMIC and repeater supply/reset wiring still block board activation.
Source stage29 hardens ACPM request/ring bounds before Zuma transport
activation; see [docs/acpm-transfer-bounds.md](docs/acpm-transfer-bounds.md).
Source stage30 bounds ACPM SRAM discovery and orders mailbox cleanup before
buffers; see [docs/acpm-sram-bounds.md](docs/acpm-sram-bounds.md).
Source stage31 adds per-profile RX spacing while preserving GS101; see
[docs/acpm-queue-headroom.md](docs/acpm-queue-headroom.md).
Stage32 adds a bounded resident descriptor observer for the Zuma ACPM profile;
see [docs/acpm-descriptors.md](docs/acpm-descriptors.md). Its RAM trial captured
16 stable descriptors; full acceptance failed on missing init output.
Protocol/mailbox support stays disabled.
Stage33 restores the qualified kmsg init sink on the same kernel;
see [docs/acpm-init.md](docs/acpm-init.md). Its RAM capture passes init,
heartbeat, watchdog and descriptor gates. GrapheneOS B return is verified;
the later kernel_panic reset reason remains unattributed. Owner reports
2–3 more reboots after watchdog reset before GrapheneOS returns.
Source stage34 prepares explicit ACPM queue admission and child policy;
see [docs/acpm-channel-policy.md](docs/acpm-channel-policy.md).
No Zuma protocol compatible is selected; mailbox provider ownership still
precedes transport activation.
Source stage35 adds inactive mailbox TX/IRQ-mask policy plumbing; see
[docs/mailbox-polling-policy.md](docs/mailbox-polling-policy.md). Actual core
replay found retained/retried provider errors and an ACPM message-lifetime
hazard; resolve that contract before restricted-profile activation.
Source stage36 resolves that source-level message/error-lifetime contract; see
[docs/acpm-mailbox-lifetime.md](docs/acpm-mailbox-lifetime.md). Real mailbox
clock, power and IRQ ownership still precede compatible activation.
Source stage37 adds a default-off CMU_APM configuration observer and records
the real mailbox clock/power/IRQ ownership boundary; see
[docs/apm-clock-observation.md](docs/apm-clock-observation.md). Stage 38 captured
two equal seven-register APM samples with init/heartbeat/watchdog feed and verified
GrapheneOS B return. Stage 39 adds a default-off retained mailbox PCLK provider
requiring real independent input/domain owners; see
[docs/apm-mailbox-clock.md](docs/apm-mailbox-clock.md). Firmware and receive IRQ/
mask ownership still precede activation.
USB2 enumeration/RNDIS remain pending.
Mobile NixOS stage 1 remains pending; no full NixOS configuration is
exported yet. See `docs/hsi2c11.md`.

During the trial, GrapheneOS completed its staged OTA from 2026101601/A to
2026102101/B. Signed DT payloads, bootloader and modem images match between
those releases. B is marked successful, snapshot status none; A is marked
unbootable after merge. Persistent Linux coexistence still needs an OTA-aware
design.

- `pkgs/kernel/`: minimal kernel build/configuration.
- `nix/`: native ARM persistent ccache profile.
- `docs/bringup.md`: driver state and next experiments.

Evaluate `.#packages.aarch64-linux.kernel-config.drvPath`, then `kernel.drvPath`.
Check native aarch64, `ccache-links-wrapper` and `/var/cache/ccache`. Build with
explicit pyrocene/ideal specifications and `--max-jobs 0`.

Raw captures, firmware and per-trial device/recovery records stay outside Git
under `~/Sources/linux/pixel8-shiba/`.

Stage48 maps four reference ACPM notification consumers and leaves IDs3/5/6
unresolved. The offline mapper and extracted vendor-C checks distinguish
zero-length notifications from sequence queues. See
[docs/acpm-async-map.md](docs/acpm-async-map.md). The kernel/profile stays unchanged
and inactive; this stage performs no phone operation.

Stage49's approved RAM trial captured two equal directory observations: eight
firmware plugins and 14 named buffers, including thermal GOV_DBG. Init, watchdog
feed and heartbeat passed. Payload pointers remain opaque; mailbox channels 3/5/6
are still unresolved and protocol activation stays gated. See
[docs/acpm-inventory.md](docs/acpm-inventory.md).

Stage50 executes the pinned packaged ACPM router on the host: channel3 selects
the dvfs table slot, while channels5/6 select fvp. Saved descriptor constants and
observed plugin metadata agree. These destinations do not establish the AP
receive protocols; the profile remains inactive. See
[docs/acpm-firmware-routing.md](docs/acpm-firmware-routing.md).

Stage51 replays the packaged producer fragments: channel5 writes eight bytes
despite advertising zero, channel6's AP format tail writes sixteen, and channel3
has a magic-gated control completion. The extra5 output is conditional on a
non-AP response path. AP consumers remain unqualified; see
[docs/acpm-firmware-producers.md](docs/acpm-firmware-producers.md).

Stage52 traces channel5's second word to a raw FVP input slot rather than the
maximum/capped aggregate. Current saved DT payloads contain no literal3/5/6
client binding; this does not establish a receive policy. See
[docs/acpm-fvp-state.md](docs/acpm-fvp-state.md).

Stage53 identifies the packaged EL3 peer for channel3's magic handshake,
including an initial all-low16 pending clear and exact-status polling in a
power-transition finish path. Transport ownership remains unqualified; see
[docs/acpm-bootloader-peer.md](docs/acpm-bootloader-peer.md).

Stage54 excludes CPU idle and hotplug from the retained APM prototype, retaining
the existing system-sleep exclusion. Saved stage49 evidence shows nine active
CPUs and no effective maxcpus/cpuidle header arguments; the compiled exclusions
supply the power boundary. See [docs/apm-power-exclusions.md](docs/apm-power-exclusions.md).

Stage55 booted a watchdog-bounded read-only mailbox capture: two samples at
713/816ms read mask/raw/masked/mask all zero under unchanged route controls.
This enabled the fixed channel-2 PMIC-ID transaction in stage56. The stage39
external ALV/genpd requirement belongs to that prototype; early bring-up uses an explicit boot-handoff boundary. See
[docs/mailbox-handoff.md](docs/mailbox-handoff.md).

Stage56 completed the fixed IPC2/Speedy0 S2MPG14 CHIPID read at common register0x0b:
value0x03, successful timestamp echo and preserved mask. See [docs/pmic-id.md](docs/pmic-id.md).

Stage57 returned all four USB supply controls: LDO19 selector3.3V, LDO9 1.2V
and LDO8 0.75V, all requesting normal mode. These are programmed settings, not
measured outputs. See [docs/pmic-rails.md](docs/pmic-rails.md).

Stage58 read LDO19=fc, then stopped on an unproven payload-echo guard after one
fixed WRITE request received a status0/zero-payload reply. The write may have
applied; readback was not attempted. Approval consumed, no retry.
See [docs/pmic-rewrite.md](docs/pmic-rewrite.md).
Stage59 passed the corrected status-only WRITE ACK and independentfc readback
on the Pixel, with all24 IPC stores and mainline init/heartbeat. One-RAM approval
is consumed; sustained regulator ownership is still unproven. See [docs/pmic-write-ack.md](docs/pmic-write-ack.md).

Stage60 routes scalar ACPM regmap transfers through single-register operations;
see [docs/pmic-regmap-single.md](docs/pmic-regmap-single.md). Stage61 qualifies one
fixed masked LDO19 UPDATE ACK/independent readback and verifies GrapheneOS B
return. The recovery capture also records a stock Mali cleanup BUG/panic.
See [docs/pmic-update.md](docs/pmic-update.md). Real regulator ownership and RNDIS
remain pending. Stage62 adds the source-only three-LDO S2MPG14 provider; see
[docs/s2mpg14-regulators.md](docs/s2mpg14-regulators.md).
Stage63 checks bounded ACPM ring-index publication; see
[docs/acpm-publication.md](docs/acpm-publication.md).
Stage64 fixes the aggregate mailbox's hard-IRQ lock context; see
[docs/mailbox-irq-context.md](docs/mailbox-irq-context.md).
Stage65 adds the source-only secure Zuma PMU and checked masked-update policy;
see [docs/zuma-secure-pmu.md](docs/zuma-secure-pmu.md). The newly pinned Husky
reference supports a bounded inherited-state USB route before full ACPM ownership;
Shiba enumeration remains untested.
Stage66 adds the generic Zuma USB DRD variant with checked isolation and
partial-cleanup state; see [docs/zuma-usbdrd.md](docs/zuma-usbdrd.md). The next
experiment will activate one inherited-state USB path.

Host checks take the kernel C source pathname:
```sh
python3 tests/watchdog-handoff.py /path/to/shiba-boot-wdt-handoff.c
python3 tests/watchdog-worker.py /path/to/shiba-boot-wdt-handoff.c
```
These exercise the actual predicate/worker with mocked MMIO and time; hardware
qualification remains separate.

Zuma table/stock-pin validation:
```sh
python3 tests/pinctrl-zuma.py /path/to/linux --self-test
```

Clock snapshot scope and cleanup checks (mocked DT/MMIO):
```sh
python3 tests/peric1-clock-snapshot.py /path/to/shiba-peric1-clock-snapshot.c
```

Inherited clock provider checks (actual C decoder/callbacks, mocked reads):
```sh
python3 tests/peric1-inherited-clocks.py /path/to/linux/drivers/clk/samsung/clk-shiba-peric1-state.h
python3 tests/peric1-clock-callbacks.py /path/to/linux/drivers/clk/samsung/clk-shiba-peric1.c
```

HSI2C11 snapshot gates and resource lifetime (actual C, mocked boundaries):
```sh
python3 tests/hsi2c11-snapshot.py /path/to/linux/drivers/soc/samsung/shiba-hsi2c11-snapshot.c
```

Adapter initialization, USI cleanup and live-tree adaptation (actual C with
mocked kernel boundaries; pass the kernel root):
```sh
python3 tests/hsi2c11-adapter.py /path/to/linux
python3 tests/usi-zuma.py /path/to/linux
python3 tests/hsi2c11-topology.py /path/to/linux
```

Standard I2C/core transport and regmap diagnostic lifecycle checks:
```sh
python3 tests/hsi2c11-i2c-core.py /path/to/linux
python3 tests/hsi2c11-i2c-core.py /path/to/linux --disabled
python3 tests/hsi2c11-id-read.py /path/to/linux --regmap
python3 tests/hsi2c11-adapter.py /path/to/linux --regmap-integration
```
The I2C core and regmap I2C transport run as actual C against modeled IRQ/MMIO.
The separate diagnostic test mocks regmap entry/lifecycle; generic regmap core
and wire timing require the owner-coordinated RAM trial.
# USB/RNDIS RAM candidate

[Stage67](docs/usb-rndis.md) verifies mainline RNDIS on Shiba: three ICMP replies,
an exact HTTP proof transfer, and return to GrapheneOS B with its firmware
baseline unchanged. Production kernel inputs are unchanged.

[Stage68](docs/ram-debug-ssh.md) verifies RAM-only authenticated SSH, repeated
commands and a live PTY on Shiba. PID1 heartbeats continue through136seconds;
GrapheneOS B return is verified. A longer debug window and read-only UFS are next.

Current encrypted-root preparation: the [paired UFS debug kernels](docs/ufs-kernel-profiles.md)
pass native normalization/link and strict storage/watchdog/USB object audits.
The [compact utilities](docs/ufs-debug-utils.md) relocate the three qualified
UFS helpers alongside the crypto/SSH tools and pass native loader/entry checks.
Stage81's RAM transaction and GrapheneOS B return are closed. The
[storage packet](docs/ufs-filesystem-host-packet.md) records stage82's completed
fixture/restoration and stage83's pending cold-reopen interval. The
[read-only stage2 kernel](docs/stage2-readonly-kernel.md) builds natively; full
Mobile device/root execution remains separate.

The [bounded ordinary-block policy](docs/ufs-block-policy.md) prepares the next
source boundary after the raw UFS prefix experiment. It keeps the RAM handoff
under an explicit access policy and restricts normal writes to the backed-up
64 KiB boot_a prefix, with reserved restore/flush budgets. Host source checks
pass; native compilation and an approved phone trial remain separate.

# eUSB2 repeater revision probe

Stage21 qualifies one fixed read at HSI2C11 address `0x3e`, register `0xb0`,
RX1 through regmap, I2C core and the bounded normal callback. The new default-off
`SHIBA_HSI2C11_REPEATER_READ` option requires bounded transfers and excludes the
TCPC identity option. It replaces the previous TCPC transaction.

The helper consumes one attempt per boot, including allocation/transport
failures. It creates one temporary dummy client after adapter registration,
fixes its private raw-read call to register `0xb0` and length 1, then removes
the map and client synchronously. Regmap raw reads bypass readable_reg and
take limits from bus quirks; the literal call enforces this diagnostic's scope.
The map is not exposed and no peripheral write call exists. It retains the qualified controller
reset/IRQ lifecycle. Unknown revision encodings or an incomplete transfer fail
the diagnostic and remove the adapter. No repeater configuration, enable/reset,
tuning, regulator, GPIO or PHY operation is added. All stock clients stay disabled.

TI's TUSB2E11 register map and address match the stock Samsung repeater source.
Its read-only revision encodings are A0=1, B0=2, B1=3. These are candidate revision
evidence, not a unique chip identifier or proof of USB function. The board's
exact silicon variant remains to be established.
[TI datasheet, sections 8.6 and 10.1.11](https://www.ti.com/lit/ds/symlink/tusb2e11.pdf).

Actual-C host tests cover all 256 revision bytes, one-attempt behavior, temporary
client/map lifetime, IRQ/FIFO errors, controller reset and deadlines. A synthetic
successful regmap call without a transferred byte is rejected. The actual
regmap-I2C transport and I2C core also run the new address/read shape. The probe
fixture checks helper ordering and adapter deletion, with the diagnostic boundary
mocked. Regmap core, real locks and wire timing remain outside these host models.

```sh
python3 tests/hsi2c11-repeater-read.py /path/to/linux
python3 tests/hsi2c11-i2c-core.py /path/to/linux
python3 tests/hsi2c11-adapter.py /path/to/linux --repeater-integration
```

## Power and PHY ownership findings

The pinned Android16 `057ab18a9cc0e318538b419eafc565a7fbe1d320` PHY wrapper
has removed the older wrapper's regulator handling. `exynos-pd_hsi0.c` owns
the USB 0.75/1.2/3.3 V votes. The stock DT maps its high rail and repeater vdd33
to the same S2MPG14 LDO19 (`L19M_EUSB`, phandle `0x3ff`). The repeater's 1.8 V
rail/reset wiring remains unresolved; `gpp21-3` is configured as an input.
The read probe deliberately observes inherited state without changing supplies.

For a later provider, `phy-nxp-ptn3222.c` is a small I2C generic-PHY pattern,
not a compatible alias. The existing SNPS eUSB2 consumer invokes repeater
`init/exit`, not `power_on/power_off`. Failed init must unwind itself. PHY core
retains init_count after failed exit, while the SNPS caller currently ignores
that error. Resolve the lifecycle before introducing fallible I2C exit handling.
The missing optional repeater lookup can silently become NULL; a future Zuma
variant must require its real dependency. Stage20's core field/divider comparison
still suggests framework reuse, with distinct Zuma timing/tuning and explicit
PMU isolation, rail, reset and clock ownership.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-repeater-revision-21/`.
Native and temporary boot evidence follow below. This capture adds the
repeater revision read to stage16's earlier TCPC qualification. Persistent
installation, firmware/eUICC and OTA coexistence are outside this diagnostic.
Next: use repeater wire evidence to ground its PHY
provider, then integrate USB2/DWC3 toward Mobile NixOS stage1/RNDIS.

## Native verification, 2026-10-24

Kernel `9aa463bbd87b34d755e25368d54157859c8b244b`, standalone code pin `04b8b63b705af7a9d66b6dd4bad563626df9b00b`,
fleet `8e31dbbc554958e2b451034004d58ccb78228142`. Both evaluate to `/nix/store/p5n5rc3vjfl13kykjg4hwdf711agqhk0-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Release `7.3.0-rc7-shiba-repeater1`; Image 6993928 bytes,
SHA256 `28d2338979aa67dfdb61c4f4de971f5636eb37a06961c0b7b4d84cfd00ef5e75`. Nine strict AArch64 objects pass
`KCFLAGS=-Werror` (285.647s wall time); full Image
passes (580.168s wall time).
All 86 explicit requests survive; strict/full/embedded configs agree. Builds
run natively on pyrocene with `/var/cache/ccache`, explicit builder and local
jobs 0. The RAM boot is recorded separately below. TCPC and repeater drivers
remain unbound.

## RAM candidate and runtime qualification

Image `8c8ef2044557f0452bf89f3c8abdcfb88ddd4f590d690bf4f11813cfd8498aaa` (5734400 bytes) passes
raw header/extent, decompression, initramfs, configuration and exact source
checks. The frozen session binds the fresh Android baseline, target, candidate
and reviewed capture tools. The single RAM boot and its session are consumed;
do not reuse their entry/boot approvals or attempt records.

Source/package/fleet/native/image/session reviews report no remaining blockers.
The nine strict AArch64 objects and all 86 requested settings pass; the old
TCPC identity gates are disabled. The host diagnostic has 317 modeled cases;
capture tests reject 114 invalid records and pass 24 live CLI, four watcher and
three init-inventory cases. Independent review also preserves its own harnesses.
These host/native checks are separate from the following wire observation.

At `2026-10-24T23:02:21.887396+00:00`, the kernel returned revision `0x03` from
address `0x3e`, register `0xb0`, through regmap/I2C core and the bounded normal
callback. Exactly one byte transferred; result/reset were both zero. TX and RX
each delivered one IRQ; IRQ87/GIC691 stayed at two events on CPU0 across both
nine-CPU samples, with CPU8 zero. The temporary map/client was removed and no
stock client bound. The 13 pinctrl controllers/56 banks, clock rates, USI,
controller registers, inventory completion, watchdog feed and init heartbeat
passed. No panic/reset was present in the frozen 45110-byte
window, SHA256 `ecb1929583e647b390d68481dd195babbe65a17e53b28c7b2ac1c34ae94cb244`. Capture closed at
15.858 host seconds; the collector wrote no UART characters or BREAK. The
adapter's all-zero ioctl counters are uninformative despite received bytes.

`0x03` matches the candidate TUSB2E11 B1 encoding; it is not a unique silicon
identity. The read establishes this address/register/length on inherited power
and reset state. It does not qualify long reads, TX32, repeater enable/tuning,
the PHY, DWC3, a USB gadget or RNDIS.

## Return to GrapheneOS

The one ADB entry command timed out; subsequent read-only checks proved the
expected fastboot endpoint and live APC UART before boot. Entry was not retried.
Fastboot RAM boot returned zero. The collector closed before the disconnect cue;
physical detach timing and the off-UART restart sequence were not observed.
Recovery was coordinated with off-jig physical Fastboot/Start instructions;
the intervening restart sequence and automatic return remain unqualified.

ADB verified GrapheneOS `2026102101`
on slot B with boot complete at `2026-10-24T23:08:18.702925+00:00` and unchanged bootloader/radio.
Boot reason: `watchdog,apc,early`;
system reason: `watchdog`. No partition, slot,
firmware, eUICC or calibration write was issued.

The follow-up source map in [usb2-phy-owners.md](usb2-phy-owners.md) resolves the stock minor0
selection and PMU bit0 interpretation. Stock PHY clock IDs551/559 resolve to
the USB20 reference mux and USB32DRD link gate. They do not by themselves
establish the three ref/bus/ctrl owners expected by the Exynos2200 variant.

# eUSB2 repeater revision probe

Stage21 prepares one fixed read at HSI2C11 address `0x3e`, register `0xb0`,
RX1 through regmap, I2C core and the bounded normal callback. The new default-off
`SHIBA_HSI2C11_REPEATER_READ` option requires bounded transfers and excludes the
TCPC identity option. It replaces the previous TCPC transaction.

The helper consumes one attempt per boot, including allocation/transport
failures. It creates one temporary dummy client after adapter registration,
fixes its private raw-read call to register `0xb0` and length1, then removes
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
Native build and temporary boot qualification are recorded separately. Last
wire qualification remains stage16's TCPC revision read until a new capture
passes review. Persistent installation, firmware/eUICC and OTA coexistence are
outside this diagnostic. Next: use repeater wire evidence to ground its PHY
provider, then integrate USB2/DWC3 toward Mobile NixOS stage1/RNDIS.

# S2MPG14 initial regulator provider

Stage62 moves the three USB-related LDO controls into a normal regulator driver.
This is a source-only integration: the Shiba board does not instantiate it, the
Zuma ACPM provider remains unbound, and no stage62 device operation is authorized
or attempted. Stage61 remains the last hardware result: one fixed masked LDO19
UPDATE with status-only ACK and independent unchanged readback.

## Ownership and operations

`acpm_handle.pmic_ops -> sec-acpm regmap -> sec-common regulator child ->
s2mpg14-regulator -> regulator framework`.

The new `samsung,s2mpg14-pmic` profile uses IPC2/Speedy0 and creates only the
regulator child. Its common map reads only CHIPID0x0b; its PMIC map exposes only
0x32,0x33,0x3d,0x44. It does not initialize PMIC IRQs or RTC/meter children, and
its suspend/resume hooks do not touch IRQ0. Unsupported interrupt, wakeup and
system-power-controller requests are rejected before acquiring the transport.
Existing S2MPG10/11 IRQs, maps and children keep their behavior.

Both new maps are uncached and scalar-only. READ/WRITE use the previously
qualified single-register callbacks; voltage/mode changes use firmware UPDATE.
Regmap's volatile UPDATE path bypasses the ordinary write table, so the bus
independently checks the same access policy before firmware calls, including
CHIPID UPDATE attempts and out-of-range addresses. It rejects multi-byte
operations for this subset and oversized UPDATE value/mask arguments. The
existing S2MPG10/11 bus behavior is unchanged.

| Rail | Selector | Voltage range | Enable field |
| --- | --- | --- | --- |
| LDO8M | 0x32 bits6:0 | 0.300–1.8875V,12.5mV steps | 0x44 bits1:0 |
| LDO9M | 0x33 bits5:0 | 0.725–1.5125V,12.5mV steps | 0x33 bits7:6 |
| LDO19M | 0x3d bits5:0 | 1.800–3.375V,25mV steps | 0x3d bits7:6 |

Descriptors follow vendor commit057ab18a9cc0e318538b419eafc565a7fbe1d320,
whose register/header/regulator sources are pinned in stage58/59 evidence.
Enable time is128us. Standard regulator helpers preserve unrelated bits,
including the shared LDO8 enable register. Enable selects the normal-mode
field; is_enabled accepts any nonzero programmed field. This reads programmed
control state, not physical output voltage or an external control signal.

Only enabled, explicitly declared `ldo8m`, `ldo9m`, `ldo19m` nodes register.
Unknown/duplicate nodes, deprecated aliases, and initial parse errors stop
before registration. Node references and parsed configurations are retained,
then that exact set registers; there is no second tree scan. Devres drops the
regulators before their retained node references. Regulator core can still
reject later electrical constraints or fail I/O after earlier rails registered;
this is not an atomic multi-rail transaction or a hardware rollback mechanism.

No buck, DVS, mode-selection, external mux, interrupt, RTC/meter, vendor trim,
OCP/SMPL bootstrap or guessed input-supply topology is added. LDO19's3.3V USB
connection is known; the repeater1.8V supply and software RESETB remain unproven.

## Verification and limits

The maintained tests compile actual C and run under UBSan:

```sh
python3 tests/s2mpg14-profile.py /path/to/linux
python3 tests/s2mpg14-mfd.py /path/to/linux
python3 tests/s2mpg14-regulator.py /path/to/linux
python3 tests/s2mpg14-access.py /path/to/linux
python3 tests/pmic-regmap.py /path/to/linux
```

The regulator fixture checks66,592 descriptor/helper/probe cases, including all
selector/prior-byte combinations, shared-bit preservation, declared-node scope,
retained-node identity, error forwarding and node-action failures. The1,040-case
MFD fixture covers maps, children, IRQ-free PM and existing10/11 paths. The2,058
access cases execute actual regmap UPDATE dispatch and actual sec-acpm bus/init;
they reproduce and prevent the read-only CHIPID bypass. The existing8,321-case
bus regression remains. OF/devres/firmware are modeled in the host fixtures;
this does not establish hardware timing, voltage or sustained provider lifetime.
The bindings pass document validation and their extracted example compiles to
a DTB and passes schema validation. The pinned dtschema package needs a tool-only
runtime-dependency metadata check override; actual imports and validation run.
Only the generated example wrapper emits an unnecessary-address-cells warning.

Native qualification passed on Pyrocene as AArch64 with local jobs disabled:
all79 requested settings survived normalization, full Image/vmlinux linked,
and all five ACPM protocol/mailbox/MFD/regulator modules completed MODPOST.
The three changed objects compiled with target `-Werror`; their actual commands
use the persistent `/var/cache/ccache` wrapper. Cache hit counts were not measured.

Release `7.3.0-rc7-shiba-s2mpg14-src1`, derivation
`/nix/store/23s489dwpzyinsrkwnd6905cq565wpbp-shiba-s2mpg14-source-kernel-7.3-rc7.drv`; output
`/nix/store/swc98m5kx6qx7jkq4ymcfzhsq696km1f-shiba-s2mpg14-source-kernel-7.3-rc7`.
Image is7262216 bytes, SHA256 `7a4552fae79bf4f0fd8aa63ffdc03c1adf596cef31ed31d56d04109ae1c06b3f`.
This Image is a source/link qualification artifact; no Android boot image was
packed and no device boot or PMIC write was attempted.

This build enables sleep to compile PMIC suspend/resume paths. It omits the
current Zuma pinctrl driver, which requires `!PM_SLEEP`; the returned config
is separately checked for Zuma pinctrl disabled-or-absent. Two initial configure
failures (requesting y, then explicit n for an invisible symbol) are retained.
The strict production validator was not relaxed.

Reviewed kernel source: `a2740dc2c54092bb5aa7fb80a5e0d94a228b16eb`, with
binding commit `f027469021653c7024219326a045ffbc968b02f4`, privately published
on `shiba/bringup`. Independent source review passed, including four deliberately
broken source variants rejected by the tests.

Production pin/config/flake.lock/derivation remain unchanged. No board DTS,
boot image, partition, modem/Fi state or device reboot is changed by this slice.

Next: establish the sustained Zuma ACPM transport's mailbox/clock/power/lifetime
ownership, then wire this subset to the proven board supplies. Repeater supply
and reset ownership still precede USB PHY/glue/DWC3/DMA-IOMMU and RNDIS. Source
compilation is not an RNDIS milestone.

Previous: [fixed masked UPDATE hardware result](pmic-update.md).
Private evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-s2mpg14-regulators-62/`.

Next: [checked ACPM index publication](acpm-publication.md).

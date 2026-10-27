# PMIC rail control reads — 2026-10-27

Stage57 prepares four fixed S2MPG14 bank1 reads toward USB2/RNDIS. Stage56 already
returned CHIPID03; this image observes programmed supply controls without changing
a rail. LDO8's enable mode is separate from its voltage selector, so three rails
require four reads.

| Rail | Voltage register/mask | Selector voltage (uV) | Mode register/mask |
|---|---|---|---|
| LDO19 | 0x3d / 0x3f | 1800000 + selector × 25000 | 0x3d / 0xc0, shift6 |
| LDO9 | 0x33 / 0x3f | 725000 + selector × 12500 | 0x33 / 0xc0, shift6 |
| LDO8 | 0x32 / 0x7f | 300000 + selector × 12500 | 0x44 / 0x03 |

Pinned Google soc/gs057ab18 regulator descriptors and header establish these
fields. Requested modes are0=disable request,1=standby,2=PWREN_MIF,3=normal.
The decoder reports selector voltage/requested mode; physical output is unmeasured.
[Vendor regulator source](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/drivers/regulator/s2mpg14-regulator.c).

Default-off SHIBA_PMIC_RAILS_READ is mutually exclusive with CHIPID mode and reuses
the reviewed transport. Fixed order3d/33/32/44, Speedy0/type1, sequences60..63;
no bulk opcode or arbitrary-address interface. One immutable250ms/cutoff-minus5s
budget and the original mask/CMU baseline cover all four requests. Continue only
after successful matched response, owned bit2 ACK, flush and queue/context/layout/
status/time rescan. Any error stops the batch. No retry, repair, rollback or
reopening; firmware can complete a published request after an error.

At most32 IPC stores, zero PMIC-register/mask/clock/power writes. Logs follow
unmap/release, with per-sample phase/packet/route/result and final batch totals.
No provider, IRQ or physical lifetime/fence is established. See [pmic-id.md](pmic-id.md)
for the inherited boot-handoff boundaries; stage39 ALV/genpd remains prototype-specific.

2623 actual-C UBSan batch cases and737 legacy CHIPID cases pass. Independent
review adds21 controls and rejects three compiled mutants: renewing the deadline,
rebaselining context and continuing after error. Strict checkpatch is0/0/0.
Kernel source: `c7a569b408d7061a3a77c5f7d68cf5ae9bbc3e81`.
The strict UART observer passes165 cases/all4225 truncated prefixes, including
shared deadline/mask/route consistency and the separate LDO8 mode byte.
Independent VT/FF/record-separator false acceptance was reproduced and fixed;
records now require LF framing with optional CR for CRLF.

Native aarch64 build on pyrocene passed with persistent ccache, target object
-Werror and full Image/vmlinux link. All98 config settings survived Kconfig.
Release `7.3.0-rc7-shiba-pmicrails1`; RAM candidate 5734400 bytes,
SHA256 `864bdfbadfe405be38415e907d69dd931e6438c77094db994440ff675a3b8139`.
Raw boot-header/extents, LZ4 round-trip, initramfs and unchanged four-DTB bundle
passed independent validation. Hardware execution remains unproven.

No stage57 hardware boot or approval exists. The last actual run is56, with
GrapheneOS2026102101/B return verified at2026-10-27T23:04:31Z; that approval is
consumed. For a later approved capture keep the jig attached through recovery.
Production pin/config/lock remain unchanged.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-rails-57/.
Next use the observed controls to qualify USB supply handling, then HSI0,
repeater1.8V/RESETB and PHY/glue/DWC3/DMA-IOMMU. These reads do not enable USB.

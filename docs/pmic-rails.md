# PMIC rail control reads — 2026-10-27

Stage57 completed four fixed S2MPG14 bank1 reads toward USB2/RNDIS. Stage56
already returned CHIPID03; this image observes programmed supply controls without
changing a rail. LDO8's enable mode is separate from its voltage selector, so three rails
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
passed independent validation. The RAM result follows.

## Stage57 RAM result

One approved RAM boot reached all four reads and init/heartbeat. The strict
observer accepted the29901-byte frozen window at13.199 host seconds, SHA256
`65b4bffde68f2f8b978ac2bb4822a6bf7d8418a41ba1787500123430f86ff34d`.
Samples began at705/708/712/716ms, after the verified feed at549ms/cutoff60548ms.
Each matched response completed phase9 with four words/eight IPC stores and
publication/doorbell/consume/ACK flags1; final totals4/4/4 and32 stores.
Request command/timestamp echoes matched. Original mask and post-ACK status
were0 for every request; all seven supported CMU words stayed unchanged.
Init and the later heartbeat at1.06s followed. No panic/reset appeared in this
bounded mainline window.

| Rail | Raw control bytes | Selector | Programmed selector voltage | Requested mode |
|---|---|---|---|---|
| LDO19 | 3d=fc | 60 | 3.3V | normal(3) |
| LDO9 | 33=e6 | 38 | 1.2V | normal(3) |
| LDO8 | 32=24,44=4f | 36 | 0.75V | normal(3) |

These are the actual boot-handoff settings, not the synthetic fixture values.
LDO8 mode comes from44&3, not the high bits of its voltage byte. This qualifies
four fixed reads; it does not measure rail voltage, establish sustained regulator
ownership or authorize changing a rail. A constrained USB path must validate the
observed handoff and model real supply/reset dependencies before PHY/DWC3 access.

## GrapheneOS recovery

The same read-only UART stayed attached and closed at240.269 seconds after
submission,889913 raw bytes, no collector errors or serial writes. Total reader
lifetime443.471s includes preboot setup. Selected later bytes show handoff expiry,
three LK welcomes, stock kernel6.1.177 and a stock-epoch panic:
`Kernel panic - not syncing: Oops - BUG: Fatal exception`. Nearby frames include
`f_firmware_load_init`, `kbase_device_firmware_init_once` and `kbase_open`.
The last captured mainline heartbeat was136.17s, after software guard expiry;
the guard deadline is not a measured physical watchdog reset time. This records
partial byte order, not every reset or its cause/timing. No jig causality is
established, and the jig remained attached throughout.

Final ADB at`2026-10-28T00:07:45.869741+00:00` verified GrapheneOS2026102101 on slotB,
bootcomplete1, unchanged bootloader`ripcurrent-17.0-15681527` and radio
`g5300i-260604-260807-B-16036236`. Reset reasons were`kernel_panic` /
`kernel_panic,bug`, consistent with the captured stock panic. The owner reported
GrapheneOS unlocked. The agent issued no return reboot or host ADB reset; no
owner physical reset action was reported, so the full recovery sequence remains
unattributed. Read-only Fastboot first appeared after the single timed-out ADB
entry; that entry was not retried.

The one-RAM approval is consumed. No persistent, slot, PMIC-register, firmware,
eUICC or calibration write was issued. Production pin/config/lock remain unchanged.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-rails-57/.
Next use the observed controls to qualify USB supply handling, then HSI0,
repeater1.8V/RESETB and PHY/glue/DWC3/DMA-IOMMU. These reads do not enable USB.

Next: [fixed LDO19 same-value write](pmic-rewrite.md), the missing write primitive
before a regulator backend; a new image requires explicit PMIC-write approval.

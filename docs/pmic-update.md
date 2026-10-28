# Fixed LDO19 masked UPDATE: hardware result

Stage61 passed one owner-approved RAM trial and returned to GrapheneOS
2026102101/B. This qualifies the fixed boot-handoff firmware transaction,
including its observed status-only ACK and independent readback. It does not
instantiate the reusable S2MPG14 regulator/ACPM provider.

| Operation: IPC2/Speedy0/bank1/reg0x3d | Uptime ms | Request word1 | Response word1 |
| --- | ---: | --- | --- |
| READ, require0xfc | 705 | 00000000 | 0000fc00 |
| UPDATE value0x3c, mask0x3f | 705 | 003f3c02 | 00000000 |
| Independent READ, require0xfc | 708 | 00000000 | 0000fc00 |

Commands0035013d/0036013d/0037013d, reserved words and timestamps match.
All three operations reach phase9, each with eight IPC stores and matched
owned response consume/ACK. Original mailbox mask0 and all21 CMU route pairs
remain unchanged. Footer reports3 requested/attempted/completed,24 IPC stores
and write_published1. UPDATE RETURN=0/ACKvalid1; its requested selector/mask
are3c/3f, not returned read data. The independently read bytes are[fc,None,fc].
Mainline init and heartbeat at0.99s pass the exact observer.

The accepted window is29105 bytes, SHA256
`afbaaa2a5981ee3fb74ada044460367163b8e1b15875a14de2fccafe258e8c8a`, frozen at13.199 host
seconds. Independent runtime review checks all34 records, the matched packets,
21 route pairs, timing, feed/init/heartbeat and one-use attribution.

The default-off nested SHIBA_PMIC_LDO19_UPDATE mode retains the fixed preceding
read gate, immutable250ms/cutoff-minus5s budget, original route/mask baseline,
per-MMIO IRQ/deadline checks and no-retry/repair/rollback policy. Mask0x3f excludes
modebits7:6. This successful unchanged-state case does not test concurrent
mode/selector changes, firmware atomicity/CAS, physical voltage/transients or
sustained power/IRQ/provider ownership. A failure after publication could still
follow an applied UPDATE. The observed zero-low24 ACK is specific evidence for
this case, not a general firmware response ABI.

The one ADB bootloader entry timed out; its first read-only endpoint check was
too early, then the matching fastboot endpoint appeared. There was no entry
retry or host ADB server reset. One fastboot RAM boot exited0. Approval is
consumed; no additional candidate boot or PMIC mutation is authorized.

## Return and stock-kernel crash evidence

The jig stayed attached under the capture procedure. The sole O_RDONLY reader
recorded893084 bytes, SHA256 `ae20ecc4e79225338868272e99257e532a00a8b5cae211101b115cce18325302`, with zero serial writes
and no collector errors. It closed at240.248s after RAM submission (448.159s
including preboot). The612377-byte suffix has SHA256
`4089653ad9152786cbd7d2cf3a79916d3b9d90002405307714b33b531ba46c39` and stays outside the accepted window.

The suffix includes watchdog expiry, last mainline heartbeat136.10s, three LK
welcome markers and stock6.1.177. In that stock boot, Mali warnings appear at
38.593s in kbase_hwcnt_backend_csf_on_before_mcu_cold_boot and39.129s in
kbase_hwcnt_backend_csf_on_after_mcu_on. A43.459s list_debug.c:35 BUG has
__list_add_valid+0x74/0xc8 at the top of a stack through kbase_mem_pool_add/free
and kbase_csf_firmware_unload_term/load_init. The log records a fatal Oops panic
at44.364s. These are per-stock-boot kernel timestamps. This captures a crash
site; it does not establish the initial GPU failure's cause, all reset counts/
timings or jig influence. Earlier stage59 captured only a partial warning.

Owner reported GrapheneOS unlocked. Final ADB at2026-10-28T13:58:39.343557+00:00 verifies
shiba/B, boot_completed1, build2026102101, bootloader
ripcurrent-17.0-15681527 and radio g5300i-260604-260807-B-16036236 unchanged.
Boot and system reset reasons both report kernel_panic; that is separate
metadata. Owner physical reset/cable actions were not reported, so automatic-
only recovery is not qualified. No agent return reboot or persistent flash,
slot, modem, eUICC or firmware operation occurred.

## Source and next driver boundary

Kernel `fd3e0f87b198327686729155ce98f5f038509d65` remains private/pushed and unchanged by this
result. Candidate `7.3.0-rc7-shiba-pmicupdate1` is5734400 bytes,
SHA256 `91521f32b2d136e3f1a5d27bada58224e20a7b2286ad62a70c5cd737f89f39c8`. Native Pyrocene/explicit builder/maxjobs0/
persistent ccache/target-Werror objects, full Image/vmlinux and all100 requested
Kconfig settings pass. The separate sec-acpm object is absent from the trial
link; no runtime frontend/provider qualification is implied. Production pin,
configuration, lock and derivation remain unchanged.

Host UPDATE2,516 plus536 independent modeled cases, three rejected compiled
mutants, parser1,920/all3,440 incomplete prefixes and inherited capture lifecycle
checks remain the source verification. WRITE2,515/rails2,623/CHIPID737 regressions
pass. Hardware execution supplies the distinct fixed UPDATE result above.

Next implement real S2MPG14 MFD/regulator access and explicit power/IRQ lifetime,
then USB supply/reset ownership and HSI0/repeater/PHY/glue/DWC3/DMA-IOMMU toward
RNDIS. Repeater3.3V=LDO19;1.8V/software RESETB remain unproven. No invented rails
or dummy supplies. Stage39 ALV/genpd is prototype-specific. Mobile NixOS stage1
and USB/RNDIS remain pending.

```sh
python3 tests/pmic-update.py /path/to/linux
python3 tests/pmic-update-observe.py
```

Previous: [single-byte regmap dispatch](pmic-regmap-single.md).
Private evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-pmic-update-61/`.

Next: [initial S2MPG14 regulator provider](s2mpg14-regulators.md), source-only.

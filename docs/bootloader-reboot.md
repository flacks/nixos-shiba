# Shiba reboot selection

Stage 95 established a normal SSH reboot to GrapheneOS. The next control is an
intact-media RAM boot followed by a requested warm reboot to the real bootloader.
It is a prerequisite for keeping Android off during future GPT recovery work.
Neither the 32 GiB Android allocation nor persistent NixOS provisioning has been
applied.

## Linux setter and reset

The new `kernel-bootloader` profile enables `SYSCON_REBOOT_MODE` alongside the
existing secure Zuma PMU and PSCI path. Every experimental UFS write grant is
disabled; physical UFS remains read-only. Modules, loop, device mapper, raw SCSI
interfaces and `/dev/mem` are excluded. The previous 44 derivations keep their
existing source pins and identities.

`tools/shiba_reboot_dtb.py` accepts only the pinned four-DTB public stock bundle
and adds one `reboot-mode` child beneath `/system-controller@15460000`. Its
compatible is `syscon-reboot-mode`, offset is `0x0810`, mask is `0xffffffff` and
`mode-bootloader` is `0xfc`. Every existing node/property and the reservation
table is preserved. The qualified early USB handoff still replaces the parent
compatible with `google,zuma-pmu`, whose driver registers the restricted secure
regmap before populating its children. The live DT and driver binding still
require inspection on the phone.

The fixed manual command is:

```sh
env SHIBA_DEBUG_TRIAL=mainline-bootloader-v1 /bin/shiba-reboot-bootloader
```

It requires root and release `7.3.0-rc7-shiba-bootloader1`, then submits one
`RESTART2("bootloader")` request. Any returned syscall is a failure. SSH
disconnect alone is not acceptance: the host must verify the bound real
Fastboot endpoint, product, unlock state and unchanged active slot.

The header requests `reboot=warm`. PSCI uses `SYSTEM_RESET2` only when firmware
advertises support, otherwise `SYSTEM_RESET`. No additional restart driver is
enabled. In particular, the GS101 restart handler's offsets and priority are
outside this Zuma experiment.

The generic mode notifier runs only during an orderly requested reboot. It
ignores writer errors and skips zero magic, so it cannot implement checked
arm-now or clear operations. Autonomous watchdog expiry and emergency restart
do not execute this blocking notifier. The inherited watchdog owner, 900-second
feeding deadline and reset routing remain unchanged.

## Saved ABL consumer

The public bundle `ripcurrent-17.0-15681527` is 18,663,032 bytes, SHA256
`09fb2088639bc034dcd20df38f8f51fe57124900f9bd765ca8dcce708dcdc7ef`.
Its ABL entry begins at bundle offset 615,424, is 1,855,488 bytes and has SHA256
`909d80150f909f9f67c044f9340dd4584783707e40e15f8d576b8ceed62fa59e`.
Addresses below are ABL file offsets. They do not establish the running load base
or installed-firmware byte equality.

| Fragment | Observed instruction behavior |
| --- | --- |
| `0xcc04` | On its first call, reads PMIC RSBM. When bit 31 is set and the returned reset word has neither bit in mask `0x81`, copies its lower 31 bits into SYSIP. Removes the RSBM pending bit independently. Otherwise retains SYSIP. |
| `0x12514` | Classifies the full SYSIP word; exactly `0xfc` maps to bootloader class 1. Upper-bit lookalikes do not. |
| `0x124b8` → `0xccb4` | Maps a requested mode, writes RSBM with bit 31 set, then attempts the secure PMU write. Normal mode writes RSBM `0x80000000` and SYSIP zero. |
| `0x1c02c` → `0x1c0b4` | After the omitted BCB path, classifies and latches the bootloader route before attempting the normal clear. The latch survives clearing and selects continuation `0x1c25c`. |

These are actual AArch64 instructions interpreted in synthetic host RAM. The
GBMS, reset-word, mutex, environment and SMC boundaries are modeled. The replay
stops at the selected continuation; it does not run the Fastboot USB server or a
physical reset. Failed secure clearing can leave SYSIP set even though the
latched branch is selected.

This exposes an important contingency for the PMU-only Linux control: pending
normal RSBM can overwrite PMU `0xfc` when `(reset_word & 0x81) == 0`. Conversely,
pending RSBM `0xfc` cannot rescue PMU zero when either mask bit is set. The actual
warm-reset flags and retained PMIC state determine which path applies. Linux
identifies PMU reset-status bit 0 as the CL0 watchdog bit, but the ABL reset
helper's live branch and bit 7 meaning remain unresolved.

## Reproduce and next acceptance

```sh
rtk proxy nix develop .#firmware-analysis
rtk proxy python3 -B tests/bootloader-reboot.py --bootloader /path/to/qualified/bootloader.img
rtk proxy python3 -B tests/bootloader-dtb.py --bundle /path/to/qualified/stock-soc-bundle.dtb
rtk proxy python3 -B tests/reboot-bootloader-helper.py
rtk proxy python3 -B tests/bootloader-kernel-config.py
rtk proxy python3 -B tests/bootloader-debug-init.py --busybox /path/to/host/busybox
```

The consumer controls cover precedence, full-word classification, latch/clear,
backend failures and malformed or changed inputs. The init fixture runs the
actual shell and child descriptors while adapting privileged operations to
private files; it does not boot a kernel. Native builds and packed-image checks
are recorded separately under `artifacts/bootloader-retention-20261116/`.

Qualify requested warm Fastboot arrival first. Then separately design checked
fixed-value arm/readback/clear operations and an intact-media inherited-watchdog
test, with capture long enough to cover expiry and endpoint dwell. Repeated
resets, cold reset, power loss, BCB precedence and successful one-shot hardware
clearing remain independent questions. No result here authorizes a GPT write.

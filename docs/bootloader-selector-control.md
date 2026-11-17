# Checked bootloader selector control

The driver resolves the fixed child and parent through absolute OF lookups and
compares the returned objects with the platform device's OF nodes. Linux stores
leaf names in `device_node.full_name`; comparing that field with an absolute
path rejects a valid device. Each lookup reference is released, while the
borrowed platform references and existing parent/resource/property guards stay.

`bootloader-control-check` runs the actual extracted C identity functions with
modeled OF APIs in normal and sanitized native builds. It checks realistic leaf
names, same-name decoys, missing lookups, reference balance and every existing
identity guard. This model does not prove live binding or selector behavior;
the native kernel build and a separately approved hardware trial remain required.

This is a source qualification lane for the next intact-media reset experiment.
Stage 98 already reached Fastboot on a requested reboot. Checked register
readback, explicit clearing and retention across a watchdog reset remain
separate acceptance criteria. This driver does not request a reboot.

The existing reboot-mode profile and its source pin remain unchanged. A new
default-off `CONFIG_SHIBA_BOOTLOADER_SELECTOR_TEST` profile disables generic
syscon and NVMEM reboot-mode writers. A future DT constructor must replace the
existing `/system-controller@15460000/reboot-mode` child's compatible with
`google,shiba-bootloader-selector-test`; there must be only one selector writer.
It retains the single-cell `offset = 0x0810`, `mask = 0xffffffff` and
`mode-bootloader = 0xfc` properties. The parent must be the registered secure
`google,zuma-pmu` provider with resource 0x15460000, size 0x10000. The live root
guard matches the existing handoff's `google,ZUMA SHIBA`; the stock constructor
input uses `google,zuma` before bootloader overlays.

The raw saved command line must contain one literal `shiba_selector_test=1`
kernel argument. Aliases, quoted selector arguments, duplicates and malformed
forms disable control. An argument after `--` cannot enable it. Probe obtains
the existing secure PMU regmap without reading or writing the selector. It does
not create a raw MMIO syscon, expand the PMU allowlist or inspect GBMS storage.

The platform device exposes a `selector_test` sysfs group:

| Attribute | Mode | Behavior |
| --- | --- | --- |
| `control` | 0200 | Exact `arm` or `clear`, with at most one trailing LF |
| `value` | 0400 | Fresh full-word read of SYSIP_DAT0 |
| `status` | 0400 | Cached attempt, seal, last-read and error observations |

Every attribute also requires `CAP_SYS_BOOT` in the initial user namespace.
Commands and fresh reads require the running system state. `status` performs
no register access and reports observations rather than a retention certificate.

One global mutex serializes all operations and the reboot/remove seal. State
is static for the kernel lifetime: closing files, failed operations or reprobe
cannot replenish attempts. The first arm attempt is consumed before I/O. It
requires an initial zero, admits at most one fixed full-word 0xfc update and
checks a fresh readback. A pre-existing 0xfc is not adopted. Any nonzero backend
status, including an unexpected positive status, fails the operation. Readback
is still attempted after a possibly effective failed update; a successful
readback cannot turn that update error into success.

One explicit clear attempt is available only after this driver's arm admitted
a write. It reads first: zero is a verified no-op, 0xfc permits one fixed zero
update plus checked readback, and any unrelated value is refused. Errors and
mismatches stay consumed. There is no automatic rollback, retry or rearm.
Orderly reboot, shutdown and removal only seal future I/O. An operation already
holding the mutex may complete before the seal obtains it. Emergency restart
and hardware watchdog reset bypass the ordinary notifier and do not establish
retention behavior by themselves.

The actual C policy tests inject only the fixed-register hardware boundary.
Native normalized configs and AArch64 object compilation establish source and
build properties. They cannot prove secure firmware effects, live binding,
hardware concurrency, reset class, watchdog quarantine or Android recovery.
No Image or phone operation belongs to this source milestone. A future trial
needs a reviewed image, explicit command budgets and its own owner approval.

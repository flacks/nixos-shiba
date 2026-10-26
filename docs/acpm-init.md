# ACPM init logging repair

Stage33 restores the qualified `/dev/kmsg` sink in the minimal RAM init.
Stage32 captured two complete descriptor observations but lost every init
marker after switching to `/dev/console`. The kernel reported an initial
console open failure. This supports an unavailable sink; it does not prove
that init blocked or successfully executed.

`tools/acpm-init.sh` emits each priority-6 record through a fresh kmsg fd,
matching the earlier qualified inventory init. The tested kernel disables
PRINTK_TIME and PRINTK_CALLER; prior kmsg UART records are plain lines.
The exact-record observer logic therefore stays unchanged. The new trial
marker prevents old userspace records satisfying the new capture.

The candidate reuses kernel cafbe98af50815b620567d7f25b038e740237339 and
its exact immutable native output. No kernel rebuild, production pin change,
protocol/mailbox activation or new peripheral access is part of this fix.
The complete four-DTB bundle and boot format stay the same. Only the init
ramdisk and trial identity change.

Run the regression with a native BusyBox executable:

```sh
python3 tests/acpm-init.py tools/acpm-init.sh --busybox /path/to/native/busybox
```

The test runs the actual shell script under BusyBox ash, relocating its
paths into a temporary tree. Mount/uname/sleep are modeled, kmsg is a FIFO,
and console is unavailable via EISDIR. That is a sink regression model,
not an ENODEV reproduction or target PID1 proof. The old stage32 init loses
all three expected records; the repaired script delivers init, capture and
heartbeat records. Pipeline tests feed those emitted records through the
unchanged observer with a synthetic kernel/ACPM transcript.

One stage33 RAM boot passes the exact runtime acceptance gate. Host capture
stops at 14.123 s after receiving init, capture and heartbeat records; the
heartbeat reports target uptime 1.77 s and the exact reused kernel release.
Watchdog arm/first-feed and both descriptor frames pass. There is no captured
panic/reset. The initial-console warning is still present: the kmsg sink
successfully reaches earlycon despite console tty unavailability.

The two samples again contain 16 descriptors at 705/808 ms, table 0x9224.
All 288 words per sample match one another and the stage32 observations.
This is short bounded init/descriptor qualification, not sustained runtime,
a full watchdog period, firmware coherence or Mobile NixOS stage1 proof.
Stage32's incomplete result, image and capture remain unchanged.

The new RAM image is 5,730,304 bytes, SHA256
2f6989e629b0b0b955196eb43e02f01f8709e3e01c1e1aa13badc041edf2235d.
Independent reconstruction verifies its exact bytes, init source and reused
kernel/DTB. There was one ADB entry (timeout followed by observed Fastboot)
and one successful fastboot RAM-boot submission; no mutation retry.

Owner was told to detach on the stop cue and use physical Fastboot/Start
with the jig detached. ADB at 2026-10-26T17:49:29Z verifies
GrapheneOS 2026102101/B, boot complete, with unchanged bootloader/radio;
owner reports the phone unlocked. Latest reset properties are kernel_panic
and kernel_panic,bug. Their origin is outside the captured window and
unattributed; bounded unprivileged pstore access was denied. This verifies
the return, not a crash-free recovery sequence or panic cause.

Owner subsequently reports another 2–3 reboots after the watchdog reset
before reaching GrapheneOS. That is an observed recovery loop, not a
measured kernel identity/timeline for each restart. It could explain the
latest panic reason but does not attribute it. A future controlled return
through physical Fastboot/Start before watchdog expiry, with the jig
detached, can separate that path from watchdog-led recovery.
For future trials keep the 45-second owner fallback, reconnect only after
the actual GrapheneOS lock/home screen is up and unlocked, and verify the
exact B/build/firmware cohort. Automatic recovery remains unqualified.

Next toward USB2/RNDIS: an explicit Zuma transport profile must handle the
measured six queue channels, ten buffers, SACPM channel14, mailbox/clock/IRQ
ownership, child policy and uncertain completion. Offline arithmetic on the
stage32 queue descriptors finds aligned/bounded index and payload ranges
without mutual/header/table overlap; buffers and indirect spans are excluded.
The vendor-derived observed polling mask0x4797 differs from generic0xffff,
so channel admission alone cannot establish interrupt ownership. The generic
mailbox controller writes its mask during provider probe, before clients
necessarily validate descriptors; client admission guards cannot gate that
side effect. See
[acpm-descriptors.md](acpm-descriptors.md). PMIC and board power owners still
precede PHY/glue/core activation.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-init-33/`.

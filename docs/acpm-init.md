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

Hardware acceptance remains pending. One fresh coordinated RAM boot must
require the new init/capture markers and heartbeat alongside descriptor
framing, kernel identity and watchdog activity. Keep stage32's incomplete
result, image and capture unchanged. Use the 45-second owner detach fallback
and physical Fastboot/Start with the jig detached; verify GrapheneOS B after
return before closing the trial.

Next toward USB2/RNDIS: an explicit Zuma transport profile must handle the
measured six queue channels, ten buffers, SACPM channel14, mailbox/clock/IRQ
ownership, child policy and uncertain completion. See
[acpm-descriptors.md](acpm-descriptors.md). PMIC and board power owners still
precede PHY/glue/core activation.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-init-33/`.

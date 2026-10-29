# Stage73: bounded boot_a write and restoration

Stage72 saved the full inactive `boot_a` and its original 64 KiB prefix;
GrapheneOS B returned. Preserve those durable files in the stage72 artifacts.
Stage73 ran on 2026-10-29 under its separate exact image/range approval. RNDIS,
HTTP, authenticated SSH and PTY passed, but preflight stopped before launching
the C writer: `CONFIG_SWAP=n` omits `/proc/swaps`. The terminal result was
before=1/transaction=-1/after=-1, with no writer-begin or write admission. This
does not qualify writes or restoration. GrapheneOS B returned and was verified
at18:27:39Z with the same build/firmware. That boot approval is consumed.

The native kernel retains normal block RO and enables a default-off raw-SCSI
exception only for LUN0, native4096 LBA `[153478,153494)`: the first64KiB of
`boot_a` (`sda13`, start5121227824, size512131072). Exact WRITE16 and explicit
whole-LUN SYNC10 are the only added commands. Four conservative admissions
per pattern/restore write and flush batch include HOST_BUSY, mapping failure
and redispatch: at most eight writes and eight whole-LUN flush admissions.
Global built-in state survives reset/reprobe and cannot rearm in the same boot.

PID1 starts one local worker before networking. It requires four native4096
LUNs,62 partitions, unique exact boot_a/LUN/controller/driver/devt geometry,
all block nodes RO, no holders/storage mounts/swap, the baked original prefix
digest and a fresh direct full64MiB hash matching the accepted backup. The
producer refuses to start its write after60seconds of boottime; the existing
watchdog feed window is600seconds.

The repaired preflight reads the running kernel's `/proc/config.gz` and requires
exactly one enabled or disabled `CONFIG_SWAP` setting. Disabled swap requires
the table to be absent; enabled swap requires the exact empty header. Missing,
invalid, duplicated or contradictory configuration, malformed tables and active
swap all fail before the full-partition read. Kernel `IKCONFIG_PROC` and packed
BusyBox `zcat` are prerequisites. Tests now include the actual disabled-swap
profile instead of always inventing a swaps header.

One O_RDONLY whole-LUN descriptor remains open for the entire synchronous
SG_IO sequence: original-prefix read/compare, deterministic XOR-a5 pattern
write, checked SYNC10, read/compare, original write, checked SYNC10 and final
read/compare. The worker then requires a fresh direct full-partition hash to
match the original backup. Any earlier error remains a failure even if restore
succeeds. Status, residual and sense checks are mandatory; ioctl zero alone
does not pass. No userspace retries occur.

SSH waits for the worker's atomic terminal result before generating its host
identity or starting Dropbear. Parent HUP/INT/TERM do not release the foreground
producer; the C producer treats its own abort signal as a request to restore
after the current ioctl returns. Bounded command records remain in RAM until
the sequence returns, so blocked diagnostics cannot delay restoration. Ordinary
boot_b reads remain read-only and do not create another raw producer.

The kernel constrains CDB, geometry and admission count; it neither authenticates
payload bytes nor enforces producer identity. Its phase protocol assumes one
exclusive producer with one outstanding synchronous ioctl. Host timeout,
SIGKILL or SSH loss does not establish kernel-command retirement. There is no
guarantee of restoration through power loss, hung error recovery, device failure
or exhausted admission budgets. Keep the durable original backup and GrapheneOS
B; do not reset an in-flight worker merely because host observation expired.
Explicit flush/readback does not qualify power-loss durability.

Software controls exercise the actual C, including failed commands that already
modified disposable RAM, interruption, short/status/sense failure, stale original,
blocked output and no userspace retries. Actual shell tests cover fresh hashes,
identity, lifetime/replay and delayed SSH. Native ARM builds and packed-image
checks remain distinct from phone evidence. Two independent review findings
(blocked diagnostics and a missing final abort recheck) were fixed with failing
then passing regressions.

The host also retains a bounded mode0600 `ufs-prefix-read.private.json` with the
completed SSH read's exit/stdout/stderr before validation, including an absent
transaction file after preflight failure. This is explicitly unvalidated
diagnostics; all parser, UART, identity, deadline and acceptance checks still
apply. It cannot start, cancel or restore the producer.

Artifacts: `~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-bounded-write-73/`.
The source repair and next replacement-initrd preparation are in
`~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-bounded-write-74/`.
The next image can reuse the qualified raw kernel/producer/runtime cohort73,
but its new image/action bindings require independent review and fresh approval.
No GPT, userdata, slot, firmware, modem or eUICC change belongs in this experiment.
Successful hardware qualification would lead to repeated block I/O/error testing,
then the reviewed Android/Linux split and LUKS2/Mobile NixOS stage1/stage2 work.

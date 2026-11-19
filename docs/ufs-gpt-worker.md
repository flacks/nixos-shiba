# Original GPT transaction worker

See [header-first GPT expansion](gpt-header-first.md) for the separate
forward transaction core and its check-only profile.

This experiment rewrites the four original 4096-byte blocks that the reviewed
32 GiB Android proposal would later change. It retains the original geometry.
It does not apply the proposal, shrink F2FS or install a root filesystem.

The default-off `SHIBA_UFS_GPT_TEST` kernel profile keeps every normal block
disk read-only. Its privileged `shiba_gpt_write` grant requires the original
userdata partition 34 and exact controller, LUN, sector and capacity checks;
partition 35 must be absent. Enabling is one-use. Disabling consumes the grant
and cannot cancel an already admitted command. Counters and consumption survive
controller reset/reprobe until a fresh kernel boot.

Before DMA the profile admits only passthrough, no-option, one-block WRITE(16)
at native LBAs 62436348, 62436351, 3 and 1, in that order. Each step has four
write and four all-zero SYNCHRONIZE CACHE(10) admissions including redispatch.
First flush closes that step's writes. Maximum admitted payload is 64 KiB,
with 16 whole-LUN flush admissions. These are ceilings, not a guarantee that
all requests reach the device. CDB admission does not authenticate bytes, prove
completion or exclude another privileged producer.

The worker owns one synchronous SG_IO stream. It accepts no command arguments
and requires the fixed diagnostic cohort and kernel release. It requires
CAP_SYS_RAWIO and CAP_SYS_ADMIN, a fresh kernel, and a root-owned 0700 RAM
directory at `/run/shiba-gpt-original`. The private `originals.bin` asset is the
24 KiB original primary snapshot followed by the 20 KiB backup snapshot. It must
be a single-link, root-owned 0400 regular file on RAM storage. The worker checks
its held-file identity and source-pinned SHA256 values. No raw metadata belongs
in the Nix store, Git, argv or diagnostics. The packet producer remains host-only.

Before requesting the grant, the engine reads and compares the complete pair
twice and repeats the device/configuration/idle preflight. One synchronous
original-block write, checked whole-LUN flush, raw readback and untouched-copy
comparison follow for each step. Final reads must match both complete originals.
The successful stream has 22 SCSI commands: 14 reads, four writes and four
flushes. It has no userspace command retries or asynchronous recovery stream.

Every syscall and SCSI status, sense length and residual must indicate complete
success. An error or mismatch stops further device commands. Cooperative
cancellation is checked after payload copying and before submission; it cannot
cancel or retire a command already admitted. The admission deadline is checked
again after each preflight child retires, and shell metadata producers must
return success as well as the expected content.
After synchronous retirement the worker attempts to close the grant, including
when enabling returned an uncertain result. Diagnostic records remain bounded
in RAM and are printed after owned descriptors close. A failed request can have
changed media; `needs_recovery` explicitly preserves that uncertainty. A final
readback or close failure cannot report success.

Host checks execute the actual kernel predicates, grant, transport wrapper and
C engine with modeled kernel objects and RAM media. They cover command/error
boundaries, corrupted reads, cancellation, exhausted budgets, SCSI completion
fields and private-file refusal. Preflight tests execute the actual BusyBox
shell with modeled sysfs/proc and device-node metadata. These checks do not
qualify real kernel locking, controller reinitialization, power loss or firmware
GPT selection.

Native worker packaging, native kernel configuration/objects/Image, the image
and asset delivery path, and a reviewed surviving-copy recovery procedure are
separate gates. No hardware test or partition write follows from this source.
Do not boot Android on an uncertain GPT. The eventual proposed-layout
transaction also needs Android boot quarantine and deliberate userdata
recreation; the ordinary watchdog return does not cover a partially committed
smaller GPT copy.

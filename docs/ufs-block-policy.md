# Bounded ordinary-block policy for Shiba

The raw-SCSI milestone passed in [stage74](ufs-raw-write-stage74.md): the fixed
boot_a prefix was patterned, flushed, compared and restored, with the original
full partition hash verified afterward. Stage73 had stopped before its writer.
This normal-block policy is the next separate qualification boundary; its
source tests do not establish writable-block hardware support.

The initial UFS option coupled the RAM DT adapter to software read protection.
Turning it off would remove the qualified controller/PHY topology. The adapter
now builds under hidden `SHIBA_UFS_HANDOFF`, selected only by an explicit access
policy. The same switch activates the pre-DMA transport guard on the exact
`google,ZUMA SHIBA` root. Shared hidden eligibility preserves the existing
hardware/debug prerequisites and the exclusions for crypto, SG and BSG.

| Configuration | Disk presentation | Transport data policy |
| --- | --- | --- |
| No handoff policy | Upstream behavior; no Shiba RAM UFS adapter | No Shiba filter |
| `SHIBA_UFS_READ_ONLY=y` | Existing software RO | Existing read/initialization allowlist |
| RO plus `SHIBA_UFS_PREFIX_WRITE_TEST=y` | Existing software RO | Existing exact raw WRITE16 and SYNC10 budgets |
| `SHIBA_UFS_BLOCK_WRITE_TEST=y` | Exact LUN0 uses normal physical WP/cache probes; other disks remain RO | Bounded normal WRITE10/16 plus SYNC10/16 |

The new option defaults off and cannot coexist with the legacy RO profile or
its raw-write option. It requires built-in UFS core/host/PHY/sd. The built-in
global policy state cannot rearm on controller reset, unbind or reprobe.

## Exact ordinary-block boundary

Both `sd` and the transport wrapper check the same controller identity:
compatible `google,zumapro-ufs` at `/shiba-ufs-handoff/ufs@13200000`.
`scsi_add_host(hba->host, hba->dev)` establishes `host->dma_dev` as that device
for the `sd` check. The exemption additionally requires LUN0/native4096. Physical
MODE SENSE write protection still applies. An unavailable/incorrect identity
does not receive the exemption.

Only native interval **[153478,153494)** may be written: the first64KiB of
the backed-up boot_a, start5121227824. Every WRITE10/16 must have a nonzero
count wholly within that interval, exact `count*4096` payload, data-to-device
direction and zero group/control/protection/options except optional FUA. This
supports native-sector splitting and the ordinary `sd` command selection.
Discard, WRITE SAME, zeroing, atomic/security commands and all other unlisted
forms remain rejected before hold/map/DMA. The future worker must use ordinary
direct writes; it must not invoke those unsupported block operations.

LUN0 and its partition nodes, including partitions outside the approved extent,
can appear writable. This is deliberately a transport range guard, not a
per-partition RO implementation. Writes to GPT, GrapheneOS B, userdata and every
other physical extent still fail at the command boundary. No filesystem should
be mounted in this diagnostic environment.

Each of two phases reserves64 native-block admission units:256KiB of queued
payload and at most64 command admissions per phase. A full64KiB command consumes
16 units; a4KiB split consumes one. Redispatch/HOST_BUSY/map failure can consume
additional units even without a command reaching the wire. Total limits are
128 units/512KiB of admitted payload and at most128 write admissions, not a
guarantee of any particular number of actual device writes. Four whole-LUN
flush admissions are separately reserved for each phase, eight in total.

An all-zero SYNCHRONIZE CACHE10/16 with no payload/data direction is the only
allowed flush. The first flush after a write opens restoration; a flush after a
restoration write closes further writes. Flush redispatches stay in the same
bucket. Invalid requests do not consume or change state. Exhausting pattern
capacity does not consume the restoration reservation.

## Required future worker contract

This policy alone does not enforce exclusive ownership or identify original
versus pattern bytes. Reuse stage73's PID1-before-networking ownership, fresh
geometry/full/prefix hash gates, durable backup binding, one-use RAM state,
buffered diagnostics, terminal-result publication and delayed SSH.

The next producer must use synchronous **O_DIRECT** writes, without buffered,
mapped, async, O_SYNC/O_DSYNC or preflush I/O, and wait for every submitted write
to retire before entering the next phase. Do not infer retirement from a host
deadline, SSH loss or a signal. The normal direct block path waits for bio
completion; a stuck transport/error handler can still prevent return.

Require an explicit checked synchronous whole-LUN SCSI flush after each completed
write group, even after `fdatasync`/`fsync` succeeds. `sd_set_flush_flag()` can
clear WRITE_CACHE when WCE is false; `blkdev_issue_flush()` can then complete
without submitting a SCSI command. Such success does not open the restoration
bucket. Do not force a synthetic WCE value. The old RO profile also forcibly
clears WCE before printing its cache report, so that log is not evidence of the
physical cache state.

The worker must compare the pattern, restore original bytes despite an earlier
possible write failure, explicitly flush, compare the original prefix, and
verify the complete original64MiB boot_a hash. Preserve every earlier failure
in the terminal result. Multiple producers, premature flushes, concurrent
restoration or reuse after a final flush violate this contract. Power loss,
device failure, budget exhaustion or stuck error handling can prevent restore;
flush/readback does not qualify power-loss durability. A separate rollback
flash always needs its own concrete approval.

## Verification and next boundary

Run against the kernel feature worktree:

```text
python3 tests/ufs-handoff-policy.py /path/to/linux-shiba
python3 tests/ufs-block-policy.py /path/to/linux-shiba
python3 tests/ufs-block-disk-policy.py /path/to/linux-shiba
python3 tests/ufs-block-cdb-path.py /path/to/linux-shiba
python3 tests/ufs-read-only.py /path/to/linux-shiba
python3 tests/ufs-prefix-policy.py /path/to/linux-shiba
```

The handoff test additionally requires `kconfiglib` from the pinned nixpkgs
Python environment. Tests execute actual C guards, actual `sd` WP handling and
actual WRITE/flush constructors/selection under host UBSan. Storage Kconfig is
parsed with modeled external prerequisites; OF and MODE SENSE are modeled I/O.
Caller placement/controller ancestry checks are static. These boundaries do
not replace native full-kernel normalization/compilation or phone evidence.

RED/GREEN and review evidence lives under
`~/Sources/linux/pixel8-shiba/artifacts/ufs-normal-block-policy/`.
The [stage75 worker](ufs-normal-block-stage75.md) implements the synchronous
producer and observation contract. Integrate reviewed source before native
Pyrocene/ccache qualification, then review an exact next image. Its boot/write
scope needs fresh approval; stage74 approval has been consumed. Sustained
watchdog ownership, ext4/dm-crypt, initrd load fit, unlock strategy and an actual
Shiba Mobile NixOS system remain later boundaries.

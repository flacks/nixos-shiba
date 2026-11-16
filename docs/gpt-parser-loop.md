# Fixed RAM loop GPT parser control

`shiba-gpt-parser-loop` is a manual, no-argument helper for the accepted
`7.3.0-rc7-shiba-gpt-original1` Image. It requires real/effective UID 0,
`SHIBA_DEBUG_TRIAL=mainline-gpt-original-v1`, exactly one matching `shiba_trial`
command-line token and exactly one bare `gpt` token read from procfs. It rejects
`gpt=0`, duplicates, other cohorts and all arguments before RAM/device work.
The entry closes fd 3 first. It does not feed a watchdog, start a writer, call a
GPT grant, open UFS/SG or open any partition device.

This is an intact-media RAM parser experiment. `gpt` sets the kernel parser's
`force_gpt` globally; the helper cannot set it per loop. First target acceptance
requires `force_gpt=true`. No-force behavior belongs to the sibling's exact
Linux parser harness. This source slice does not change reboot policy or prove
watchdog retention. No phone, root, namespace, mount, real loop or production
entrypoint action was executed by its author.

## Immutable synthetic cases

The new emitter has one interface:

```sh
python3 -I -B tools/shiba_gpt_parser_cases.py --output "$TMPDIR/shiba-gpt-parser-cases.h"
```

The output header must not already exist, including a dangling symlink. Stdout
is a JSON build manifest containing generator/emitter/header hashes, complete
expected partition tuples and full-image hashes. It imports only the adjacent
`shiba_gpt_fixtures.py` after checking source SHA256
`3ecadc37dd83d534f38aac8ab7bfb11450848b24f5e12c2ee52de1527d4c2e14`.
No input-image/path, GUID override, apply operation or runtime asset path exists.

Every image is exactly 256 native 4096-byte LBAs (1 MiB), with 128 GPT entries and
fixed public synthetic GUIDs. The emitter copies the five metadata ranges
`[0,512)`, `[4096,8192)`, `[8192,24576)`, `[1028096,1044480)` and
`[1044480,1048576)`, verifies all omitted bytes are zero, reconstructs the full
image and checks its pinned hash. Equal byte arrays are deduplicated in the C
header. The helper does not implement another GPT algorithm.

| Fixed case | Kernel selection with `gpt` | Published partitions | Partition 35 start/size |
| --- | --- | ---: | --- |
| healthy | primary | 35 | 832 / 1112 |
| bad-primary-header | last-LBA backup | 35 | 832 / 1112 |
| bad-primary-table | last-LBA backup | 35 | 832 / 1112 |
| bad-backup-header | primary | 35 | 832 / 1112 |
| both-bad-headers | neither | 0 | absent |
| different-tables | primary | 35 | 832 / 1112 |

Start and size are Linux sysfs 512-byte sector units. The differing backup's
partition 35 has start 840 / size 1104; it must not replace the valid primary.
Partition number 35 comes from the sysfs `partition` attribute and is independent
of block minor numbering. The helper compares every published tuple and total
membership, and never opens partition devices.

## Owned RAM and loop lifecycle

The fixed parent is `/run/shiba-gpt-parser-loop`. `/run` must be a root-owned,
non-writable-by-group/other tmpfs directory. The parent must be newly created
with mode 0700; any existing path/symlink refuses before adoption. An exclusive
empty mode 0400 `once` file remains there for the rest of the boot, including after
success. `ram` is a fresh child mount point. The helper mounts only tmpfs there,
with exactly 16 MiB and `nodev,nosuid,noexec,mode=0700`, and checks the mounted
filesystem, size, flags, owner/mode and held/path identity before data writes.

Only one fresh exclusive mode 0600 `image.bin` exists at a time. Before each sparse
`pwrite`, the helper verifies regular-file type, root owner/group, mode, one
link, exact size, tmpfs device and held/path inode identity. It truncates the
fresh file to 1 MiB, writes exactly five compile-bound spans, changes it to mode 0400,
closes the writable fd and reopens/validates it read-only. Normal totals are six
logical MiB and 248,832 `pwrite` bytes; partial writes fail without retry. No data
`write`/`pwrite` targets a device fd. Status output accepts only existing
pipes/sockets, tty/console/PTY character classes and `/dev/null`; it refuses
regular files, block devices and other character devices. Tty/console output
is intentional. Parent collection should use the existing SSH pipe or PTY.

Before any ordinary device open, the helper queries the fixed path with
`fstatat(AT_FDCWD,...,AT_SYMLINK_NOFOLLOW)` and validates type, root owner and
`rdev`. `/dev/loop-control` must be char 10:237; the returned free loop index is
bounded 0..4095, and its node must be block major 7 / minor equal to that index.
Symlinks and mismatched nodes refuse without an ordinary open. The post-open
check must match the same type, owner/group, mode, device/inode and `rdev`.
The loop fd is read-only/exclusive. An occupied loop or failed atomic configure,
including `EBUSY`, is never detached or adopted. Exactly one `LOOP_CONFIGURE`
request uses block_size 4096 and `READ_ONLY|PARTSCAN|AUTOCLEAR`, offset 0 and
size limit 1 MiB. Before reading sysfs, `LOOP_GET_STATUS64` must match the held RAM
file's device/inode, loop number, flags and limit; `BLKROGET=1`,
`BLKSSZGET=4096` and `BLKGETSIZE64=1048576` are also required.

Only `/sys/devices/virtual/block/loop<index>` and its canonical partition
children are inspected. Nofollow fd-relative opens and sysfs type checks cover
`partition`, `start` and `size`. Enumeration is bounded to 512 entries and 35
partitions. It does not use class symlink traversal or global block discovery.

Cleanup rechecks backing identity before requesting `LOOP_CLR_FD`. The request
is not retirement proof: the held loop fd must close, the fixed observer path
must pass the same metadata-first checks and match the original node identity
before an ordinary open, and the fresh exclusive observer must match both
identities after opening. It must report `LOOP_GET_STATUS64 -> ENXIO`, and its sysfs must
contain no partitions. The observer must then close. Only after this proof may
the held RAM fd close, its unchanged owned file be unlinked and the exact owned
tmpfs be normally unmounted. No blanket detach, lazy/forced unmount or retry
exists. Any uncertain backing/retirement/path/cleanup preserves RAM state,
stops later cases and emits only a fixed stderr refusal. Fixed bounded JSON
status/counters are emitted after all owned fds retire on known paths. The once
marker and private parent are retained, so a second invocation cannot repeat a
consumed attempt.

Signals INT/TERM/HUP only set a cooperative flag. Work stops at bounded checks,
while cleanup continues without abandoning owned resources because of another
signal. The monotonic work budget is 30 seconds and there is no userspace
retry. This does not promise to cancel a blocked kernel ioctl or bound the
kernel's cleanup duration. A whole phone reset is the fallback for uncertain
RAM state; no reset is invoked automatically. Minimal init/operator policy must
exclude competing loop users. These checks provide no atomic exclusion against
arbitrary privileged actors replacing devices, paths or mounts.

## Exact kernel semantics and current capability

The inspected Linux commit is
`2f4e509e7de57bdc30f55d68fb8fd2c6267e1cd0`:

- `drivers/block/loop.c`, SHA256
  `ab346496caa69c5f13c0eab08d0221edb661a68c33b3c6289313db5e42fb7be3`:
  lines 439-449 scan synchronously but log scan errors; 1005-1125 configure
  atomically then scan; 1212-1243 clear sets autoclear/rundown; 1139-1209 actual
  last-close cleanup removes partitions before publishing `Lo_unbound`.
- `include/uapi/linux/loop.h`, SHA256
  `171a2fbdeaee75052279bddfed149cee599a8e9cb94f753b4ba5c5da19ba8324`:
  atomic configure structure and supported flags/ioctl numbers.
- `block/partitions/efi.c`, SHA256
  `b348acd18893a9839da2f9f0ee9ddaf380be519fb9dbfc62803229ce4be96576`:
  lines 93-104 make bare `gpt` enable the retained `force_gpt` variable.

Accepted config SHA256
`8abc84bfd0cd71b02ee26ea104e0cb2ec8be414141ee0b74a4356f8406b977c7`
already has `BLK_DEV_LOOP=y`, minimum count 2, `EFI_PARTITION=y`, tmpfs, sysfs
and procfs; MSDOS partition parsing is disabled. No new Image/kernel is needed
for this parser helper. The separate image/packet must supply correct device
nodes through its normal `/dev` setup; this helper never creates nodes.

## Focused verification and limits

```sh
python3 -I -B tests/gpt-parser-loop.py --evidence "$TMPDIR/gpt-parser-loop-check.json"
```

Use a fresh evidence path. The runner uses normal shell-free native compiler
and Python argv (`$CC` or `cc`, current `sys.executable`), with no RTK dependency
inside subprocesses. Local tool-shell invocations remain RTK-prefixed. It emits
the header, verifies six complete image roundtrips and five emitter refusal
controls, runs 58 actual-C syscall-adapted entry/lifecycle scenarios under UBSan,
rejects 19 deliberately unsafe actual-C mutations, and compiles the genuine
production entrypoint without executing it. Initial RED controls observed the
exact-cohort and full-session assertions fail against refusal-only stubs before
their implementation. A metadata-first RED control also reproduced the original
ordinary open of a wrong control node before refusal. Current controls require
zero ordinary opens of wrong control/loop/observer nodes and reject changed
post-open identity before any ioctl. Maintained mutation records name the caught assertion.

All effectful C boundaries are replaced in the host/native test translation
unit. Real C control flow, flags, byte buffers, budgets and ownership decisions
are exercised; uid/filesystem/stat/sysfs/loop/clock/signal completion and
retirement are modeled. There is no real host positive loop, mount, namespace,
physical media or production main execution. The sibling's unmodified pinned
Linux parser harness establishes source parser selection. Real ARM kernel loop
publication, node delivery, sysfs visibility, block geometry and retirement
remain a separately reviewed and explicitly approved intact-media phone test.
No successful parser case authorizes GPT writes, surviving-copy repair or reset
retention claims.

# ACPM asynchronous consumers — 2026-10-27

Stage48 maps saved descriptors to reference consumers. Four of the seven
nonpolling channels have identifiable notification callbacks; three remain
unresolved. This is an offline source/snapshot result. The kernel is unchanged,
the bounded profile stays inactive, and no phone operation was performed.

| Saved ID | Raw length | Reference association | Receive work / remaining question |
| --- | --- | --- | --- |
| 3 | 0 | No matching DT client property | Owner mask 0x10; role unknown |
| 5 | 0 | No matching DT client property | Owner mask 0x4; real buffer offsets, role unknown |
| 6 | 16 | No matching DT client property | Owner mask 0x4; payload and producer/lifecycle unknown |
| 11 | 0 | `/slc-acpm/async` | SLC partition changes; callback issues synchronous PT_CHECK IPC, registration version-gated |
| 12 | 0 | `/acpm_ipc` | Firmware log notification; drains separate log rings |
| 13 | 0 | `/aoc@17000000` | AoC reset completion; related AoC source sets state and wakes a waiter |
| 15 | 0 | `/acpm_tmu/async` | Thermal state notification; separately locates and validates GOV_DBG shared state |

All seven saved descriptors are TYPE_BUFFER. IDs3/11/12/13/15 have base offset1,
zero index offsets and zero message length. These values must remain opaque:
they are not valid sequence queues and do not authorize dereferencing offset1.
ID5 also has zero message length but real buffer offsets. IDs5/6 share owner0x4;
PMIC queue2 has owner0x8. Owner bits do not establish a common protocol. Missing reference
properties do not establish that a channel is unused or safe to ignore.

The polling TYPE_BUFFER channels are also unresolved: IDs7/8 have raw length2
(7 is late-init), while ID14 has length16 with SACPM set. Vendor buffer APIs
report byte lengths. In particular, `memcpy_align_4` warns for length2 and copies
zero bytes after shifting the count right by two. Reinterpreting this as two
32-bit words would invent an ABI. Late-init queues0/9/10 are not admitted by
this map; existing restricted poll queues1/2/4 remain a separate path.

## What the source establishes

Vendor `dequeue_policy` copies a TYPE_BUFFER then releases rx_lock before
calling consumers. It neither reads queue indices nor publishes RX rear.
The ordinary queue branch invokes callbacks inside rx_lock, advances rear,
and rereads front after each message. Its loop has no finite work guarantee
when firmware continues producing.

The four identified callbacks ignore cmd and size. The actual log, AoC and SLC
callbacks compile and execute with NULL/zero payload in the host model; thermal
is source-inspected only. Their other operations are distinct from payload
delivery and remain unported. SLC explicitly expects thread context and may
wait in synchronous IPC. It cannot be copied into the atomic mailbox client
callback (`include/linux/mailbox_client.h`) or executed under the bounded ACPM
raw lock. A future mainline path needs deferred consumer work, bounded capture
and rescan, retained notification state across W1C, retirement and teardown.
The saved zero-size descriptors alone do not prove that notification coalescing
or a particular acknowledgement order is safe.

Thermal setup finds GOV_DBG, checks its size/version, and separately enables
governor behavior before relying on notifications. SLC registers its async
callback only after a version query succeeds. AoC registers its callback from
the AoC DT node; the pinned Kbuild includes aoc_v1 for CONFIG_SOC_ZUMA. No stage48
evidence establishes that these consumers are currently bound, their shared
buffers coherent, their firmware lifetimes stable, or their IRQs Linux-owned.

## Provenance

Descriptors: stage33 saved capture, not a new live read.
`tests/fixtures/shiba-acpm-descriptors.json` SHA256
e0d9bb75ee3e0583028a31267136d31a9ba9430dc50e177019c5e2ef14c4191f.
Its capture SHA256 is
a4addcc041bffecf7da81bf74fa00330ab11c617b1f28766eee69ce7e1d847de.
The polling bitmap 0x4797 and nonpolling complement 0xb868 are observations,
not interrupt-mask authority or an active profile selection.

Reference DT: decompiled GrapheneOS2026100601
`artifacts/early-boot/shiba-b0-b1-ipop-mp1.dts`, SHA256
676cfcae87eb4f81ef3cde406d0751fa95a311b4195ea0d1b285dcbc66964bd9.
This is not the last verified running GrapheneOS2026102101 image.
`tests/fixtures/shiba-acpm-consumers.json` records all fifteen channel-property
sites, callback associations, line references and the provenance limit.

Pinned primary sources, not proven installed-GrapheneOS binary matches:

- [Google soc/gs 057ab18a9cc0e318538b419eafc565a7fbe1d320](https://android.googlesource.com/kernel/google-modules/soc/gs/+/057ab18a9cc0e318538b419eafc565a7fbe1d320/):
  acpm_ipc.c:351–415,486–568,946–1010,1127–1180;
  acpm.c:257–272; slc_acpm.c:157–241,288–299;
  exynos_acpm_tmu.c:915–941; gs_tmu_v3.c:650–730,5434–5460.
- [Related AoC cda4de7727f019dd432f5ad0748d7e025069e362](https://android.googlesource.com/kernel/google-modules/aoc/+/cda4de7727f019dd432f5ad0748d7e025069e362/):
  aoc_v1.c:58–68,211–231, aoc.c:2741 and Kbuild.

## Reproduce the offline checks

From this repository:

```sh
python3 -B tests/acpm-descriptor-map.py
python3 -B tools/acpm_descriptor_map.py \
  tests/fixtures/shiba-acpm-descriptors.json \
  tests/fixtures/shiba-acpm-consumers.json
python3 -B tests/acpm-vendor-buffer.py \
  /home/jean/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-async-map-48 \
  --output-dir /tmp/shiba-vendor-buffer-new
```

The output directory must not already exist. The C harness verifies source
hashes before extracting actual vendor functions. It tests65 buffer lengths
(0–64),1218 finite static queue fixtures, and the small log/AoC/SLC callbacks
under UBSan. Locks, indices, log work, wakeups and the SLC check are modeled;
it does not execute the SLC IPC loop or thermal callback. Compilation uses
Wall/Wextra/Werror with unused-parameter and sign-compare exceptions for the
unchanged vendor functions. It is host compilation, not native ARM qualification.
The mapper has behavioral RED/GREEN coverage for classification, malformed
encoding, reference binding, CLI output and boolean payload annotations, plus
geometry/lifecycle and subword negative controls. It always reports activation,
live ownership and MMIO permission as false.

Evidence and pinned raw sources:
`~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-async-map-48/`.
Inherited kernel source/native qualification remains stage47 at
427c0b61c9eb485abddc8680a231e1e47f093092; no kernel build is needed for this
offline-only change. Production pin/config/lock/build recipes are unchanged.

## Next driver work

Resolve IDs3/5/6 using bounded firmware plugin/name and buffer-directory
observations, rather than owner-bit guesses. The vendor framework header has
plugin and named-buffer lookup paths, but the saved descriptor table does not
contain that information. A future observer must bound offsets, counts, names
and linked-list traversal and avoid arbitrary payload dumps.

Then establish per-consumer deferred notification handling, lifecycle and
teardown before an aggregate receiver can own every nonpolling source. Firmware
quiescence/restart, SRAM visibility versus W1C, numeric board work caps, IRQ-mask
authority and sustained physical APM clocks/domains remain prerequisites for
binding. The nominal five-second boot clock does not meet that contract.
PMIC rails19/9/8, HSI0, repeater reset/supplies, PHY/glue/DWC3 and DMA/IOMMU
still follow on the path to USB2/RNDIS.

Previous: [controller retirement](acpm-retirement.md).

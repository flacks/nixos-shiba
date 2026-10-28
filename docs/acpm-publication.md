# ACPM checked index publication

Stage63 adds readback checks for AP-written queue indices in the inactive
bounded ACPM profile. The fixed boot-handoff PMIC canary is separate; no Zuma
compatible, board binding, boot image or device action is added here.

| Path | Order before protocol progress | On readback mismatch |
| --- | --- | --- |
| TX | Copy payload, write front, read front, then current request doorbell | Return EIO, no current request doorbell |
| RX | Capture response/cache, write rear, read rear, then capture success | Return EIO, no successful caller copy/release |

One helper performs one write and, for the bounded profile, one readback under
the existing controller RX raw guard. Mismatch latches the existing first
controller error. There is no retry, repair, rewind, sequence reclamation or
automatic reopening. Later requests on sibling channels reject before queue
MMIO. A cached completed prefix may remain in RAM but is unavailable to waiters
after retirement. A write can have applied even though its readback mismatches;
neither the index nor the sequence state is rolled back.

Legacy NULL profiles keep write-only publication. This change does not revoke
an already returned success or prevent a different already-published request
from ringing after retirement; that existing uncertain-effect boundary remains.
The capture API propagates publication failure directly, which a future IRQ
consumer must check before acknowledging. No ACPM aggregate IRQ consumer is
bound by this patch, and no W1C behavior is changed.

## What is tested

The baseline actual-C replay reproduces TX success/one doorbell after a dropped
front write, and RX success/caller payload after a dropped rear write. These are
modeled faults, not newly observed Pixel hardware failures.

The 3,787-case UBSan fixture covers every q2..16 ring position, accepted and
dropped writes, applied writes with stale/invalid observations, request and
no-response forms, zero-to-four-word response caches, direct capture errno
propagation, no retry/rollback, sticky first error, sibling-channel rejection,
empty rings and unchanged legacy behavior. TX response waiting is a modeled
boundary; RX capture/dequeue and controller retirement execute actual C.

```sh
python3 tests/acpm-publication.py /path/to/linux
python3 tests/acpm-retirement.py /path/to/linux
python3 tests/acpm-mailbox-lifetime.py /path/to/linux
```

Retained actual-C checks pass: transfer 563, headroom 40,774, cached RX 7,044,
atomic RX 1,628, retirement 216, actual mailbox core/provider/client lifetime 22.
Independent review replays these and rejects compiled skip-readback and ignored
RX-result mutations. Checkpatch has no errors, warnings or checks.

Native Pyrocene qualification passes for kernel commit
`a8c633e5e5424d8a189df7109a42249cadfc115c`, release
`7.3.0-rc7-shiba-acpm-pub1`: full Image/vmlinux, five AArch64 modules, MODPOST,
required exported symbols and all 79 requested settings. The changed
`exynos-acpm.o` is AArch64 and its recorded compiler command contains `-Werror`
and the verified persistent-ccache wrapper. Local jobs were disabled; cache hit
counts were not measured. The qualification keeps PM_SLEEP enabled without
requesting the incompatible PINCTRL_ZUMA setting; the strict validator is
unchanged. No SHIBA diagnostic is selected.

The build derivation is
`/nix/store/xh83y09zp9f9bcjl6s4wwxkkc40vnf7x-shiba-acpm-publication-kernel-7.3-rc7.drv`.
Image size is 7,262,216 bytes; SHA256 is
`6fc67b8fbb508daed2411a2f7d63331ebd53bad042d5a637d115353d6b951602`.
`native-result.json` in the evidence directory retains output/module/object
identities. Production input bytes and the production kernel derivation remain
unchanged. This is compile/link qualification, with no Android boot image or
hardware test.

## Remaining ownership boundary

Readback checks equality observed through the AP mapping. It is not a firmware
fence, coherence/atomicity proof, a physical memory-barrier qualification or a
bound on MMIO latency. It does not resolve external index writers, reset/reprobe
ABA, firmware power transitions, posted-write visibility to other agents or
interrupt-mask authority. Operation counts gain one read per bounded publication;
no measured IRQ execution budget is claimed.

Next is sustained Zuma APM clock/power ownership and complete asynchronous
queue/buffer handling, then a qualified transport binding. S2MPG14 LDO8/9/19
support is available in source; repeater 1.8 V/software RESETB remain unproven.
USB PHY/glue/DWC3/DMA-IOMMU still precede RNDIS. Production inputs remain pinned.

A separate review lead is conditional PREEMPT_RT support: aggregate mailbox RX
uses spinlock_t from a hard primary handler with IRQF_ONESHOT. That handler is
not force-threaded on RT, whose ordinary spinlock can sleep. No current RX
compatible is selected and no RT runtime reproduction was performed; this is
a follow-up for the RX profile, outside this publication change. The proposed
startup/stop race did not establish a defect: IRQ depth and core unregister
serialization already protect that boundary.

Previous: [S2MPG14 initial regulator provider](s2mpg14-regulators.md).
Private evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-acpm-publication-63/`.

Next: [mailbox receive IRQ locking](mailbox-irq-context.md).

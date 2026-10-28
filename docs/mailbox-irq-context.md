# Mailbox receive IRQ locking

Stage64 changes the inactive aggregate Exynos mailbox RX state lock to a raw
spinlock. The explicit primary handler is registered with IRQF_ONESHOT, so
`irq_setup_forced_threading()` leaves it in hard IRQ context on PREEMPT_RT.
Ordinary spinlock_t becomes a sleeping lock there; its irqsave suffix does not
disable hard interrupts. The original primary could therefore acquire a
sleeping lock, and task/thread holders did not exclude that hard primary through
the ordinary lock's IRQ suffix.

One raw lock now covers startup/shutdown, pending/fault state, primary/threaded
handler state and opt-in TX doorbells. All users use raw irqsave/restore. The
guarded operations are state changes, mailbox MMIO and disable_irq_nosync.
Client callbacks, IRQ enabling, synchronization and thread wakeup stay outside
the guard. There is no change to queue/ACK policy, W1C bits, mask ownership,
retirement, channel ABI or legacy TX-only profiles.

## Verification

The new actual-C fixture extracts the driver's probe/bind/primary/thread/TX/free
paths and the core's actual forced-thread selection function. The baseline
compiles, runs its non-RT cases, then fails when the RT hard primary acquires
the ordinary lock. With the conversion, all 80 cases pass under UBSan.

The model checks RT and non-RT operation across five RX bitmaps: idle and owned
status, mask loss, unexpected status, client rejection before/after ACK, TX
success/fault, sticky retirement and shutdown. MMIO checks require IRQ exclusion
and a raw interval on RT; callbacks require thread context outside that interval.
A control without ONESHOT proves that the extracted core function can force
the same primary into a thread. Distinct modeled C lock types reject mixed raw
and ordinary calls at compilation.

Retained suites pass: mailbox policy 132,245; RX lifecycle 131,213; actual
ACPM/core/provider lifetime 22; ACPM publication 3,787; retirement 216. The RX
lifecycle fixture includes synchronized callback-versus-free/destruction cases.
Checkpatch reports zero errors, warnings and checks.
Independent source review replays the new and retained suites and rejects a
compiled mutation that moves a client callback under the raw lock.

```sh
python3 tests/exynos-mailbox-irq-context.py /path/to/linux
python3 tests/exynos-mailbox-rx.py /path/to/linux
python3 tests/acpm-mailbox-lifetime.py /path/to/linux
```

Native Pyrocene qualification passes for the exact kernel commit below:

| Mode | Release suffix | Requested settings | Qualified result |
| --- | --- | --- | --- |
| Non-RT | shiba-mbox-irq1 | 79 | Full Image/vmlinux, five AArch64 modules, MODPOST/exports |
| PREEMPT_RT | shiba-mbox-rt1 | 80 | AArch64 exynos-mailbox.o only |

Both releases use 7.3.0-rc7. The changed objects are 12,120 and 12,128 bytes;
their recorded compiler commands contain `-Werror` and the verified persistent
ccache wrapper. Local jobs were disabled; hit counts were not measured. The
normal Image is 7,262,216 bytes, SHA256
`7af2516bbd63c9240a1626a39257ef62794e9eb4712ecf58a6eaa842ca01d324`.

Normal derivation:
`/nix/store/49p67hzbw4w0ilizgl674psnv7mlwdbp-shiba-mailbox-irq-normal-kernel-7.3-rc7.drv`.
RT object derivation:
`/nix/store/hf2p16mqv4065v4b2bmshcx0nczdifmr-shiba-mailbox-irq-rt-kernel-7.3-rc7.drv`.
The artifact directory's `native-result.json` retains exact output, source,
config, object and module identities. Production input bytes and the production
kernel derivation remain unchanged. No Android boot image or device test occurs.
RT has no Image, module link/load or runtime qualification here.

## Remaining driver work

IRQ chip, MMIO, scheduler and lock behavior are modeled. This establishes the
source-level context contract, not an observed RT kernel failure, an RT boot,
physical interrupt delivery or a latency bound. Raw locking does not make a
stalled MMIO access finite in wall-clock time. The future IRQ chip must support
disable_irq_nosync from this atomic context.

No Zuma RX profile or board binding is activated. Sustained independent APM
clock/power ownership, complete async queue/buffer consumers, firmware visibility,
IRQ-mask authority and reset/power-transition fencing remain before binding.
Then USB supplies/reset, PHY/glue/DWC3 and DMA/IOMMU still precede RNDIS.

Kernel source: `ac6ced046b1bc01027a9f91e22aae6467c65be81`.
Previous: [checked ACPM index publication](acpm-publication.md).
Private evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-mailbox-irq-context-64/`.

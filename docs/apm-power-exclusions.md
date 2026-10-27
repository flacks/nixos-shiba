# Retained APM power exclusions — 2026-10-27

Stage54 restricts the inactive retained APM mailbox-clock provider to a Linux
configuration without CPU idle or CPU hotplug, alongside its existing system-sleep
exclusion. Real Kconfig tests check that unsupported features resolve to `y`
while the provider cannot resolve to `y`. This is a prototype configuration
boundary, not a firmware fence or a claim that every excluded entry invokes the
channel 3 handshake.

## Why the restriction belongs in Kconfig

[EL3 peer53](acpm-bootloader-peer.md) identified a platform power-transition
finish path that writes all low 16 bits to AP INTCR0, requests channel 3 and
polls raw status exactly 8. Linux CCF, runtime-PM usage and an exclusive rate
reference do not coordinate that other firmware actor.

The retained provider already depended on `!PM_SLEEP`. That rules out supported
system sleep before this change; adding a `.prepare` callback would have been
redundant defense for forced configurations, not a demonstrated live fix.
The driver C remains unchanged. Its existing runtime-suspend refusal and
bound-lifetime input/domain/rate references remain intact.

The remaining selectable combinations allowed CPU idle or CPU hotplug with this
provider. Those mechanisms have no qualified EL3 mailbox handoff contract here.
The patch adds `!CPU_IDLE && !HOTPLUG_CPU` only to `SHIBA_APM_MAILBOX_CLOCK` and
updates its help. It leaves legacy clock drivers, other Shiba providers and
production configuration unchanged. Firmware-only entries and initial SMP
startup are not excluded by this policy.

| Configuration feature | Retained-provider selection |
| --- | --- |
| CPU idle, hotplug and system sleep all disabled | Provider remains selectable |
| CPU_IDLE=y | Provider excluded |
| HOTPLUG_CPU=y | Provider excluded |
| Both CPU idle and hotplug enabled | Provider excluded |
| SUSPEND=y / PM_SLEEP=y | Provider remains excluded by the existing dependency |

## Corrected hardware baseline

The exact stage49 normalized config SHA256
`094959a90f836e23de5b122f789c897e8f2594f1c3b70f71eeec38b60d3d12a1`
contains CPU_IDLE=n, HOTPLUG_CPU=n and SUSPEND=n, with ARM_PSCI_FW=y and PM=y.
The ordinary kernel paths enabled by those three configuration options were
therefore absent from that build. This does not establish that EL3 was inactive
or that all firmware transitions were impossible.

The image header requested `maxcpus=1` and `cpuidle.off=1`. **The captured kernel
instead activated nine CPUs**, and its three effective-command-line records
contain neither argument. These are different evidence boundaries. Do not treat
the header as proof that the kernel received those settings. The cause of the
argument loss/selection is unqualified; the observations alone do not distinguish
DT, bootloader fixups or another mechanism. The compiled exclusions, not those
header arguments, support the present power envelope.

This is a read of the already accepted stage49 window SHA256
`9afab031fc2e5572faae758e8da19c0cf212bc5f615dc2eee8ff47a9d1e939a1`.
It is not a new phone probe. The bounded window does not establish the later
watchdog/recovery sequence or attribute the off-window panic reason.

## Native verification boundary

`tests/apm-power-config.py` runs the kernel's actual `allnoconfig` and
`olddefconfig` inside a native aarch64 derivation. Each case checks all provider
prerequisites, the requested excluded features, PM_SLEEP and the final provider
value. This prevents false success because a prerequisite or the requested
feature silently resolved to `n`. Normalization must preserve each resulting
config exactly. The SMP system-sleep case also expects HOTPLUG_CPU=y, selected
by PM_SLEEP_SMP; its first run caught and corrected an incorrect test expectation
that hotplug could remain disabled in that case.

The baseline native run first retained the valid provider, then failed the
CPU-idle case: CPU_IDLE=y and SHIBA_APM_MAILBOX_CLOCK=y. The corrected final
runner reproduced that baseline failure. The candidate passed all five cases
in the table. The native launcher pins source and test bytes, uses
pyrocene explicitly, disables local jobs and selects persistent `/var/cache/ccache`
through CC/HOSTCC. This is configuration-engine verification, with no driver
object, Image or hardware build/qualification claim. Driver C did not change.
Verbose native HOSTCC command evidence is retained with the output.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-apm-system-sleep-54/`.
The exact native test derivations and invocation are saved there. Run the test
inside that disposable native build environment; it intentionally regenerates
`.config` in its working directory. The saved power-envelope reports retain only
selected argument presence and safe CPU markers, not the full private command line.

Kernel source candidate: `72904d0c93670993c1f5a38b72d5e2bffd1f9ea3`.
The production pin remains `d9f87efe33507dbcce01f3eef92ab1b3c99f4173`.
No binding, transport profile, boot image, phone state, partition or firmware changes.

Next driver work returns to sustained APM input/domain ownership independent of
the mailbox, plus receive visibility/W1C/mask authority. The nominal boot clock
is insufficient. Kernel-side rejection cannot replace request quiescence, slot
lifetime/reset fencing or a firmware resume contract. PMIC rails, HSI0, repeater
supply/reset and PHY/glue/DWC3 still precede USB2/RNDIS. Before relying on future
boot parameters, verify the effective command line in that candidate's capture.
Future recovery captures keep the jig attached.

Next: [bounded mailbox boot-handoff capture](mailbox-handoff.md).

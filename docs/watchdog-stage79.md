# Stage79: observed counter/reset boundary

Closed hardware trial. GrapheneOS B/build2026102101 and expected bootloader/radio
were verified at2026-10-30T18:40:05.976673Z; the owner confirmed it unlocked.
Kernelff7ade81/runtimecdfe02e/parserfe8b7ee booted once. The ADB entry timed out
after taking effect; fresh Fastboot/UART checks preceded the sole successful
RAM boot. All approvals, preparers and attempts are consumed; do not replay.

The host accepted46stable samples/10decreasing pairs,710.09s span, last sampled
uptime725.26s and140feed advances. Initial/final SSH PTY passed. Four LUNs and
all62partition associations match the Android baseline; all66nodes are read-only.
Two direct64KiB boot_b reads agree at
cb1765804524c15479e1a3e88447d1d30ba8fba56154a5c6ee38bde105a2723d.
No experimental data write, storage mount or persistent allocation occurred.

## Counter evidence

There are178user feeds,180issued-ping records and419raw samples. The last
traced write is sequence180/PID1 at898.097115835s. STOP has no timestamp: its
declared deadline is900.89s and the first post-stop observation is903.16s.
Sixteen post-stop observations ran with FD3 retained and no later traced ping.

At953.608658627s the counter is4897; at958.652655049s it is64849, with unchanged
WTCON0001af39/frequency24576000/valid1. The increase fits one65455-count reload
near the nominal60.0004167s period, within one count. Across220no-ping decrease
intervals longer than1s, nominal counter-time/kernel-boottime ratios span
0.99965387..1.00045498. No raw zero or PID1 timeleft-zero sample was captured.

Mainline still executes a counter read at978.828641550s,80.731525715s after the
last traced write, then stock recovery follows. Nominal60s reset remains
unqualified. The trace narrows the problem without identifying the increase's
writer or reset-gating cause. Hardware autoreload is phase-consistent, not
proven; non-ping control writes/external writers remain outside the trace.
DBGACK_MASK is set and conditionally masks outputs, but active DBGACK and the
later PMU reset gates were not observed. Extra queries/console can perturb
behavior. Do not change divider/count arithmetic based on this result.

![Sampled counter after the last traced write](assets/watchdog-stage79.svg)

## Recovery and next work

Fresh CL0 watchdog reset metadata/code0xcbea follows the last mainline record;
later reset metadata includes mixed PIN/PO flags. Three stock kernel starts
were captured, with Mali/list_debug BUG/Oops during recovery and final Android
boot reason kernel_panic. No mainline panic pattern was captured. Kernel-start
counts and later panic metadata do not identify every physical reset's cause.

UART2140913B, SHA256
92f2a8355b916f693aa939f27c44790f891c6b97ae5485f712679623f964171f,
mode0600/TX0/errors[]. The1260s boot-relative capture ended; reader/guard/host
are terminal0. Independent checks find no UART holder or temporary host address.
No agent return reboot was used. Keep both jig cables attached in future trials.

Image19988480B/SHA256
7a448f7a5f1a452683bd426cf111c2bcf220c9cb142756228b8214d9d9682b47.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-watchdog-expiry-79/
closeout.json,hardware-independent-assessment-1.json,hardware-summary-1.json,
ufs-assessment-1.json,host-traffic-result.json,android-final.json and private UART.
Source/native evidence remains in ../watchdog-expiry-source/.

Next: source-level reset-route/conditional-output analysis, then loop/device-
mapper/ext4 and real mapped encrypted RAM I/O before ordinary UFS filesystem
persistence and headless encrypted Mobile NixOS. The separate
[compact crypto userspace](crypto-userspace.md) is built and native-tested;
it was not substituted into this trial. The separate
[RAM crypto kernel profile](crypto-ram-kernel.md) now adds loop/dm-crypt/ext4;
it does not change this closed hardware trial. See
[source contracts](watchdog-expiry.md).

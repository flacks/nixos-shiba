# Watchdog expiry observations

Source work continues the authorized Shiba kernel/driver effort. No new phone
operation is authorized; all stage78 actions are consumed. Canonical bases are
kernel44400d27 and nixos-shiba550a49d. Use paired expiry-observation worktrees.

Stage78 proves PID1 ownership/RNDIS/SSH beyond600s and initial RO UFS, but mainline
remains alive80.34s after last reported feed. Neither an extra ping nor changed
clock/reset latency is established. The exact normal core worker condition is
false with active timeout=max_hw=60000. Feeding-phase before/after data are
consistent with roughly one nominal timer second per uptime second; post-stop
counter/hardware-ping observations are missing.

Approach: opt-in driver diagnostics plus post-stop read-only observations in a
new RAM mode. Retain900s feeding and existing timer settings to reproduce the
baseline phase. Userspace-only timeleft cannot identify driver pings; changing
timeout/reload arithmetic now would hide the unknown. Extra MMIO reads can
perturb clock/power behavior; record that limit explicitly. This is diagnostic
work, not a claim to fix the timer or a new independent watchdog feeder.

1. Add SHIBA_WDT_DIAGNOSTICS dependent on normal handoff, off by default.
   In s3c2410_wdt.c log each Zuma ping callback's issued reload value, PID,
   sequence, timeout/max/min heartbeat metadata and boottime. Capture write
   metadata under the existing lock; log after unlock, with no extra MMIO.
   In Zuma get_timeleft log the already-read control/counter/source values and
   timestamp, including refused-source status. Keep two locked WDT reads,
   source query outside lock, no new timer/PMU/clock writes or disable path.
   Label ping events as issued writes, not proof of physical acceptance.
   Non-ping control callbacks remain outside the ping trace; counter changes
   without that marker do not alone identify a firmware writer.
2. Add separate kernel-watchdog-trace[-config] outputs using the existing
   validated normal+USB+RO UFS profile, a distinct release and diagnostics=y.
   Preserve the normal profile and global strict config verifier. Test actual
   C with diagnostics on/off and legacy/Zuma selection; all existing callback,
   adoption, ops/probe and configuration checks must remain meaningful.
3. New core79 mode retains readonly71trial/USBserial and emits unique79variant.
   Existing core78/default behavior stays unchanged. After its owned deadline
   stop, PID1 may read standard class/timeleft at most36times in its5s loop,
   including valid0. It never writes/reopens/closes FD3 or feeds. Real-PID,
   owned/stopped/deadline guards apply; malformed/class/read/emit failure
   latches observation off. Never observe on another ownership failure path.
   Read fresh uptime inside the observer: feeding can cross its deadline after
   the outer loop sampled time. Exercise the actual dispatcher as native PID1
   across that transition, then prove the next observation still executes.
   Native packed BusyBox PID1 namespace controls prove FD/feed/count bounds.
4. Review exact source, integrate/pin canonical before native normalization
   and full kernel compile/link on Pyrocene with persistent ccache/localjobs0.
5. Build fresh read-only RAM image and host/UART observer from qualified bytes.
   Parse new ping/counter records strictly and preserve source/hardware limits.
   Qualify packed userspace and fresh session, freeze/review before requesting
   one artifact-scoped boot approval. Do not replay any stage78 script.

Actual silicon analysis must compare raw countdown against elapsed time and
issued Linux ping events after stop: later ping, untraced reload, paused/slower
counter or zero-count-to-reset latency are distinct hypotheses. None is selected
as the cause in advance. Physical observations and new approval remain pending.

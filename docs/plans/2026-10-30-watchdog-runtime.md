# Shiba PID1 watchdog and timer observation

Base: kernel0a9a4cc (native core/USB/read-only-UFS build qualified) and
standalone0512974. Work in paired shiba/watchdog-runtime worktrees. The full
UFS/RNDIS/SSH goal remains active; stage77 write/restore was bounded, and no
new phone or partition action is approved.

1. Add a Zuma-only standard get_timeleft operation. Read source rate before
   taking the watchdog lock, read only WTCON/WTCNT under the lock, decode the
   prescaler/divider with64bit arithmetic and report whole seconds. Refuse
   disabled, interrupt/window or invalid-rate/count states with0. Keep legacy
   operations unchanged. Actual-C tests cover register allowlist, locking,
   zero/changed rate, boundary counters and live timeout divisors.
2. Return the already-read final clock snapshot to probe diagnostics. On the
   initial CL0 clock eligibility failure, emit compact allowlisted TOP/MISC
   fields and selected PLL controls. Label the post-snapshot clearly; do not
   add clock writes, extra MMIO reads or claim an unstable sample was coherent.
   Retain the existing callback/probe/legacy regression checks.
3. Add a PID1-owned watchdog library to the RAM init. Its new diagnostic mode
   retains the existing read-only-UFS trial/protocol and has a distinct image
   variant. Load the library only for that mode so old packed trials work.
   Start after spawning network/SSH/probe children; PID1 holds the descriptor
   and writes keepalives from its existing five-second loop. Require the
   expected class identity, device identity, nowayout,60second timeout and
   readable timeleft. A failed open must not terminate PID1. Never write the
   magic-close byte, retry ownership or spawn a separate feeder. After an
   admitted open, failures keep the descriptor held and stop further feeding.
4. The hardware diagnostic has a900second userspace feeding limit so the host
   can verify live RNDIS/SSH/PTY beyond600seconds, then observe controlled
   watchdog recovery. This is harness policy, not a new kernel cutoff. Reject
   malformed/regressing time, bad class state, failed feed or failed readback.
   Log ownerPID, feed count, timeleft and stop reason with bounded metadata.
   Recheck actual uptime immediately before open/keepalive. Scheduler stalls
   after the check and slow MMIO limit timing precision. Keep the descriptor
   open on failure; close would add a core ping, and a pre-open queued worker
   can supply a residual ping after ownership begins. Class active state and
   sampled timeleft alone do not prove reset health.
5. Test actual shell FD behavior in isolated native ARM namespaces using the
   packed BusyBox and harmless synthetic watchdog nodes/sysfs. Cover failed
   opens, write failure, ownership preservation, no child feeder, deadline and
   malformed states. These models do not emulate real watchdog hardware.
6. Review exact source, integrate/pin canonical trees, normalize and compile
   natively on Pyrocene with persistent ccache and local jobs0. Preserve old
   milestones and do not replay their preparers/build attempts.
7. Build a new RAM image and bounded host collector from the qualified bytes,
   with fresh keys/variant identity and matching read-only UFS rules. Qualify
   packed userspace/authentication plus timer/liveness collection, freeze and
   independently review the package. Only then request one concrete hardware
   scope. No flash, mount, storage allocation or radio/eUICC work is included.

Remaining beyond this slice: actual silicon acceptance and controlled expiry,
sustained ordinary storage qualification and encrypted Mobile NixOS root.

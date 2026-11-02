# Shiba watchdog ownership through Mobile boot

The active UFS/RNDIS/SSH goal needs a productive boot lifetime. The qualified
diagnostic feeds for900s, while the normal kernel offers a120s boot-open window
and a60s standard watchdog. The headless Mobile source is now built, but its
synchronous commands and password wait do not own/feed that device.

Actual pinned NixOS stage-2-init.sh runs activation and boot.postBootCommands
before execing systemd. A close-on-exec-only transfer would leave that whole
activation under60s. Use a bounded bridge through activation, then release it
as the last post-boot command immediately before systemd starts. This is our
implementation choice within the ongoing port; it does not authorize a phone
test. Stage83 remains frozen and awaits its existing owner reply.

## Owner and transition

* An opt-in Shiba module retains every existing package/profile. Export a new
  mobile-watchdog-source layer over the qualified headless source; keep the
  original Mobile input, headless package and all21 prior identities unchanged.
* PID1 adopts only the exact standard Zuma/S3C watchdog after /dev,/proc,/sys
  and Environment exist, before udev's long startup. Check character identity,
  sysfs dev number, compatible/driver, nowayout and60s timeout before opening;
  verify the opened descriptor and live state. Own the close-on-exec descriptor
  once. Latch errors, stop feeding and retain it on failure.
* Feed at5s intervals from PID1's cooperative task loop, synchronous-child waits,
  progress input and headless LUKS wait. This monitors the owner event loop,
  not progress of each child. No independent permanent feeder is added.
* Before switch-root, validate an immutable generation marker declaring the
  handoff protocol/device/timeout and reachable stage2 bridge client. Spawn the
  bridge with an explicit duplicate of the already-open watchdog as stdin.
  Keep the parent's descriptor close-on-exec. Once bridge readiness is proven,
  stop parent pings; only the bridge feeds during mount moves and activation.
* The C bridge accepts one transition, with a fixed300s monotonic deadline. It
  validates the inherited watchdog without opening another device. Control is
  a private root-owned Unix socket; hold proc/run directory descriptors across
  mount moves. Authenticate peer UID, PID/start tick and direct parent1. Never
  extend the deadline or resume after failure. Deadline/error stops feeding and
  retains the descriptor until hardware recovery.
* A final postBootCommands `exec ... release` closes bridge ownership, obtains
  acknowledgement/retirement and then exits so PID1 immediately starts systemd.
  Reject commands appended after this hook. Require classic stage2 init and
  configure Runtime/Reboot/KExec watchdog settings60s on /dev/watchdog0.
  Release failures park rather than letting the shell ignore an error.
* Fatal stage1 errors SIGSTOP their still-owned, unreaped direct bridge child
  before parking PID1 retaining its descriptor. This works after /run or /proc
  has moved and avoids the release callback's close keepalive. A failed wait
  clears the PID before any signal, so a reused/unowned PID is never targeted.
  The C bridge retains its fixed deadline if signalling itself fails. Do not
  exec a GUI error applet or close nowayout ownership on a failed-owner path.

## Work and evidence

1. RED/GREEN actual Ruby owner against modeled files/processes: disabled no-op,
   PID/device guards, one-use adoption, interval/readback checks and latched
   failure retaining the descriptor. Add cooperative scheduler/child/input
   tests around the actual patched source.
2. RED/GREEN the C transition/control engine and real Unix/proc adapters with
   harmless model descriptors; compile warnings as errors. Native ordinary-PID
   refusals must precede any watchdog access. No host or phone watchdog opens.
3. Test actual Nix assertions, generation marker, final hook ordering and
   inherited-device command packaging. Reconstruct the exact two-patch source
   and rerun the existing headless checks. Preserve old artifact identities.
4. Independently review/integrate source before native package realization.
   Use explicit native Pyrocene builders/localjobs0, preserve exact receipts
   and validate compiled artifacts/ABI on private RAM. No kernel realization.
5. Keep notes and model/native/hardware boundaries distinct. Real watchdog
   takeover, activation duration, failure reset, RNDIS/SSH and root execution
   still need a new concrete image/scope and owner approval. Do not consume
   stage83 or old hardware approvals for this source work.

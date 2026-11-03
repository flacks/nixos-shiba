# Resolve the watchdog service outside the task namespace

Stage85 proves the complete firmware command line and repaired init stdio on the
phone. Mobile then fails in `Tasks.go` before networking: its unqualified
`ShibaWatchdog.tick` resolves to the real `Tasks::ShibaWatchdog` task class rather
than the top-level service module. The existing hook test loaded that task class
after its scheduler assertion and missed the production startup order.

1. Load the real task class before the existing scheduler regression. Reproduce
   the exact failure with host Ruby in an isolated gem environment, and with the
   selected stripped ARM loader/compiler on Pyrocene. Native fixtures run the
   actual service/scheduler/task definitions, excluding adoption and device IO.
2. Qualify watchdog service calls as `::ShibaWatchdog` across the watchdog,
   device-control and RAM-root patch stack. Update later patch context to match;
   leave the task class and ownership, timeout and recovery policies intact.
3. Apply the complete patch stack without fuzz against the pinned Mobile source.
   Run the scheduler/native controls and focused affected integration checks,
   then independently review the actual reconstructed source and staged diff.
4. Integrate privately, evaluate exact product identities, and realize natively
   through the existing compiler/cache gates. Reuse the qualified kernel/root
   only when their evaluated identities match. Inspect the new packed bytecode
   and freeze a separately reviewed stage86 boot packet before asking approval.

Stage85 is closed with GrapheneOS B independently verified and UART reaped. No
root upload, unlock, host network mutation or phone partition data write occurred.
Its one-boot approval is consumed. Development battery minimum remains10%.

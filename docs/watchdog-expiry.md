# Watchdog expiry diagnostics

Stage78 held the normal PID1 watchdog owner and sustained RNDIS/SSH, but
mainline remained alive at least80.34s after its last reported userspace feed.
The nominal timeout is60s. No extra ping, clock change or reset delay is yet
established; [stage78](watchdog-stage78.md) remains the hardware baseline.

The separate `kernel-watchdog-trace` profile enables
`CONFIG_SHIBA_WDT_DIAGNOSTICS=y` with release suffix`-shiba-watchdog-trace1`.
Normal/default profiles retain their configuration. This source adds
observations, without changing timeout arithmetic or hardware controls.

## Kernel observations

`SHIBA_WDT_PING_WRITE` records each Zuma keepalive callback's issued WTCNT
reload, sequence, PID, boottime, timeout and heartbeat metadata. Sequence and
timestamp are captured under the existing lock after the existing write;
printing occurs after unlock. There is no added MMIO or acceptance readback.
Start, timeout-setting and restart writes are outside this ping trace.

`SHIBA_WDT_SAMPLE` reuses the getter's two locked WTCON/WTCNT reads and adds
the boottime, decoded source frequency, raw values, computed timeleft and
validity flag. The source query stays outside the IRQ lock. Refused or missing
sources instead emit`SHIBA_WDT_SOURCE_REFUSED`, without invented registers.
The decoded frequency is not an independent measurement of delivered clocks.

Console traffic and extra userspace-driven timeleft queries can perturb timing
or power behavior. A counter increase without a ping marker alone does not
identify a firmware writer. These diagnostics need actual hardware ordering
before any cause or timer correction is claimed.

## PID1 observation mode

`core79` retains the read-only71trial, USB identity and900s feeding deadline,
with a distinct variant marker. After its own deadline stop, PID1 may emit at
most36`SHIBA_WATCHDOG_OBSERVE` records from the existing5s loop. Zero is valid;
malformed values, class/read/uptime/emit failures latch observations off.
Other stop reasons never enter this path.

The observer reads fresh uptime itself. Its caller can hold899.99 while the
feed path's final check already reads900.00; reusing899.99 would incorrectly
latch a regression failure at the transition. The observer checks monotonicity
and the deadline against its own fresh value.

Only PID1's admitted owner can observe. FD3 stays open, no feed/open/close is
performed, and the existing stopped status file remains unchanged. The shell
marker reports sampled timeleft; the kernel marker provides the corresponding
raw counter and validity. Neither alone proves a physical60s reset deadline.

## Source verification

The actual C callbacks run in four diagnostics/legacy combinations with
checked MMIO counts, logging outside the lock and format checking. Existing
exhaustive prescaler/divider, adoption-refusal and probe-publication controls
remain in place. The actual init guard covers32mode/trial/PID combinations.

The packed AArch64 BusyBox library and actual dispatcher run as namespace PID1
on Pyrocene, using harmless modeled character devices/class responses.
All51cases pass, including the fresh-deadline composition regression, zero,
36-sample cap, latching failures, real-PID rejection and FD retention. The
fresh-deadline case first failed against the earlier implementation. Remote
workers are reaped before their temporary directories are removed.

`tools/shiba_watchdog_trace.py` parses a closed UART capture offline. It pins
the trace release/variant and CL0 producer, checks exact field widths and raw
counter arithmetic, and isolates the mainline window from stock recovery,
including the stock timestamp/caller prefix with ASCII-only grammar.
Ping records are ordered by their serialized sequence and boottime, since
printing after unlock can reorder lines. Missing/duplicate sequences and
contradictory owner/feed/observation records are rejected. Its30negative
controls also cover truncated target records, zero, refused sources and the
36-sample bound. PID1's reported zero and raw valid zero samples are exposed
as separate, explicitly uncorrelated facts; matching values alone do not pair
calls or identify when a physical counter reached zero. These checks validate
evidence framing, not physical timing.

This is source/native-fixture evidence. A newly normalized/built kernel and
image, strict trace analysis, frozen review and fresh artifact-scoped hardware
approval remain separate steps. All stage78 actions are consumed. No new
storage mount, write, allocation or phone operation follows from these tests.

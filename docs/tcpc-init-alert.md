# TCPC initialization and ALERT bounds

Source stage17 follows the hardware-qualified stage16 regmap revision read.
All Shiba I2C clients remain disabled. This patch adds no MAX77759 match,
DT client, PD negotiation, GPIO IRQ setup, USB role switch or RNDIS connection.

The Maxim eight-write initialization now returns the first transport errno.
Probe fails before TCPM/IRQ registration; start-toggling returns that error.
Power-status, transmitted-hard-reset and received-hard-reset initialization
failures reach the threaded ALERT handler. Reset completion is reported only
after successful initialization. RX transport/clear and extended-status
errors also stop status processing. The unchanged contaminant helper still
collapses some I2C errors to false; the guarantee covers the changed direct
handlers, not contaminant I/O. Its fixture stub does not exercise that branch. RX counts below a complete header are
rejected before access, and memcpy preserves little-endian wire bytes without
unaligned typed loads. Unsupported/empty RX frames retain the existing drop
policy, but failed drop acknowledgement propagates.

Internal status handling uses int errors. Linux IRQ entry points return valid
IRQ_HANDLED/IRQ_WAKE_THREAD values. A drain handles at most32 status words
and checks a1000ms deadline before each status handler. A sleeping register
operation or contaminant callback can exceed that deadline; this is not a
hard total execution bound. The values are experimental bring-up policy,
not vendor-derived traffic limits.

On error/exhaustion, the nonshared host IRQ is disabled once, with a latched
quarantine flag; no further I2C mask write is attempted. Reprobe creates
fresh state and requests the IRQ again. No automatic re-enable is provided.
This prevents level IRQ retrigger storms, but does not stop all pending
TCPM work or establish electrical/power safety. Board recovery policy still
needs definition before binding.

Host regression tests compile actual C functions against modeled register,
TCPM and IRQ boundaries, with undefined-behavior sanitizer and compiler
warnings treated as errors. RED evidence covers swallowed toggling/probe
errors, dropped IRQ errors and short RX header access. GREEN covers32 init
faults,36 probe faults,53 IRQ register faults, stuck ALERT pass/time limits,
quarantine persistence and valid RX byte preservation. Probe fixture callback
stubs do not simulate TCPM registration internals, IRQ core teardown or wire
timing. Native compilation is separate evidence.

```sh
python3 tests/tcpc-maxim.py /path/to/linux
python3 tests/tcpc-maxim.py /path/to/linux --irq
python3 tests/tcpc-maxim.py /path/to/linux --irq --probe
```

Before binding: resolve the deliberate Maxim init=-1 sentinel and TCPM's
ignored init return; establish MAX77759/MAX33359 register, reset, regulator
and contaminant policy parity; qualify gpa8-3 ALERT and TX32 on wire. The
TCPC ALERT pin differs from the gpa7-5 SBU mux control. Then progress through
repeater, USB PHY and DWC3 to a Mobile NixOS stage1 USB/RNDIS session.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-tcpc-init-alert-17/.
No phone command or new RAM boot belongs to this source stage. Stage16's
consumed image/session must not be reused.

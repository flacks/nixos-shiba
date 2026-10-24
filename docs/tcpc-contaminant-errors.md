# Contaminant failures and recovery

Source stage19 follows `tcpc-init-contract.md`. The contaminant interface now
returns negative errno, zero for not contaminated, or one for contaminated.
Read, measurement, ROLE_CTRL and re-arm failures retain the last published
classification. The IRQ caller forwards errors into its existing quarantine;
the void TCPM callback reports an error without a clean notification or
IRQ disable. A comparator low-power write error is no longer ignored.

A chip mutex serializes contaminant checks from before snapshot through
recovery and publication; probe initializes it before TCPM registration.
The critical section makes no TCPM calls. Six registers are snapshotted before
mutation. After a write has been attempted, including one that reports failure,
each owned-field restore is attempted once, ROLE_CTRL last. Secondary restore
errors are reported without replacing the primary errno. Read-only errors
cause no writes. Successful register-write policy is retained; the six extra
snapshot reads have no wire qualification yet.

Restoration covers ADC selection/enable, comparator/dry control, CC/SBU
measurement fields, water thresholds/cycle, orientation/connection alert and
ROLE_CTRL. It does not replay TCPC_COMMAND or undo autonomous hardware actions.
The mutex serializes these checks, not every TCPC register writer. Real regmap
RMW, workqueue scheduling, IRQ ownership, other policy concurrency, recovery
duration and electrical safety remain unqualified. TCPC stays disabled/unbound.

The actual-C fixture models register, sleep and lock boundaries: 48 successful
scenarios, 2,568 single faults including writes accepted despite an error, and
10,416 secondary restore faults. It checks primary errno, retained state,
owned-register recovery, all remaining restore attempts, read-only no-write
behavior and lock-held I/O. Caller/probe fixtures check notification/quarantine
behavior and mutex initialization before TCPM registration. Linux locking and
rate limiting themselves are outside the model.

```sh
python3 tests/tcpc-contaminant.py /path/to/linux --all
python3 tests/tcpc-maxim.py /path/to/linux --irq --contaminant-callers
python3 tests/tcpc-maxim.py /path/to/linux --irq --probe
```

No phone command, Android boot image/session or boot belongs to stage19.
Next: MAX77759 board register/regulator/reset parity, then a fresh reviewed
TX32/ALERT wire experiment; repeater/PHY/DWC3 and Mobile NixOS stage1/RNDIS follow.
Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-tcpc-contaminant-19/.

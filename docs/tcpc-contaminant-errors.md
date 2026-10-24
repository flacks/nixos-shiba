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

## Native verification, 2026-10-24

Kernel `04e6893158c2f04a32afdae1847306f929cc7cdb`, standalone code pin `6978b089156587c7d73e2e509506ada6c77dbfe3`,
fleet `0b26fa94b0dc7cda804818b838b1425324d18f95`. Both evaluate to `/nix/store/fczkp3ndf274sgnakzjg7nlgf0wcyhg8-pixel8-kernel-bootstrap-7.3-rc7.drv`.
Release `7.3.0-rc7-shiba-tcpc3`; Image 6993928 bytes,
SHA256 `fc607cd69b59cd32f1e44c8eab8d716a3ffa9fad7587f4356d6d399469de01fb`. Nine strict AArch64 objects pass
`KCFLAGS=-Werror` (498.468s wall time, including builder queue); full Image
passes (490.794s wall time).
All87 explicit requests survive; strict/full/embedded configs agree. Builds
run natively on pyrocene with `/var/cache/ccache`, explicit builder and local
jobs0. No new Android boot image/session or boot was created. TCPC remains unbound.

Independent review adds720 parent/final successful register-trace comparisons,
2,428 split-RMW primary faults and13,176 secondary restore-read faults under
ASan/UBSan. Exact harnesses and commands are saved in artifact/review-harnesses/.
These models preserve unowned-bit changes and prevent early publication;
real regmap locking and generic TCPM/reset concurrency remain outside them.
Strict checkpatch is0 errors/0 warnings/0 checks.

The next MAX77759 profile must define alert masks/clear widths, POWER_CTRL
preservation/bleed, VCONN limit and reset ownership. The pinned downstream
ALERT2 read16/write16 spans the declared mask byte, but masks were already0;
that source overlap does not establish a hardware defect. The unchanged
common TCPCI fault clear also uses write16 across the next declared register.
Evidence/locations are in artifact/next-board-audit.md and vendor-width-review.json.
Keep the next milestone focused on explicit USB2 peripheral dependencies;
charging and altmode parity can follow.

Independent source, package, fleet and final native reviews pass.

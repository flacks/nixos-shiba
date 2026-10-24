# HSI2C11 standard I2C and regmap boundary

Probe16 now qualifies the fixed revision04/RX2 path through the real stack.
Other transfer shapes remain hardware-unqualified; Android B return is verified.

Next driver-parity step after streamed TX32 host/native verification. No TCPC
policy driver, character device, suspend or additional bus/client is enabled.

The adapter owns the persistent IRQ engine. A default-off transfer gate routes
normal I2C calls into it, translates zero success to the message count, declares
32-byte writes / 64-byte reads / same-address write-then-read quirks, and advertises
only I2C_FUNC_I2C. Atomic calls reject without I/O; core retries remain zero.

A separate default-off diagnostic reads register 04, length 2, at address 25 via
regmap and I2C core after adapter registration. Its dummy client cannot bind a TCPC
driver, is removed synchronously after regmap cleanup, and shares the existing
boot-wide one-attempt latch. The older direct diagnostic remains selectable.
Post-registration diagnostic failure unregisters the adapter before devres unwinds.

Verification proceeds through actual-C callback/core transport tests, existing
engine and identity regressions, probe/error cleanup tests, independent review,
and native aarch64 strict/full builds with persistent ccache. Host tests model
hardware and do not establish wire timing. A later owner-coordinated RAM trial
must prove the regmap boundary marker, known revision 0002, IRQ/reset cleanup,
and the return to Android. Streamed TX32 hardware timing remains unqualified.

The two-byte peripheral bound is the fixed raw-read call and private diagnostic
lifetime. The I2C regmap bus takes its raw limits from adapter quirks (RX64), and
REGCACHE_NONE raw reads bypass per-register readability checks. The readable
callback describes formatted reads; it is not a raw-read access-control gate.

## Native qualification before the 2026-10-24 RAM trial

Kernel `4c02452a6f40aa59d23579e7dc3e9ae21b1f6ad0`, release `7.3.0-rc7-shiba-regmap1`. Standalone code pin
`19ed70fedb8318c779e313eb4297935de60a9787`; fleet `f6b129727db9ce39b4884bdfe936f0409e281ab9`.
Both resolve `/nix/store/pkxbyqsg9d4nrjc5mvcvasbdvmm612hr-pixel8-kernel-bootstrap-7.3-rc7.drv`. Five AArch64 objects pass `-Werror`; a separate
transfers-only profile compiles with identity/revision/regmap diagnostics off.
Full Image is 6993928 bytes, SHA256 `573347376cb1f34d6da3c2f2741a6daaba6e4098b6bf42dd6fb23e628504d2b2`. All 87 requested
settings survive; strict/full/embedded configs agree. Native pyrocene,
persistent `/var/cache/ccache`, explicit builder, local jobs disabled.

The adapter now owns the persistent IRQ engine. Normal callbacks return message
counts and preserve errno with no retry. Atomic callbacks reject without I/O;
only I2C_FUNC_I2C is advertised. Quirks match TX32/RX64 and same-address W/R.
The new diagnostic creates a temporary dummy client after registration and
reads only register04/RX2 through generic regmap and I2C core. Cleanup removes
regmap before client; errors unregister the adapter before devres unwind.
TCPC policy clients, other buses, suspend and userspace I2C remain disabled.

Eleven focused host runs and independent source/package/fleet/native reviews
pass. The actual I2C core/regmap-I2C transport fixture covers 38 invalid vectors,
quirks, message counts, zero retries, errno/short-count propagation, linear TX32
and rejected NOSTART gather. Retained engine faults, 57 PID/64 revision,
67 modeled regmap-lifecycle, 31 adapter-off/33 direct/33 regmap probe, USI and
topology checks pass. Generic regmap core itself was source-reviewed, not run by
the host fixture. The RAM trial remains necessary for that complete path.

Review caught and fixed an adapter-data mismatch hidden by the first fixture:
i2c_get_adapdata reads device driver data, whereas probe populates algo_data.
The corrected test preserves separate storage, reproduces ENODEV, and passes
with the callback using algo_data. The private fixed raw-read call bounds the
diagnostic; bus quirks govern raw read limits and uncached raw reads bypass
readable_reg. No raw-read allowlist is claimed.

A read-only ADB baseline at2026-10-24 00:07:18UTC confirms the same Android B
cohort and firmware. No new phone boot for this stage. Probe14 fixed revision0002 remains the hardware
baseline, with GrapheneOS2026102101/B verified returned at23:07:14UTC. Latest
kernel_panic,bug is outside the mainline capture and unattributed. Automatic
return remains unqualified. Streamed TX32 timing/IRQ headroom still lacks wire
proof. Next: one owner-coordinated regmap revision trial, then TCPC bounded
initialization/ALERT/board parity and repeater/PHY/DWC3 toward USB/RNDIS.

Evidence: `~/Sources/linux/pixel8-shiba/artifacts/mainline-hsi2c11-regmap-read-16/`.

## Probe16: fixed regmap/I2C-core revision read qualified

UTC 2026-10-24T15:55:36.066079+00:00; kernel `4c02452a6f40aa59d23579e7dc3e9ae21b1f6ad0` / -shiba-regmap1; RAM candidate ece60d52.
The one address25/pointer04/RX2 operation returned0002 through generic regmap,
I2C core and the normal adapter callback. Marker result0, bytes2/valid1,
TX1IRQ/status80 and RX1IRQ/status82; reset0, idle0. Temporary dummy client
removed; no I2C clients remain. IRQ87/GIC691 stable on nine CPUs [2,0,0,0,0,0,0,0,0],
CPU8zero. Retained eleven readbacks, USI OPTION1, seven blocked buses,
inherited clocks,13 pinctrl controllers/56 banks/ranges and watchdog/init pass.

Frozen capture 45102B SHAdbb2b3cfff528df77038fee48d9b83f729bf32e003d3b76bdbac88db7d0a9546, raw0600.
Host15.906s/init3.5s. Collector closed before
disconnect cue, TX0/errors[], root serial FD audit empty. Independent runtime review passes. Only the known initial-console warning
was captured; no panic, WARNING/BUG splat, subsequent reset or watchdog expiry.

One ADB entry timed out after15s; exact read-only fastboot and correlated UART
gates subsequently passed. One RAM boot exit0, no retry. Host functions.store
rejected undefined session_id after the boot runner completed immediately;
its saved boot-result proves exit0 and the device command was not repeated.

ADB at 2026-10-24T16:29:06.145595+00:00 verifies GrapheneOS2026102101/B boot-complete with
unchanged bootloader/radio. Owner reports the screen unlocked and jig reconnected.
Boot reasons: `watchdog,apc,early` / `watchdog`. The off-UART reset sequence was
not observed, so automatic return remains unqualified. No agent return reboot,
flash/slot/partition/firmware/eUICC changes. The fixed RX2 path is the qualified
operation; streamed TX32/other shapes, TCPC policy, ALERT and USB remain pending.

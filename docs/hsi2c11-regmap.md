# HSI2C11 standard I2C and regmap boundary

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

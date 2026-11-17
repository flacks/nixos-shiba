# Checked bootloader selector control

Stage 98 proved a requested reboot reaches and holds Fastboot. It did not
isolate selector retention across a watchdog reset, or prove checked clearing.
The existing reboot-mode notifier skips zero and discards write errors. Its
working profile remains pinned and unchanged.

Add a separate, default-off qualification driver for the existing Zuma secure
PMU provider. A future test DT will replace the existing reboot-mode child's
compatible, rather than creating two writers. This profile disables generic
syscon/NVMEM reboot-mode writers. It requires the exact PMU child, resource,
offset 0x0810, full-word mask and bootloader value 0xfc, plus one exact runtime
opt-in. The live `google,ZUMA SHIBA` root guard matches the existing qualified
handoff; the constructor's `google,zuma` identifies its stock input before
bootloader overlays. Probe performs no selector I/O.

The root-only interface accepts only `arm` and `clear`. A static, mutex-protected
state permits one arm attempt and one owned cleanup attempt per kernel lifetime.
Errors consume their attempt. Arm requires an initial zero, writes 0xfc once,
and checks readback. A failed write is still potentially effective. Clear may
follow an admitted arm; it accepts only an observed zero or 0xfc, and never
overwrites an unrelated value. All nonzero provider errors are failures. Remove
and orderly reboot seal the interface; neither silently clears or retries.
There is no arbitrary register/value interface and no reboot operation here.

Implementation and verification:

1. Exercise the actual portable C policy with an injected fixed-register I/O
   boundary. Observe a behavioral failure before implementing each slice.
   Cover errors, readback mismatch, foreign values, exact parsing, duplicate
   opt-in, exhausted attempts and sealing.
2. Bind that policy to the already-registered secure PMU regmap. Keep capability,
   DT, resource and runtime checks outside hardware effects. Review lifecycle
   serialization and preserve the existing generic drivers byte for byte.
3. Add independent Nix config, object and C-test outputs with a new source pin.
   Preserve all 49 existing derivation identities. Build normalized enabled and
   default-off configs and audited AArch64 objects natively on Pyrocene, with
   explicit builders and the established persistent compiler cache.
4. Independently review the source and returned build evidence, then integrate
   the private source branches and update the board, notebook, XWiki and
   continuation record with the actual proof and remaining hardware questions.

This source lane authorizes no phone access, selector write, new RAM boot,
partition/slot/GPT/firmware change, or use of private originals. It produces no
Image. A future image and owner-approved trial must separately establish live
binding, secure-write/readback behavior, explicit clearing and reset retention.

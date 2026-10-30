# Stage78: sustained watchdog, RNDIS and SSH

The normal watchdog path booted on Shiba and held PID1 ownership through a
sustained transport test. GrapheneOS B returned and was verified at
2026-10-30T16:20:31.826786Z, build2026102101 with the expected bootloader/radio.
All host/UART/guard processes retired, the temporary host172.16.88.1 address is
absent, and the receive-only UART collector reports TX0/errors[]. This trial
made no experimental UFS data write. Its entry, RAM boot, host test, capture
and approvals are consumed; do not replay the preparation or session stages.

## Hardware proof

Candidate19988480B, SHA256
777607cad2ea0f231b9a3d4df5f8f56e5cf44cd288fe7ab005f47af31a6dba46.
Release7.3.0-rc7-shiba-watchdog-observe1; runtime source764388f, host3f4f71e,
kernel44400d27. Variant78 intentionally retains read-only71protocol/USBserial.

UART reports the inherited CL0 adoption with source24576000/PCLK99840000.
These rates are decoded from inherited state, not independent frequency
measurements. PID1 opened FD3 and produced179 sequential checked feeds.
The host accepted46stable samples,10decreasing-counter pairs after180s,
710.92seconds of sampled span and last kernel uptime726.11seconds. Initial
ICMP/HTTP, three authenticated SSH commands, diagnostics and both initial and
final PTY passed. Four4096-byte-block LUNs/all62partition associations match
Android and all66nodes are read-only. Two direct64KiB boot_b reads agree at
SHA256cb1765804524c15479e1a3e88447d1d30ba8fba56154a5c6ee38bde105a2723d.

## Open timer qualification

The harness stopped feeding after its900.88second deadline; STOP appears with
ALIVE900.98, after last reported feed895.95. No later userspace FEED appears.
Mainline remains alive through976.29, at least80.34seconds after that feed.
Bootloader then reports RST_STAT0x1/CLUSTER0_NONCPU_WDTRESET and APCWatchdogEarly,
followed by three captured stock kernel starts. Final Android boot reason is
kernel_panic,bug during that recovery sequence.

The reset route works, but nominal60second expiry is not qualified. In this
exact source timeout_ms=max_hw_heartbeat_ms=60000, so the normal active-device
watchdog_need_worker condition is false. The trace does not establish an extra
core/firmware feed, changed clock or reset latency; assign no cause yet. Future
focused evidence needs actual ping/counter/clock ordering around stop before
changing timeout arithmetic or firmware controls. A host timeout is never a
retirement proof, and timeleft remains a sampled estimate.

## Next toward encrypted Mobile NixOS

Retain this sustained milestone while resolving timer timing and qualifying
ordinary filesystem/crypto I/O. No GPT/userdata/storage allocation, persistent
installation, dm-crypt/ext4 mount or stage2 boot was performed here.

The Instantnoodle reuse audit is [recorded separately](encrypted-root-reuse.md).
Its generic backing-mount/LUKS/password/SSH contracts are useful, but the pinned
Mobile stage1 requires a GUI/Splash consumer for LUKS and has synchronous task
bodies with no watchdog owner. Shiba needs a headless input/recovery path and
explicit PID1-to-stage2 watchdog ownership. Current compressed RAM disk leaves
894817bytes before the stock DTB address; qualify actual closure size first.

Evidence: ~/Sources/linux/pixel8-shiba/artifacts/mainline-watchdog-core-78/,
including closeout.json, hardware-independent-assessment-1.json,
host-traffic-result.json, controlled-stop-assessment-1.json, android-final.json
and private closed UART. Source/native proofs remain under
../watchdog-runtime-source/.

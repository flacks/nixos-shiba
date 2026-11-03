# Encrypted UFS persistence packet

[Stage 90](ufs-persistence-stage-90.md) completed the physical encrypted fixture,
fresh-kernel read-only reopen, original restoration and independent readback,
GrapheneOS B verification and capture cleanup. Its one-use packet is closed.
The procedure below describes the frozen host workflow, not an instruction to
replay the completed packet.

Stage 81 qualified the preceding 64 MiB RAM-backed LUKS2/dm-crypt/ext4 fixture.
The physical test uses the fixed 64 MiB `boot_a` extent, with two verified
off-device originals. Persistent Mobile NixOS root allocation and installation
remain separate.

`shiba_ufs_packet.py` dispatches the frozen host code. The artifact-local launcher
checks the plan and every code file before imports; the dispatcher checks their
private metadata, exact owner approval, independent packet review, stage 81
qualification/recovery evidence and host boot identity. `check` only reads host
files. `init` verifies both images and both originals before creating a one-use
runtime. Runtime initialization and every live mode require the frozen approval.

The physical packet must be prepared from integrated source, independently
reviewed, then explicitly approved. Source/model/PTY/SDK loopback evidence does
not provide permission or prove a phone boot. The paired image hashes and original
hash are pinned in the fastboot/restore helpers, separately from their paths.

Run the packet's frozen `run.py` through `rtk proxy python3 -B`, with exactly one
mode at a time. Keep both USB-Cereal cables attached and serial terminals closed.
The generated procedure supplies exact paths, hashes, capture argv and limits.

1. `init`, then start its separate receive-only capture command. One continuous
   raw 115200 reader covers the original-gate-to-restoration interval, at most
   5400 seconds / 64 MiB. It has no serial TX, BREAK or modem-control operation.
2. `enter` verifies GrapheneOS B/build/bootloader, battery >= 10%, temperature
   < 40 C, exact Pixel binding and live UART, then submits one ADB bootloader entry.
   A missing acknowledgement permits up to 30 seconds of read-only enumeration
   settling. Only absence is polled; wrong or ambiguous endpoints fail immediately.
   Full current Fastboot capabilities and the same anchored UART are required
   before recording an applied entry. No second ADB reboot request is submitted.
3. `gate-boot` RAM-boots the restore image without uploading anything; `gate`
   authenticates its fresh UART-pinned SSH key/PID1 watchdog cohort and reads the
   complete original directly, then proves an allocated SSH PTY. A mismatch or
   failed terminal check stops before any filesystem boot.
4. The owner physically resets into Fastboot, without selecting Android Start.
   `filesystem-boot` starts the fixed LUKS2/ext4 worker automatically. `filesystem`
   collects its optional result and post-flush full-ciphertext hash.
5. Physically enter Fastboot again. `restore-boot`, `reopen`, `upload`, `observe`, `readback`
   submit the original once, verify the full bounded CDB/completion transcript and
   synchronous helper retirement, then independently read the original through
   the normal read-only block path. Missing filesystem telemetry must not prevent
   restoration. An upload timeout is consumed, even if readiness was published.
   The packed worker's two exact successful shell-preflight records form an
   envelope before the C transcript. They are validated separately; every CDB,
   completion and terminal consistency check still applies to the complete body.
   With a valid filesystem checkpoint, the one-use `reopen` precedes the upload:
   wrong-key rejection, read-only LUKS open, `e2fsck -f -n`, ext4
   `ro,noload,nodev,nosuid,noexec`, payload comparison, unmount/close, and full
   unchanged ciphertext digests. It accepts no device or password argument.
   The worker runs in the foreground without target timeouts or retries. Its
   PID/start tick, actual exit and atomic report must agree; a separate process
   scan and unchanged restore preflight prove retirement and absent holders.
   A clean negative result permits original upload. A consumed attempt with a
   lost response or unproven cleanup requires the firmware fallback. Missing
   filesystem telemetry permits skipping reopen and restoring the original.
6. If Linux restoration/readback remains unresolved, physically enter the fully
   qualified bootloader. `fallback` may flash the original to `boot_a` once, then
   `rescue-boot`/`rescue-readback` perform a fourth, read-only RAM verification.
   No second Linux upload/writer or firmware flash is allowed. ACK is not readback.
7. After original readback, physically enter Fastboot. `return-b` verifies it and
   cues the owner to select Start; it submits no agent return reboot. Once the
   actual GrapheneOS lock/home screen is unlocked, `final` verifies B over ADB.
   `stop` closes capture and records the overall result.

No Android/OTA may run between the fresh original gate and verified restoration.
A capture/identity gap or unexpected kernel latches reassessment rather than
silently reusing the old original. Physical firmware reset retires the prior
kernel; an SSH timeout or missing report does not prove worker retirement.

Each network mode owns one bounded RNDIS lease, exact USB identity/direct route,
private UART-pinned known_hosts and its cleanup receipt. Worker observations are
durable before connection teardown; cleanup failure propagates and prevents an
overall accepted result, while known-original recovery remains available. A
separate operation lock spans setup, workflow admission, observation and cleanup.

A UART host key can appear before USB enumeration completes. Initial interface
discovery waits up to 30 seconds within the existing absolute boot deadline.
The MAC, USB and serial checks still apply. After identity is pinned, absence or
replacement fails immediately. This wait does not resubmit workers or payloads.

Per-boot host traffic ends at 550 seconds from pre-submission time, preserving the
qualified restore preflight's < 600 second age gate. PID1's unchanged 900 second
feed policy remains diagnostic; stage 79 physical reset timing is unqualified. No
watchdog/PMU, firmware, modem/eUICC, other partition, slot or userdata changes.

The final report separates ciphertext persistence, fresh-kernel filesystem
reopen, SSH PTY, original restoration, GrapheneOS B health and host cleanup/capture
closure. A firmware fallback can restore the original without proving the
filesystem milestone.
Reboot persistence is not power-loss durability. Persistent root allocation and
production unlock/KDF remain subsequent work. The full Mobile RAM-root/watchdog
handoff was qualified separately in stage 88.

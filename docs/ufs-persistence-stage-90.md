# Encrypted UFS persistence: stage 90

The fixed 64 MiB `boot_a` fixture passed its encrypted filesystem transaction
and read-only reopening from a fresh kernel. The original was then restored and
independently read back in full. Final ADB verified GrapheneOS B, and UART and
host network cleanup completed. Stage 90 is closed with an accepted result.

## Hardware evidence

The one-use packet is
`~/Sources/linux/pixel8-shiba/artifacts/mainline-ufs-cold-reopen-90-v1/`.
Its `runtime/journal/` contains the admitted operations and outcomes; each network
phase has a separate `network-result.json` cleanup receipt.

| Check | Observed result |
| --- | --- |
| Original gate | All 67,108,864 bytes matched the saved original; authenticated SSH and PTY passed. |
| Filesystem transaction | LUKS2/ext4 transaction, flush, payload verification and cleanup passed. |
| Fresh-kernel reopen | Wrong key rejected; read-only unlock, fsck and payload comparison passed. |
| Reopen retirement | Worker retired, mapping closed, cleanup verified, zero write commands reported. |
| Ciphertext preservation | Full before/after hashes matched the preceding filesystem checkpoint. |
| Original restoration | 1024 successful 64 KiB writes and one successful flush; writer retired. |
| Independent readback | All 67,108,864 bytes matched the original through the normal read-only block path. |
| Host network cleanup | All six completed phases closed with no cleanup errors. |
| GrapheneOS B | ADB verified shiba, slot B, unlocked bootloader, boot completion 1, build 2026102101 and bootloader ripcurrent-17.0-15681527. |
| UART closure | Capture exited 0 and its reader retired: 2,711,738 bytes, zero serial writes, no errors. |

Ciphertext SHA256:
`759c951161c7a36b52b54bfa1de580838bb0c076d9d25255ee019febf0f32dbf`.
Original SHA256:
`1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478`.

Three normal RAM boots were used: an original-read gate, the filesystem kernel,
and a fresh restore kernel that reopened the fixture before the single original
upload. No firmware fallback or fourth rescue boot was used. Android stayed off
through the original-gate-to-independent-restoration interval.

The authoritative `runtime/operator-closeout-1.json` binds 39 evidence files;
`runtime/final-summary.json` records every packet acceptance field. All stage 90
operations are closed; do not replay the packet. The UART capture lasted
1277.143 seconds and ended on the stop request. Separate host address/route
readback found no remaining test addresses or routes.

## Initial RNDIS discovery

Stage 89 restored the original safely but failed to collect its filesystem
checkpoint: its single immediate lookup did not identify a RNDIS interface.
Saved timings point to an enumeration race; no host sysfs snapshot established
the exact transient state. The reviewed host fix at
`daa5d9c2eb2c9433e670234c4cdd61ff02f09cba` waits up to 30 seconds for initial
absence within the existing absolute deadline. Unmatched or unreadable candidates
remain unselected during that wait. Ambiguity, provider errors and late lookup
results fail immediately; identity loss or replacement after pinning also fails.
Stage 90 collected its filesystem checkpoint and completed every RNDIS phase.
No kernel image or operation budget changed.

## Scope and next work

This qualifies the bounded encrypted fixture across a kernel reset. It does not
qualify power-loss durability, UFS suspend/resume, the full storage capacity or a
persistent Mobile NixOS installation. The two saved originals are distinct
single-link files on the same encrypted home media.

Stage 88 separately qualified an encrypted Mobile NixOS RAM root through
systemd, configured USB networking, SSH/PTY and sustained watchdog feeding, plus
an ordinary SSH reboot to GrapheneOS without buttons. Persistent encrypted-root
allocation and installation, production unlock/KDF policy, and GrapheneOS OTA
and firmware ownership remain subsequent work. No userdata repartitioning,
slot change, modem/eUICC change or persistent root installation occurred here.
The stage 88 record is
`~/Sources/linux/pixel8-shiba/artifacts/mainline-mobile-encrypted-ram-root-88-v1/runtime/closeout-1.json`.

Plan SHA256:
`b078efb8afa311877e1340b75aecca2fdff27152b0b61cf9ef95b711f4bcf900`.
Accepted frozen review SHA256:
`abefc757cc4d533a03f577fdf8d52f393244daaaed87b59b6a1a1f42fb1de069`.

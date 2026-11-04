# Shiba persistent storage and update ownership

Continue the owner's chosen arrangement: GrapheneOS B for Fi provisioning and
comparison, Linux boot A, and a separate encrypted Linux root using most storage.
The owner allowed 16 or 32 GB for Android. The initial candidate is **32 GiB**;
this is an implementation proposal, not an approved partition write. Fresh
read-only ADB measured 14.35 GiB used on encrypted F2FS and an enabled updater.

## Grounded state

Stage 88 qualified encrypted Mobile NixOS from RAM. Stage 90 qualified the
bounded encrypted UFS fixture across a fresh kernel, original restoration,
RNDIS/SSH/PTY and GrapheneOS B recovery. Neither allocated a persistent root.
The live Android build is 2026102101, bootloader ripcurrent-17.0-15681527,
baseband g5300i-260604-260807-B-16036236. Virtual A/B and compression are enabled.
The empty Android snapshot property is unknown state, not proof of no snapshot.

The stage 71 inventory and native queue assessment establish 4096-byte logical
blocks. LUN 0 has 499,490,816 Linux 512-byte sectors. The final partition is
userdata, start 19,599,152 and size 479,891,624 in those units. Its end leaves
five native blocks for the backup GPT. The first partition starts at native
block 6. Stage 91 captured both raw GPT regions twice and preserved them privately.
Its strict initial parser rejected the observed PMBR/table format; the explicit
host profile described below qualifies that format separately. Unprivileged
Android did not expose the queried block geometry.

Proposed 32 GiB split, preserving userdata's start and all other partitions:

| Item | Linux 512-byte sectors | Native 4096-byte blocks |
| --- | --- | --- |
| Android userdata start | 19,599,152 | 2,449,894 |
| Android userdata size | 67,108,864 | 8,388,608 |
| Linux root start, aligned to 1 MiB | 86,708,224 | 10,838,528 |
| Linux root size | 412,782,552 | 51,597,819 |

The Linux extent is 211,344,666,624 bytes, about 196.83 GiB. A 104 KiB alignment
gap remains between Android and Linux. Preserve the original final usable block
and backup GPT location. A new GPT entry and its GUID remain proposals until the
actual table is verified. Plan a backup and Android reformat, then owner restore;
no in-place shrink of this hardware-wrapped encrypted filesystem is qualified.

## Approaches

A separate GPT LUKS partition fits the requested capacity and keeps Linux root
outside Android's filesystem. A file inside Android data depends on the Android
metadata/FBE key path; that is unsuitable for an independent mainline boot.
Allocating Linux inside super couples it to Android's dynamic partition updater
and does not provide the requested remaining capacity. Use the separate GPT
partition as the working approach, subject to the later exact write approval.

## Ordered work

1. **Host-only layout rehearsal.** Add `tools/shiba_storage_layout.py` and
   `tests/storage-layout.py`, using sanitized captured geometry. Distinguish
   Linux 512-byte sector units from native blocks, preserve every other extent,
   align the new root and reject malformed, overlapping or inconsistent maps.
   Emit a proposal only; no device writer or executable flash commands.
2. **Raw GPT verification.** Add a read-only parser and focused CRC/mirror/unit
   tests. Prepare one separately reviewed RAM capture with the existing qualified
   restore image: first six and last five native LUN 0 blocks, plus 64 KiB of misc
   for boot-control/snapshot analysis, each read twice for comparison. Retain the
   existing full 64 MiB boot_a read-only hash gate and startup boot_b probe. Recheck
   the exact current geometry before metadata reads. Capture no calibration,
   modem or subscriber partition payload. The initial scope can reuse the
   existing 5400 second receive-only UART envelope and 550 second network window;
   it still permits only one RAM boot and no data write or receiver upload.
   Fresh owner approval is required for that reboot/RAM-boot/recovery sequence.
3. **OTA and boot ownership.** Inspect the signed release inventory, actual OTA
   partition manifest, Pixel boot-control backend and firmware bundle mapping.
   The captured factory script erases userdata/metadata, rewrites super and
   changes both boot firmware slots; it is not the coexistence update procedure.
   Automatic updates must be controlled before Linux occupies boot A.
4. **Controlled Android maintenance design.** Assess a signed full OTA B to A,
   successful boot and complete snapshot merge, then a second full OTA to B so
   GrapheneOS returns to B and both boot firmware cohorts are compatible. Recheck
   raw GPT/root canaries, then requalify and restore Linux boot A. This is an
   unqualified proposal until the actual payload and on-device process prove it.
   NixOS should first track verified releases and differences; firmware flashing
   remains a separate reviewed operation, with anti-rollback/version coupling.
5. **Concrete installation.** Define backup custody and owner restore/Fi checks,
   exact GPT changes, Linux root write policy, LUKS/KDF parameters, root population,
   RAM-boot proof and rollback. Initially prove persistent root with a RAM kernel;
   persistent boot A and successful-boot metadata follow their own qualification.
   No partition change until the complete artifact/write/recovery plan is reviewed
   and approved. Existing one-use stage 90 authority grants no new writes.

## Verification

Use vertical RED/GREEN controls for the real layout planner and GPT parser.
Cover captured 32/16 GiB outcomes, preservation, unit conversion, overlap and
bounds, malformed types, CRC failures, mirror disagreement and unused entries.
No kernel rebuild is needed for host code. A future new Image requires the
established native ARM/ccache preflight. A successful host model does not prove
the phone's raw GPT or authorize mutation.

The snapshot verifier currently supports the strict UEFI native-block PMBR
extent, 92-byte headers and 128 entries of 128 bytes. Linux tolerates some PMBR
extent mismatches; that compatibility does not qualify the phone's unknown
format. A noncanonical capture remains preserved and unqualified for analysis.
The reader performs no repair or normalization. Layout-only checks reserve the
primary six and backup five native blocks on every modeled LUN.

The stage 91 capture subsequently established a different actual format:
saturated PMBR size, 34 declared 128-byte entries, 4352-byte table CRC coverage,
and the same four-block reserved table footprint in each copy. All 34 original
entries are occupied. The explicit `shiba-captured-34` host profile verifies this
observed format, complete mirrors, zero reserved padding and captured geometry.
The default remains the strict 128-entry native-block profile. No bytes are
repaired or normalized to pass either profile.

Entry 35 is outside the captured header's declared array. Zero reserved bytes
do not make it an existing unused GPT entry. The layout CLI reports the required
table expansion as a blocker; `raw_gpt_verified` means the supplied metadata
passes the selected profile, not that a new entry or device write is qualified.
The frozen stage 91 result retains its original strict-parser failure. A later
offline assessment can qualify those same preserved copies separately.

## Read-only snapshot packet

The storage packet has its own schema, fixed code set and controller. It retains
the qualified gate-entry, gate-boot, gate-read and GrapheneOS B return actions,
with one RAM boot and zero original uploads, firmware flashes or data writes.
The shared packet keeps its previous defaults and UFS persistence behavior.
The storage controller verifies the full original and a real SSH PTY before
running the metadata worker. A consumed or ambiguous gate cannot repeat traffic;
GrapheneOS B recovery remains available when this read-only gate fails.

The target compares all 66 block records to the frozen qualified geometry before
and after its six direct reads. It also retains the existing restore preflight:
native queues, read-only flags, holders, mounted filesystems, device identity and
kernel configuration. Metadata reads total 221,184 bytes. An exclusive RAM
directory consumes the worker before the first read. Failed sysfs reads stop
explicitly; a model caught shell conditional handling retaining a prior size,
which is now covered by a refusal test.

The host pins the fresh cohort through the existing UART/SSH controls, checks
the foreground worker's retirement, receives each fixed RAM file once, and
verifies size, digest and repeated bytes. It preserves all six private snapshots
before strict GPT parsing. An unfamiliar PMBR or GPT remains unqualified and
available for later analysis, with no repair. Raw copies, partition GUIDs and
misc contents remain outside Git, Nix and wiki attachments. Source/model tests
and a reviewed packet precede any new hardware approval or capture.

## Evidence and references

Local raw evidence is outside Git under
`~/Sources/linux/pixel8-shiba/artifacts/storage-coexistence-20261103/` and the
qualified stage 71/90 directories. Never commit raw partition backups or keys.
Keep task state in Vikunja Development/shiba, technical decisions in XWiki and
the sole Obsidian vault. Leave instantnoodle untouched.

- [GrapheneOS update behavior and controls](https://grapheneos.org/usage#updates).
- [AOSP Virtual A/B and shared dynamic partitions](https://source.android.com/docs/core/ota/virtual_ab).
- [Android metadata encryption and KeyMint](https://source.android.com/docs/security/features/encryption/metadata).
- [Pixel 8 bootloader anti-rollback guidance](https://developers.google.com/android/images#special-instructions-for-updating-pixel-devices-to-the-may-2025-monthly-release).
- [Zuma F2FS configuration](https://android.googlesource.com/device/google/zuma/+/refs/heads/main/conf/f2fs/fstab.zuma.f2fs).
- [UEFI native-block GPT and protective MBR format](https://uefi.org/specs/UEFI/2.10/05_GUID_Partition_Table_Format.html).

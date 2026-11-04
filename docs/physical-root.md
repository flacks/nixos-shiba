# Physical encrypted root on Shiba

The physical-root profile composes the reviewed provisioned-root kernel with
Mobile's existing authenticated SSH unlock, RNDIS link and PID 1 watchdog
handoff. It is separate from the qualified encrypted RAM-root profile. This
source does not provision a partition or authorize a phone operation.

Select `profile = "physical-root"` in `nix/evaluate-shiba.nix` and supply
`rootLayoutDigest` from the separately validated and reviewed GPT proposal.
The evaluator selects `kernel-root-mobile` and the additional conditional
Mobile patch. Default evaluation keeps the RAM source, kernel and products.
Keep the actual metadata and partition identities outside Git and Nix inputs.

The profile opens `/dev/disk/by-partlabel/nixos-root` as `mobile-root`, mounts
ext4, and forbids automatic formatting, resizing, discards and automatic key
providers. Unlock still uses the existing key-only SSH passphrase path. It does
not upload a root container or consume RAM for the installed filesystem.

## Layout verification and write admission

The task starts only in PID 1 with the exact root kernel release, a mounted
`/run` tmpfs, the expected native 4 KiB disk geometry and a read-only disk. It
holds a read-only descriptor to the actual `sda` block device, then uses owned
BusyBox children to read six primary and five backup native blocks. Reopening
the inherited descriptor with `iflag=direct` lets BusyBox apply direct I/O.

The canonical encoding is the ASCII domain `shiba-physical-root-layout-v1`
followed by a NUL, then these byte ranges in order:

| Snapshot | Offset | Bytes | Meaning |
| --- | ---: | ---: | --- |
| Primary | 0 | 512 | Protective MBR |
| Primary | 4096 | 92 | Primary GPT header |
| Primary | 8192 | 16384 | Complete reserved entry array |
| Backup | 0 | 16384 | Complete mirrored entry array |
| Backup | 16384 | 92 | Backup GPT header |

`tools/shiba_physical_root_layout.py` defines the same encoding for the reviewed
producer. It is a fingerprint codec, not a GPT parser or CRC validator. Before
choosing a digest, independently validate both proposed copies against the
preserved originals and the accepted layout. The encoding binds all interpreted
header/table bytes, CRC fields and attributes. Undefined PMBR/header padding is
excluded. Boot attributes are bound strictly: a legitimate change needs a new
reviewed binding, not an automatic mask or adoption of the observed disk.

Only a matching SHA256 allows the fixed `1` request to the unique kernel
`shiba_root_write` attribute. PID 1 continues feeding during each bounded owned
helper, including that potentially blocking sysfs write. The task requires a
successful child exit, an armed grant and cleared disk/root read-only flags.
The kernel independently checks the live provisioned partition objects and
fences writes to the root extent before DMA. Its grant lasts until a new kernel
boot; it is not revoked under active filesystem I/O.

Success removes raw captures and publishes a private opaque readiness receipt.
Failure retains the private captures for authenticated debugging and publishes
no readiness. The original Android layout, which has no partition 35, reaches
the fingerprint refusal before any grant request.

## Handoff and remaining qualification

The physical-root dependency precedes LUKS unlock. Before `switch_root`, the task
requires an actual LUKS2 mapper with exactly `sda35` as its slave, the same block
device mounted at `/mnt` as writable ext4, and resolved immutable root-owned
generation, init and watchdog artifacts on that filesystem. Verification occurs
before SSH retirement or watchdog transfer. This preserves multi-hop rooted
generation resolution and the existing stage 1 process ownership.

Host and native namespace controls model block/sysfs/mount identities explicitly.
They do not prove physical grant admission, installed-root I/O, power-loss
durability or changed-layout Android update compatibility. A reviewed backup,
4 KiB GPT writer/restore procedure, deliberate Android userdata recreation and
fresh hardware approval remain prerequisites for provisioning. The intended
32 GiB Android / approximately 196.83 GiB encrypted Linux split is not applied.

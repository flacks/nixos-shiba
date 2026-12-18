# Physical encrypted root on Shiba

For the on-screen keyboard, use the [handheld profile](handheld.md).
This page describes the original SSH-only profile and the layout checks
shared by both profiles.

The physical-root profile composes the reviewed provisioned-root kernel with
Mobile's existing authenticated SSH unlock, RNDIS link and PID 1 watchdog
handoff. It is separate from the qualified encrypted RAM-root profile. This
source does not provision a partition or authorize a phone operation.

Select `profile = "physical-root"` in `nix/evaluate-shiba.nix` and supply
`rootLayoutDigest` from the separately validated and reviewed GPT proposal.
The evaluator selects `kernel-display-console-mobile` and the additional
conditional Mobile patch. Default evaluation keeps the RAM source, kernel and
products.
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

## Early visible console

The physical-root profile enables `mobile.boot.stage-1.shibaDisplayConsole`,
which appends `profiles/shiba-display-messages.sh` to the stage-1 early init.
The kernel for this profile is the console variant: it reserves ABL's splash
buffer at `0xfac00000` as `no-map`, scans it out through simpledrm and fbcon,
and after snapshotting DECON0's handoff performs one bounded, verified
read-modify-write of `TRIG_CON` (`0x3070` to `0x3061`). The panel is command
mode, so without that unmask the inherited frame stays frozen.

`pkgs/dtb-display-console` compiles the overlay and merges it over signed base
tree 3 with `fdtoverlay`; the result is the boot image DTB. The two markers are
bounded and the script is a no-op without `/dev/tty0`, so UART logging continues
on kernels without a VT console. The panel console and the LUKS prompt were
verified on hardware in one RAM boot (2026-11-24), together with the reviewed
GPT digest, the kernel write grant, the SSH unlock and a running stage-2 system.

The console kernel also carries the qualified HSI2C11 path (`I2C_EXYNOS5`,
inherited PERIC1 clocks, the adapter, bounded transfers and the read-only
repeater probe). That is the bus for the touch controller and backlight
clients. No client is bound, no scan or write is enabled, and `I2C_CHARDEV`
stays off. This does not yet provide touch input or brightness control.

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

## Temporary installer

Build a second RAM boot image from the physical-root profile by passing
`profiles/physical-root-installer.nix` as its additional configuration. Supply
`seedBytes` and `seedSha256` from the sealed seed receipt. The installer puts
the staged image in a 3 GiB `/run` tmpfs and uses the same kernel and reviewed
GPT fingerprint. The normal physical-root boot image uses its existing
authenticated unlock and handoff.

Prepare the seed on the host with `tools/shiba-prepare-physical-root-seed.py`.
It takes the read-only legacy ext4 image, a new destination and the original
SHA256. The legacy `make_ext4fs` seed was clean at its original size, but its
reserved inode 7 length fell below the rebuilt block map after expanding to
51,593,723 blocks. The helper sets the length used by e2fsprogs for a new
resize inode. It checks both images with read-only `e2fsck` and allows changes
only in the low and high size words of inode 7. The stage 119 seed changed
four bytes. [e2fsprogs resize inode initialization](https://github.com/tytso/e2fsprogs/blob/v1.47.4/lib/ext2fs/res_gdt.c)

Verify both GPT copies and the partition map after GrapheneOS recreates
userdata and finishes setup. Derive a new binding if boot attributes changed.
After hardware approval and a fresh UART-pinned SSH identity, send the sealed
seed to `/bin/shiba-root-install receive` over SSH without a PTY. The command
requires the PID 1 layout receipt and live write grant. It admits one upload
per boot and publishes the file only when the exact size and SHA256 match.

Run `/bin/shiba-root-install install` through the authenticated SSH terminal.
Cryptsetup prompts for a private passphrase and confirmation, then prompts
again to open the new LUKS2 container. The helper refuses recognized filesystem
signatures and partial primary or secondary LUKS headers. It writes only
through the temporary mapping backed by `sda35`, using 4 KiB LUKS2 sectors and
a 16 MiB data offset. The mapper is distinct from the normal boot mapper so
Mobile stage 1 keeps waiting while installation is in progress.

The installer syncs and directly reads back the exact ext4 seed before any
expansion. It checks ext4 before growth and checks it again at the mapped
capacity of 211,327,889,408 bytes. It closes the mapper before reporting
success. A failed attempt keeps the one-use marker and leaves any header for
inspection. After a successful install, boot the ordinary physical-root
image from RAM, unlock it over SSH and verify the installed generation,
USB networking and watchdog handoff.

The host loop test uses the same shell transaction with real cryptsetup,
device-mapper and e2fsprogs. The full-size run reopened the normalized seed
read-only and verified the generation and canaries outside the test extent.
The first physical run must still verify UFS behavior and the subsequent
Mobile NixOS boot.

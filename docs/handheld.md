# Shiba handheld development boot

The development Pixel 8 has booted the existing encrypted system both over
USB and from [internal slot B](#slot-ownership). The v2 image supplies the
kernel and first stage over USB. The v4 image embeds stage 1 in the kernel.
Unlocking mounts the installed ext4 root read-write. Stage 2 comes
from the installed generation, so a normal login and system changes persist.
Building a new first stage does not upgrade that generation.

## Build

Use a Nix host with access to the locked inputs and an aarch64-linux builder.
Keep the owner inputs and generated image in a private directory outside Git.
The inputs are one Ed25519 **public** key for SSH, the independently reviewed
64-character layout digest from provisioning and the qualified merged Shiba
display DTB. The [layout encoding](physical-root.md#layout-verification-and-write-admission)
binds this boot to that device. Never replace the expected digest with an
unreviewed reading from the phone. The public key and digest are visible in
the Nix store. No passphrase or private key belongs in these inputs.

From this checkout, with the Android `mkbootimg` and `unpack_bootimg` tools
and Python 3.10 or newer available, run

```sh
set -eu
umask 077
export SHIBA_PUBLIC_KEY="$HOME/.ssh/id_ed25519.pub"
export SHIBA_LAYOUT="$HOME/shiba-private/layout"
dtb="$HOME/shiba-private/display.dtb"
output="$HOME/shiba-private/handheld-1.img"

profile='let
  src = builtins.getFlake ("git+file://" + builtins.getEnv "PWD" + "?shallow=1");
  handheld = import ./nix/handheld.nix {
    inherit (src) inputs;
    authorizedKey = builtins.getEnv "SHIBA_PUBLIC_KEY";
    layoutFile = builtins.getEnv "SHIBA_LAYOUT";
  };
in handheld'
kernel=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.kernel-handheld)
initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.initialRamdisk")
python3 -B tests/handheld-image.py "$kernel" "$initrd/initrd" "$dtb" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --kernel "$kernel" --ramdisk "$initrd/initrd" \
  --dtb "$dtb" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$output"
```

The packer checks the kernel image, normalized config, release, DTB, stage 1
policy, key and essential initrd files. It unpacks the result to compare the
header and each payload. It refuses an existing output. The metadata matches
the temporary boot format used for this hardware. The packer cannot install
or sign an Android slot image.

## Single-image v4 boot

The optional `embeddedKernel` uses the same stage 1 with the Android v4
boot format. The output is a single `boot.img` for qualification over USB.
It carries no DTB or external ramdisk. The kernel
uses its built-in XZ archive and ignores the Android initramfs passed by the
bootloader. The vendor kernel boot image still supplies the DTB. The v2
image above remains the recovery path.

On the development Pixel, `fastboot boot` of `handheld-2` reached the
touch keyboard and unlocked the same installed LUKS2 generation as v2.
Linux reported the expected embedded kernel configuration, two matching
DPP samples and simpledrm on the registered platform device. The display,
Goodix, brightness readback, high-speed USB and watchdog checks passed.
All 14 boot-component partition write counters stayed at zero. The separate
slot trial below used this exact image.

Use the profile variables above, the `lz4` CLI and the December 2026121001
factory ZIP with its detached signature. Keep the factory images and
outputs outside Git. This board was checked at base index 3, overlay 18.
Requalify the indices, stock tree and release when the installed firmware
changes. The audit verifies the factory release on the host. It cannot
identify the running slot on a connected device.

```sh
factory="$HOME/shiba-private/shiba-install-2026121001.zip"
audit="$HOME/shiba-private/stock-2026121001.json"
nix run .#shiba-stock-boot-audit -- "$factory" --device-tree 3 18 > "$audit"
embedded=$(nix build --no-link --print-out-paths --impure --expr "$profile.embeddedKernel")
python3 -B tests/handheld-image.py --v4 "$embedded" "$initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
v4="$HOME/shiba-private/handheld-2.img"
python3 -B tools/shiba-handheld.py --kernel "$embedded" --ramdisk "$initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$v4"
```

The packer checks the linked kernel configuration and initramfs against
the expected bytes using `System.map`. It verifies the legacy LZ4 payload,
the empty Android ramdisk and the unpacked header. The stock tree lacks the
v2 framebuffer reservation and display node. The experimental driver excludes
the page-aligned scanout from the linear map after checking for memory
conflicts. It requires two matching hardware samples before registering the
1080×2400 framebuffer. These checks are specific to the development board.

## Boot over USB and verify

Keep a known-good recovery image and a record of the installed SSH host key.
Select the intended Pixel by serial and confirm the product is `shiba` in
bootloader fastboot. Check both slots before every boot. With the regular
USB data cable connected, use `fastboot -s "$SHIBA_SERIAL" boot "$output"`
for v2 or `fastboot -s "$SHIBA_SERIAL" boot "$v4"` for the v4 experiment.
No flashing, slot selection, partitioning or enrollment is part of this test.

Enter the existing disk passphrase on the handset. The keyboard and
authenticated SSH use one serialized opener. Completion dismisses the prompt
and stage 1 retires its SSH sessions. With the host USB network configured,
use the installed system's independently pinned SSH host key. Set
`SHIBA_KNOWN_HOSTS` to the matching known-hosts file. The optional argument
to the check is the expected absolute NixOS system store path.

```sh
ssh -T -b 172.16.88.1 -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile="$SHIBA_KNOWN_HOSTS" \
  root@172.16.88.2 sh -s < tools/shiba-handheld-check.sh
```

Expect `/dev/mapper/mobile-root` on `sda35`, ext4 mounted read-write, the
expected installed generation and an active watchdog. For another boot use
a clean systemd reboot. The handheld profile omits experimental suspend and
GPU sequencing.

### Slot ownership

**Two attempts remained on B after the first installed boot.** Check the
current counters before restarting. The development phone's unlocked
bootloader accepted the tested v4 image in `boot_b`. A normal fastboot
restart loaded it from storage. Only `boot_b` was flashed. A's images,
both `vbmeta` images and the AVB settings were left intact. This result
does not establish cold power-on, automatic fallback or locked-device boot.

| Checkpoint | GrapheneOS A | B |
| --- | --- | --- |
| Before trial | Active, successful, 2 retries | Successful flag set, also unbootable, 2 retries |
| After writing B | Active, successful, 2 retries | Bootable, unconfirmed, 3 retries |
| After selecting B | Successful, 2 retries | Active, unconfirmed, 3 retries |
| After NixOS startup | Successful, 2 retries | Active, unconfirmed, 2 retries |

The handset accepted the on-screen passphrase. Pinned SSH confirmed a new
boot, the expected kernel configuration, the same installed generation,
no failed systemd units and a running watchdog. The 1080×2400 framebuffer,
Goodix, brightness readback and high-speed USB checks passed.

Read the slot flags over the same authenticated link without rebooting.
This reports the selected slot, which can differ from the source of a
temporary USB kernel.

```sh
ssh -T -b 172.16.88.1 -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile="$SHIBA_KNOWN_HOSTS" \
    root@172.16.88.2 bash -s < tools/shiba-slot-status.sh
```

The reader uses the Pixel [DevInfo slot layout](https://android.googlesource.com/device/google/gs-common/+/755a64eca6e84e1dbcf9bc5b79d4e5e20ec6d331/bootctrl/aidl/DevInfo.h)
and observed version 3.19. It reports status only. The
[Pixel boot HAL](https://android.googlesource.com/device/google/gs-common/+/755a64eca6e84e1dbcf9bc5b79d4e5e20ec6d331/bootctrl/aidl/BootControl.cpp)
also handles anti-rollback during boot confirmation. A NixOS success
mechanism needs separate review. This test never requested a counter
change or wrote `devinfo` from Linux.

#### Read-only preflight

Run the [signed factory audit](stock-boot-audit.md#prepare-a-matching-boot-image)
and export the matching `boot_a.img`
and `boot_b.img` to a private recovery directory. With the development
handset running the installed system, collect two independent reads. Keep
the measurements, key material and every image outside Git.

```sh
set -eu
umask 077
private="$HOME/shiba-private"
for pass in 1 2; do
    ssh -T -b 172.16.88.1 -o BatchMode=yes -o StrictHostKeyChecking=yes \
        -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile="$SHIBA_KNOWN_HOSTS" \
        root@172.16.88.2 bash -s < tools/shiba-slot-read.sh > "$private/slots-$pass.txt"
done
cmp "$private/slots-1.txt" "$private/slots-2.txt"
python3 -B tools/shiba-slot-check.py "$private/slots-1.txt" "$private/restore" \
    "$private/shiba-install-2026121001.zip" "$private/shiba-install-2026120601.zip"
```

The reader checks the partition labels, capacities and Linux write counters.
It samples the first byte of the boot command and the
[Virtual A/B record](https://android.googlesource.com/platform/bootable/recovery/+/refs/heads/main/bootloader_message/include/bootloader_message/bootloader_message.h)
before and after reading. It sends just status and digests. The checker
pins the two audited ZIPs by SHA256 and compares 18 ranges per slot,
including the ten bootloader payloads and modem at their exact factory
lengths. It also checks both full 64 MiB recovery images. This takes
Python 3.11 or newer. It excludes calibration, Android user data and shared
logical partitions. A pass describes those reads only. It cannot prove the
old Android system in B could boot.

After this specific trial, repeat the capture in fresh files and add
`--installed-b "$v4" --tested-sha256 "$tested_digest"` to the checker.
Use the SHA256 recorded at the earlier USB boot. The normal stock check
should reject the modified B. On this device all 19,009,536 bytes matched
the tested image. The remainder of the 64 MiB partition matched its prior
contents, and all other 35 ranges matched the two preflight reads.

#### Boot and update policy

Before any slot test, verify the serial and USB port, unlocked Shiba
bootloader, active and successful A, both slot flags and retry counts,
64 MiB boot partitions, adequate download limit and the reviewed bootloader
version. Require [snapshot-update-status](https://source.android.com/docs/core/ota/virtual_ab/implement)
to be `none` in fastboot as well. Do not interrupt or cancel a merge.

[Android A/B updates](https://source.android.com/docs/core/ota/ab) target the
unused slot. Treat B as expendable when Android runs from A. Preserve a
separate bootable USB recovery image. After an update identify the active
successful Android slot again and requalify both releases, boot inputs,
recovery images and the root layout. Never restore a previous release over
a new update. Keep Android's updater and AVB settings intact.

[Android boot control](https://source.android.com/docs/core/architecture/bootloader/updating)
tracks successful boots and remaining attempts. Selecting a slot can clear
its successful flag. The handheld system has no success recorder yet.
Keep the successful Android slot available for fallback. If a manual return
is needed, verify the slot identity and update state in fastboot before
selecting the known Android slot, then let Android finish booting. Treat
restoration of an overwritten boot image as a separate operation. Restoring
its bytes alone does not restore boot metadata.

## Reproduce the source and host checks

The kernel changes are in linux-shiba at
`653d64d4830a8624dd23bb84768cd2e19a035c40`. The patch in this repository
also includes the changes between the display input and the start of that
branch. Verify the export from the repository root with

```sh
git -C "$LINUX_SHIBA" diff --full-index \
  09ac6006529185153917d191df04bb463337e522 653d64d4830a8624dd23bb84768cd2e19a035c40 \
  -- drivers include | cmp - patches/shiba-handheld.patch
mobile=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.mobile-touch-root-source)
sh tests/handheld.sh "$LINUX_SHIBA" "$mobile" "$(command -v ruby)"
nix build --no-link .#packages.aarch64-linux.kernel-handheld-mobile
```

For the complete host tests use linux-shiba at
`a3746773507d48345572ebd994de7291f04996a1`, which includes the additional
v4 patch. Verify that patch independently with

```sh
git -C "$LINUX_SHIBA" diff --full-index 653d64d4830a a3746773507d | cmp - patches/shiba-v4-handheld.patch
```

Use a matching Linux checkout for the host tests, plus Python, Ruby, a C
compiler and UBSan. The last build checks the Mobile NixOS adapter against
its own reference, including built-in driver metadata. The boot packer takes
the plain `kernel-handheld` output.

## Automatic unlock milestone

Reuse the Mobile NixOS LUKS provider interface used on OnePlus 8. Shiba needs
a Pixel-specific key service. The vendor manifests identify Trusty KeyMint
as the default instance and Citadel as StrongBox. Prior experimental kernel
communication with Trusty does not establish that KeyMint works in stage 1.
The handheld profile rejects automatic providers for now.

### Hardware-info probe

Build the standalone diagnostic with
`nix build .#packages.aarch64-linux.shiba-keymint-info`. The package runs
the real client against a simulated packet service on the ARM builder.
On a diagnostic boot with an existing 64-bit Trusty IPC device, run
`shiba-keymint-info --get-hardware-info`. The current handheld kernel has
no `/dev/trusty-ipc-dev0` and the diagnostic exits with status 1 there.
The previous kernel-only AoC experiment also left that device disabled.

The client connects to the fixed service used by the
[AOSP Trusty HAL](https://android.googlesource.com/platform/system/core/+/a3b721a32242006b59cb12bd62c9133632af3a2d/trusty/keymint/src/keymint_hal_main.rs)
and sends only the [hardware-info request](https://android.googlesource.com/platform/system/keymint/+/fda4e68d32f8dfc103e0283b4bfc41503ecfb19f/wire/src/types.rs).
It accepts one complete response with a positive version, a reported TEE
security level, short printable names and a timestamp requirement flag.
It skips HAL setup and never asks for a key. An incompatible implementation,
service error or timeout fails the probe. A successful response establishes
communication only. Key release, key custody and boot policy require separate
tests. The diagnostic is excluded from all boot profiles.

### Qualification sequence

1. Verify Trusty IPC and the read-only capability query in a recovery boot.
   Test wrapping and releasing disposable data across cold boots.
2. Determine whether an untrusted replacement kernel can also request release.
   The [Android attestation specification](https://source.android.com/docs/security/features/keystore/attestation)
   describes the unlocked boot state. Hardware custody alone does not establish
   an authorized boot image. Record which boot, rollback and update states
   permit release before using a disk key.
3. Test a bounded provider on a disposable LUKS image. Require a genuine
   mapping and automatic fallback to the independent passphrase on failure,
   including a missing device, timeout or unusable envelope. Keep the wrapped
   envelope outside the public source and the plaintext outside the store,
   arguments, logs and persistent files.
4. Treat real enrollment as a separate operation. Preserve and test the
   recovery passphrase before changing any existing keyslot.

Next boot milestones are a verified return to Android and reliable NixOS
boot confirmation across restarts. Then bring up Wi-Fi, a touch-oriented
Wayland session, charging and audio. Keep deep sleep experiments on the
recovery profile until wake is reliable.

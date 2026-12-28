# Shiba handheld development boot

The development Pixel 8 has booted the existing encrypted system both over
USB and from [internal slot B](#slot-ownership). The v2 image supplies the
kernel and first stage over USB. The v4 image embeds stage 1 in the kernel.
Unlocking mounts the installed ext4 root read-write. Stage 2 comes
from the installed generation, so a normal login and system changes persist.
Building a new first stage does not upgrade that generation.

**Current boot path.** The [Wi-Fi build](#wi-fi-storage-trial) runs from
confirmed slot B. A normal systemd reboot starts the installed system
with automatic KeyMint unlock and Wi-Fi. A remains successful with
GrapheneOS, and the [System Updater client is paused](#system-updater-pause).
The paired USB loader requires A selected.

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

Use the profile variables above, the `lz4` CLI and the signed factory
ZIP matching the selected slot. The packer recognizes the paired
archive and vbmeta hashes for `2026121001` and `2026121601`. Both
audits produced the same merged device tree. The example uses A.
For B, substitute `2026121601` in both paths. Keep all images and
audits outside Git. This board was checked at base index 3, overlay 18.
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

### USB-Cereal on the installed handset

Connect the adapter and both host leads **before boot**. The replacement
adapter received a full slot B boot at 115200 8N1. The early console kept
printing after unlock. This kernel provides no `/dev/ttySAC0` login terminal.
The test exercised serial receive only. USB data negotiated high speed and
carried a 1 MiB SSH echo that matched byte for byte.

The original `handheld-2` uses the inherited USB configuration. It has
`CONFIG_SHIBA_USB_HANDOFF=y` and Type-C disabled. Switching from a direct
cable to USB-Cereal on a running phone lost RNDIS until reboot. Earlier
temporary kernels recovered on reconnect with an IRQ-driven MAX77759 port
manager. That driver is absent from the original profile and included in
the [current installation](#updating-b-to-the-automatic-reconnect-image).
On the original profile keep the adapter seated during SSH work. If data
drops, a running early console can still show progress, but it cannot
issue a reboot. Use a local clean restart if possible.

Use `tools/shiba_uart_capture.py` with a fresh private directory and the
identified adapter. Start before restarting the phone. Keep the capture and
both SSH records outside Git. A capture can contain identifying information.
Check the USB port, product, device identity and route to `172.16.88.2`
independently. Supply the previously pinned installed Ed25519 host entry in
`SHIBA_KNOWN_HOSTS`. Use a single plain entry for this IP and owner-only
regular files. Set `log` to the current boot's `uart-screen.private.log`.

While waiting at the LUKS keyboard, compare the **candidate** key with
the printed Dropbear key and fingerprint. Only use that candidate for a
strictly pinned stage 1 SSH connection if the check succeeds.

```sh
umask 077
work=$(mktemp -d)
ssh-keyscan -T 3 -t ed25519 172.16.88.2 | grep -v '^#' > "$work/early"
python3 -B tools/shiba-handheld-uart.py "$log" --trial usb-reconnect-2 \
  --installed-known-hosts "$SHIBA_KNOWN_HOSTS" --locked-known-hosts "$work/early"
```

### Enter the disk passphrase over USB SSH

The installed image allows both touch and SSH input. To use the host
keyboard, leave the Pixel at the LUKS screen. The operator doing the boot
can run the following in place of the manual candidate check above. Use the
current boot's private UART capture and the independent installed host entry.
For a temporary kernel, supply its actual trial name.

```sh
tools/shiba-unlock.py --prepare "$log" --trial usb-reconnect-2 \
  --installed-known-hosts "$SHIBA_KNOWN_HOSTS"
```

The helper checks the candidate key against UART and saves only the verified
public entry in `$XDG_RUNTIME_DIR/shiba-stage1.known_hosts`. Each boot needs
fresh verification. A failed preparation clears the previous entry.

Once the operator confirms readiness, run `tools/shiba-unlock.py` (or
`shiba-unlock` if linked on PATH) in your own interactive terminal on the
same host under the same account. It connects as root over USB with the
authorized Ed25519 identity, checks the pinned key, and runs
`/bin/mobile-luks-unlock mobile-root` with a terminal. Enter the disk
passphrase at the hidden prompt and press Enter. Leave the on-screen
keyboard alone. SSH may disconnect as the installed system takes over.
Use `shiba-unlock --forget` to clear the temporary host entry.

If verification fails, use the touch keyboard or repeat the capture on the
next boot. Leave normal SSH host checking enabled. The helper leaves the
installed system's known-hosts file unchanged.

The operator used `shiba-unlock` on both the temporary `keymint-test-1`
boot and the following `usb-reconnect-2` boot from confirmed B. Each used a
different early host key verified against its own USB-Cereal capture. Both
reached the installed system with the same installed SSH identity and the
encrypted root mounted. The normal boot passed a 1 MiB USB round trip and
all 36 boot image ranges matched the installation record.

For an automated terminal readiness check, keep the local terminal open
while checking the remote TTY and `mobile-root.ready`. A probe with
standard input connected to `/dev/null` exited with SSH status 255 during
the first test. The operator's interactive command succeeded. A probe
with an open local pseudo-terminal succeeded on the second boot.

### Verify the transition to the installed system

After unlock, wait for the stage 2 key on UART. Fetch the stage 1
record over the independently authenticated installed connection and
compare both keys with the same capture.

```sh
ssh -T -b 172.16.88.1 -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile="$SHIBA_KNOWN_HOSTS" \
  root@172.16.88.2 cat /run/boot/ssh-host-key > "$work/record"
python3 -B tools/shiba-handheld-uart.py "$log" --trial usb-reconnect-2 \
  --installed-known-hosts "$SHIBA_KNOWN_HOSTS" --boot-record "$work/record"
```

Use the expected `--trial` for a temporary image. The checker accepts a
complete line boundary within 16 MiB and rejects mixed boots, unexpected
trials and key reuse between stages. It performs offline comparisons only.
It cannot establish cable identity, log freshness or boot integrity.

### USB reconnect

The opt-in `usb-reconnect-1` image uses the handheld v4 root, display and
touch keyboard. It adds the fixed-sink TCPM driver and peripheral role
switch. It omits Trusty and the slot confirmation interface. Use the
same build variables and verified factory audit as above.

```sh
probe=$(nix build --no-link --print-out-paths --impure --expr "$profile.reconnectKernel")
image="$HOME/shiba-private/usb-reconnect-1.img"
python3 -B tests/handheld-image.py --reconnect "$probe" "$initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --reconnect --kernel "$probe" --ramdisk "$initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Follow the [USB boot checks](#boot-over-usb-and-verify). Use only
`fastboot -s "$SHIBA_SERIAL" boot "$image"`. Keep USB-Cereal seated through
unlock. On the installed system, run the following helper over the pinned
SSH connection. Verify the USB route and device identity before each step.

```sh
usb_check() {
    ssh -T -b 172.16.88.1 -o BatchMode=yes -o StrictHostKeyChecking=yes \
      -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile="$SHIBA_KNOWN_HOSTS" \
      root@172.16.88.2 sh -s -- "$1" < tools/shiba-handheld-usb.sh
}
usb_check probe
```

`probe` creates the I²C client on the remapped HSI2C11 adapter and
checks the MAX77759 identity and GPA8.3 IRQ. The interrupt stays disabled.
Before arming, expect CC `0x13` (CC1) or `0x1c` (CC2), cable power present,
switch `0x09`, role `0x0a`, BC control `0x81` and BC status `0x01`.
Each allowed CC value has Rd selected and the same Rp on one pin only.
After handoff, TCPM can change the role register to `0x0e` or `0x0b`.
Run `usb_check arm` on that connection. It requires high-speed USB,
carrier and a clear alert register. The first confirmed detach transfers
the port to TCPM. Reconnect to the same host in the same orientation,
then run `usb_check check`. Expect a partner, device and sink roles,
carrier, high speed, zero errors and a running IRQ. Repeat the cable cycle
without arming again. Keep the boot ID constant across the tests.

The controller retains its autonomous charger policy. The pilot requests
neither VBUS sourcing nor PD negotiation and never writes the vendor USB
data switch. Other hosts, adapters and chargers are unqualified.
Rebooting normally removes the pilot.

#### Automatic activation before unlock

`usb-reconnect-2` pairs the same driver with a dedicated first stage.
Use the two matching outputs below. The packer rejects a manual image
with the early task or an automatic image without the expected helper.

```sh
auto_kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/usb-reconnect-2.img"
python3 -B tests/handheld-image.py --auto-reconnect "$auto_kernel" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --auto-reconnect --kernel "$auto_kernel" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use the same USB boot checks and leave USB-Cereal connected until the
keyboard appears. The task runs after Dropbear starts and before the
physical root check. It allows up to two seconds for carrier on an attached
link and wraps the whole helper in a four-second timeout. It checks that
the disk is still locked and applies the same cable and IRQ checks as
manual activation. On failure, boot continues to local passphrase entry.
A phone that starts without a matching host may still need a reboot to
establish USB. This profile does not enable automatic disk unlock.

Check the locked SSH key against UART with `--trial usb-reconnect-2`.
Before removing the cable, verify that the link under
`/sys/bus/i2c/devices/20-0025/link` is `armed`. After reconnect, verify
the same stage 1 key and boot ID, a closed root mapping and a `managing`
link with no errors. Unlock on the handset. Verify the installed host
key, same boot ID and `usb_check check` after the transition to stage 2.
There is no need to probe or arm again.

#### Host addressing

Each replug creates a fresh RNDIS interface. A manually assigned address
can disappear even after the phone re-enumerates successfully. Hosts
running systemd-networkd can use [30-shiba-handheld.network](../tools/30-shiba-handheld.network)
ahead of a generic Ethernet DHCP rule. It matches the Shiba gadget's
driver, fixed MAC and USB properties. These are shared profile identifiers.
Use only one such gadget and keep checking the independent SSH pin.
For a temporary rule on a specific port, add `Path=` under `[Match]` with
the host link's exact udev `ID_PATH`. Install under `/run/systemd/network/`
until host reboot. On a host supporting `--no-reconfigure`, reload with
`networkctl --no-reconfigure reload` and apply only to the Pixel with
`networkctl reconfigure "$interface"`. Verify the selected network file
and the route from `172.16.88.1` to `172.16.88.2` after re-enumeration.

#### Measured result

On one `usb-reconnect-1` boot the Pixel recovered from three physical
unplugs of USB-Cereal at the handset. Each time the gadget showed
`not attached` with carrier down, then `configured` with carrier up.
Pinned SSH returned to the same boot ID and a 1 MiB echo matched on each
return. The first two tests allowed the host to restore its address.
The third used the port-specific networkd rule alone. The controller
recorded 27 IRQ thread calls, six CC events, eight power events and zero
errors. Both slot records matched the preflight and all 14 boot-component
write counters stayed zero.

On two USB boots of the same `usb-reconnect-2` image, UART showed the
port armed between Dropbear startup and the LUKS task. On the first boot
the first unplug occurred after unlock. SSH returned automatically and
a 1 MiB echo matched. On the second boot the first unplug occurred at
the passphrase keyboard. The host regained its route 11 seconds after
removal, including the unplug interval. The same Dropbear key, boot ID
and 1 MiB echo were verified on both sides of the unplug. The root
mapping was still absent. The driver changed from `armed` to `managing`,
reported the sink and device roles, and recorded zero errors.

After on-screen unlock the installed SSH key matched UART, the boot ID
was unchanged and the port stayed in `managing`. A second cable cycle
recovered automatically in the installed system. The host regained its
route 11.9 seconds after removal and the 1 MiB echo matched again. The
two cycles used the temporary networkd rule with no host address repair.
The driver counted 17 IRQ thread calls, four CC events, nine power events
and zero errors at the final check. Both boots preserved all 36 measured
boot ranges and both slot records.

On that same boot the operator moved the adapter's data cable directly
to the phone, then moved it back to USB-Cereal. The route returned in
10.6 and 10.2 seconds from removal. Both high-speed links passed a 1 MiB
SSH echo with the same boot ID and zero controller errors. Both reported
`0x1c`. The original kernel and helper accepted only `0x13` at startup,
even though TCPM handled both orientations after the first detach.
The revised kernel and helper accept both readings at startup and retain
the same VBUS, switch, charger detection and IRQ checks.

The revised image booted twice over USB. With USB-Cereal on CC2, the
running kernel notes and embedded helper matched the build before unlock.
The port armed on CC2, survived an unplug at the passphrase prompt and
kept the same SSH identity until local unlock. After unlock, switching
to a regular cable recovered on the same boot. For the second boot the
regular cable stayed in the phone through startup and unlock. The port
was armed on CC2 with no IRQ calls yet. Switching to USB-Cereal on CC1
then triggered the first detach, registered TCPM and restored the host
route 18.9 seconds after removal. The installed SSH key and boot ID
matched, a 1 MiB echo passed and the controller recorded no errors.
The host used the port-specific networkd rule throughout the swaps.
All 36 boot ranges still matched the original installation.

### Slot ownership

**Original installation of `handheld-2`.** The phone's unlocked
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
| At both subsequent fastboot checks | Successful, 2 retries | Active, unconfirmed, 1 retry |
| After manual confirmation from USB | Successful, 2 retries | Active, successful, 1 retry |
| After a normal systemd reboot | Successful, 2 retries | Active, successful, 1 retry |

The retry count stayed at one through the normal reboot. A successful
slot no longer relies on its remaining attempts. Future flashes or slot
selection can change that status. There was no need to reselect B.

The handset accepted the on-screen passphrase. Pinned SSH confirmed a new
boot, the expected kernel configuration, the same installed generation,
no failed systemd units and a running watchdog. The 1080×2400 framebuffer,
Goodix, brightness readback and high-speed USB checks passed.

#### Updating B to the automatic reconnect image

The first reconnect update installed the two-orientation
`usb-reconnect-2` build in `boot_b`. The trial tag also appears on temporary boots and on
the earlier single-orientation build. To identify the running build,
compare the live kernel notes with the bytes between `__start_notes` and
`__stop_notes` in the raw Image using offsets relative to `_text` from
its System.map. Check the normal boot path and full partition separately.

Before this update, two fresh reads matched all 36 expected ranges.
The recovery copy of the previous B partition was reconstructed from
the tested `handheld-2` image and the untouched factory suffix. Its full
64 MiB digest matched the live readback. Preserve this copy privately.
The new payload was larger, so writing it also replaced the entire
previous payload. Only the 19,083,264-byte prefix of `boot_b` was sent.
The bootloader kept B active and reset it to unconfirmed with three
attempts. There was no slot selection command.

The storage boot armed on CC1, unlocked the installed system and left
two attempts. The kernel notes matched the tested build, the entire
partition matched the new payload plus the previous suffix, and the other
35 ranges were unchanged.

The [maintenance kernel](#manual-b-confirmation-experiment) booted from
USB with B still active and two attempts remaining. Two private 8 KiB
reads matched, and the dry run left the record unchanged. After the
one-time confirmation, both readbacks matched the backup except for B's
success bit. Both slots reported success with two attempts remaining.
After a normal systemd restart, B stayed active with the same flags
and retry counts. The kernel notes, installed generation, both SSH
identities and all 36 measured ranges passed again. The maintenance
interface was absent and the boot metadata disk was read-only.
The first USB-Cereal unplug on that storage boot switched the port
from `armed` to `managing`. With the temporary networkd rule, the host
regained the route 11 seconds after removal. Pinned SSH returned to
the same boot, a 1 MiB echo matched and the controller had zero errors.
The fix survived a restart. The workstation loses its
`/run/systemd/network` rule on restart.

#### Checking slot flags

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
also handles anti-rollback during boot confirmation. The separate
[maintenance experiment](#manual-b-confirmation-experiment) changed only
B's success bit. It made no request to update anti-rollback counters.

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

To verify an installed image, repeat the capture in fresh files and add
`--installed-b "$v4" --tested-sha256 "$tested_digest"` to the checker.
Use the exact installed image path and the SHA256 recorded at its USB
boot. The normal stock check should reject the modified B. The checker
assumes a factory suffix. On this handset the original 19,009,536-byte
payload and then its larger replacement both left a factory suffix.
A shorter replacement could leave part of the previous payload. Check the
entire partition against an independently verified baseline before assuming
that a factory suffix is still present.

#### Boot and update policy

Before repeating the original installation, verify the serial and USB port, unlocked Shiba
bootloader, active and successful A, both slot flags and retry counts,
64 MiB boot partitions, adequate download limit and the reviewed bootloader
version. Require [snapshot-update-status](https://source.android.com/docs/core/ota/virtual_ab/implement)
to be `none` in fastboot as well. Do not interrupt or cancel a merge.

[Android A/B updates](https://source.android.com/docs/core/ota/ab) target the
unused slot. Treat B as expendable when Android runs from A. Preserve a
separate bootable USB recovery image. After an update identify the active
successful Android slot again and requalify both releases, boot inputs,
recovery images and the root layout. Never restore a previous release over
a new update. Preserve AVB and rollback protection. Plan any Android
update as a maintenance window with a tested USB boot available.

[Android boot control](https://source.android.com/docs/core/architecture/bootloader/updating)
tracks successful boots and remaining attempts. Selecting a slot can clear
its successful flag. The normal handheld kernel cannot confirm a new image.
Keep the successful Android slot available for recovery. If a manual return
is needed, verify the slot identity and update state in fastboot before
selecting the known Android slot, then let Android finish booting. Treat
restoration of an overwritten boot image as a separate operation. Restoring
its bytes alone does not restore boot metadata.

#### Return from GrapheneOS

Before the reference boot, two independent captures matched all 36 ranges
with the qualified `usb-reconnect-2` image on B. Fastboot selected A and
reported three attempts. The first RAM boot returned to fastboot after a
bootloader allocation failure on `vendor_boot_a`. The same image then
booted from a fresh fastboot session. Android reported boot complete on
the expected build and slot with the expected vbmeta digest. A was marked
successful with three attempts remaining.

The host requested a clean reboot without checking the update engine's
progress. Fastboot reported no snapshot merge. B had both its successful
and unbootable bits set. The host kept A selected and loaded the verified
NixOS kernel over USB. The encrypted root unlocked by SSH and reached
the installed generation. Two complete reads agreed on the following
comparison against the signed releases.

| Measured ranges | Match |
| --- | --- |
| All 18 on A | `2026121001` |
| B boot, init_boot, dtbo, vbmeta and pvmfw | `2026121601` |
| B vendor_boot and vendor_kernel_boot | `2026120601` |
| B bootloader components and modem | Identical in the two B releases |

The two vendor images differ within the ranges covered by the new signed
descriptors. The NixOS boot image is gone. The empty boot command and
idle merge record did not rule out a partially written update. These
measurements do not identify when the updater stopped or the contents of
the shared logical partitions. Do not select or confirm this B.

To explain a failed check, append
`--diagnose-b-update /private/path/shiba-install-2026121601.zip`
to the original installed-image check. Keep the original A and B archives
and recovery copies as the baseline. The tool pins the additional ZIP by
digest and reports changed ranges matching that update, ranges still on
the original version and unexpected differences. It still exits with
failure for **any** mismatch, even if all changed ranges match the update.
Identical ranges cannot identify an update stage.

#### Checking the newer B boot inputs

The separate read-only `--verify-updated-b` mode compares **all** of B's
measured ranges to the signed `2026121601` archive. A stays pinned to
`2026121001`. Collect two independent reads as above, keep the two full
matching factory boot images in a separate private recovery directory,
and use the new B archive as the second ZIP.

```sh
python3 -IB tools/shiba-slot-check.py "$private/slots-1.txt" "$private/restore-updated" \
  "$private/shiba-install-2026121001.zip" "$private/shiba-install-2026121601.zip" \
  --verify-updated-b "$private/slots-2.txt"
```

For a NixOS trial on this baseline, add the tested v4 image and digest
using `--installed-b` and `--tested-sha256`. This compares the entire
partition against the tested prefix and the **newer** factory suffix.
The original and diagnostic modes retain their earlier pins. Neither
accepts a partial rollout.

Two new captures from the Wi-Fi kernel still failed the newer comparison
at `vendor_boot_b`. An independent comparison also identified
`vendor_kernel_boot_b`. The other 34 ranges matched. Auditing device
tree base 3 and overlay 18 produced the same merged tree for all three
signed releases. The ten loader payloads, modem and signed vbmeta
rollback index also agreed.

An image comparison covers only the measured physical ranges. It cannot
establish Android update completion, the state of logical partitions,
hardware rollback state, or the ability to boot either OS. Inspect
the slot flags and update state separately. The comparison neither
selects a slot nor marks it successful.

#### System Updater pause

On a subsequent normal boot of A, the System Updater path and APK digest
matched the signed `2026121001` installer. The package was
`app.seamlessupdate.client` at `/system/priv-app/Updater/Updater.apk`.
The owner account (user 0) reported `disabled-user` (`enabled=3`) after
the pause. The package was in the disabled system app list with no
running process or scheduled jobs at the final check. This check was made
before leaving Android. The separate update engine service was running.
Its progress was unavailable over ADB.

The [GrapheneOS instructions](https://grapheneos.org/usage#updates-disabling)
describe the reversible switch under **Settings → Apps → Show system →
System Updater**. Choose **Enable** there to resume automatic OS updates,
including security fixes. Leave the updater enabled on devices that need
normal security maintenance. To check this handset from an already
authorized ADB host, use the verified Pixel serial.

```sh
adb -s "$serial" shell pm list packages -s --user 0 -d app.seamlessupdate.client
```

While paused, expect exactly `package:app.seamlessupdate.client`. Check
again on the next Android boot. An empty result alone does not establish
that the updater is enabled.

After the pause, fastboot still reported A active and successful, B
unbootable and no snapshot merge. The verified USB kernel started the
installed encrypted root again. Two further captures matched all 36
previously measured ranges, including the mixed B above. Pausing the
client did not repair B. The handset used USB with A selected until
the separate trial below. Future Android updates can replace NixOS
on B. After an update and any merge, requalify the slots from scratch.

### Wi-Fi storage trial

This trial targeted an unlocked development Pixel with an installed
encrypted NixOS root. The [paired readback check](#checking-the-newer-b-boot-inputs)
identified two older B vendor images after a partial Android update.
Private recovery copies matched the measured ranges. A was selected,
the boot command was empty and no merge was pending. Fastboot wrote
`vendor_boot_b` and `vendor_kernel_boot_b` from the verified
`2026121601` archive. The first write cleared B's unbootable and
successful flags and set its retry count to three.

A fresh temporary NixOS boot with A selected provided two independent
reads. All 18 A ranges still matched `2026121001` and all 18 B ranges
matched `2026121601`. Only the intended two ranges changed. This
establishes the measured boot inputs for NixOS. Android's shared
logical partitions, update completion and bootability on B remain
unverified.

Fastboot then wrote the tested 29,495,296-byte v4 client image to
`boot_b`, selected B and requested a normal reboot. Both `vbmeta`
images stayed intact. UART recorded selection of B, a retry decrement
and a hash mismatch for `boot_b` against the stock Android descriptor.
The unlocked bootloader continued into Linux. This result depends on
the development bootloader state.

| Checkpoint | A | B |
| --- | --- | --- |
| Before vendor repair | Active, successful, 3 retries | Unbootable, successful bit set, 2 retries |
| After vendor repair and after writing the kernel | Active, successful, 3 retries | Bootable, unconfirmed, 3 retries |
| After selection | Successful, 3 retries | Active, unconfirmed, 3 retries |
| After first normal boot | Successful, 3 retries | Active, unconfirmed, 2 retries |
| After maintenance confirmation | Successful, 3 retries | Active, successful, 2 retries |
| After systemd reboot | Successful, 3 retries | Active, successful, 2 retries |

KeyMint opened the installed root without input. Over pinned USB SSH,
the kernel notes matched the paired client image and the installed
generation was unchanged. Systemd and the watchdog were healthy,
the DRM connector reported 1080×2400 and a 1 MiB USB echo matched.
Two further checks matched all 36 ranges including the full 64 MiB
`boot_b` with its untouched stock suffix. The metadata disk stayed
read-only. The [station test](wlan-driver.md#station-on-the-storage-boot)
ran on this same boot.

For [confirmation](#manual-b-confirmation-experiment), the one-time
maintenance boot used passphrase recovery. The running kernel matched
the maintenance build. Fastboot and DevInfo both reported A with three
tries and B with two. After two matching reads and a private backup,
the dry run left all 8 KiB intact. Two independent readbacks after
confirmation showed only the change from `0x0c` to `0x0e` at byte 53.

A plain `systemctl reboot` then started the Wi-Fi kernel directly from
storage. UART reported `active slot boot ok` for B. Automatic disk unlock
and Wi-Fi worked again. The generation, kernel notes, read-only DevInfo
and both retry counts matched expectations. The confirmation interface
was absent. Two fresh reads matched all 36 expected ranges. Repacking
with the newer factory audit reproduced both the installed image and
the temporary maintenance image byte for byte.

A second `systemctl reboot` started with the Wi-Fi station still
connected on B. The host driver stopped its MSI receiver, reported
zero remaining mappings and restored the receiver state. UART showed
one new kernel and no fastboot command. The station rejoined after
automatic unlock. Both slots retained their flags and retry counts.

Both warm restarts used USB-Cereal. A separate [battery-only cold
start](wlan-driver.md#cold-start-and-station-pause) reached the encrypted
root and joined Wi-Fi before any cable was attached. The first USB
connection worked. The port driver refused to arm for another replug
on that boot. If the phone starts without a cable, keep the first
working connection attached and reboot normally to arm reconnect
handling before relying on it.

A confirmed B no longer has retry-based fallback. Keep the successful
Android slot available and retain an independent recovery image. The
paired USB loader checks for A before restarting NixOS and again in
fastboot.

### Updating the installed Wi-Fi kernel to 7.3.11

This update started with confirmed NixOS B selected and successful
GrapheneOS A available for recovery. The two vendor boot partitions
already matched the expected release. The earlier vendor repair and
slot selection were specific to the [initial Wi-Fi installation](#wi-fi-storage-trial).

We checked the 36 boot ranges against both releases twice, saved a
private 64 MiB copy of the previous B partition and checked its digest
against the phone. To reconstruct the full image, take the installed
prefix and append the verified suffix starting at the prefix length.
In this case the suffix still matched the original factory image.
Restoring just the shorter rc7 prefix after the upgrade would leave
part of the new payload in the partition.

For the [new client](wlan-driver.md#linux-7311-on-the-installed-root)
we omitted `--defer-wifi` and retained the same installed generation.
Two builds matched. On the first USB boot we checked the running
kernel notes and tested Wi-Fi before [moving the handset profile](wlan-profile.md#move-the-same-network-to-a-new-client-kernel).
On the second, KeyMint opened the root and the provisioned station
joined without input. A station restart obtained a new lease and
passed traffic in both directions. The 36 ranges still matched.

Fastboot accepted the same 29,523,968-byte image for `boot_b`.
B remained active and its success flag cleared with three attempts.
The A flags stayed unchanged. We requested a normal boot from storage.

The bootloader charged one attempt to B. It reported a hash mismatch
for `boot_b` against the stock Android descriptor, as expected with a
development image on this unlocked handset. KeyMint opened the root,
and the station joined on its own. Two reads matched the expected
36 ranges, including the full B image with its original suffix.
The first storage boot left `fastboot_ok` set, unlike the earlier
installation that selected B from A. Both boots had two attempts
left and the success bit clear. Use the bootloader trace, kernel notes
and partition readback to identify the boot path. The flag alone
cannot distinguish a USB boot from a storage boot.

Only after the traffic, reconnect and signed readback checks passed
did we start the separate rc7 [maintenance kernel](#manual-b-confirmation-experiment)
over USB. B still had two attempts. This boot required the recovery
passphrase. The two fresh 8 KiB reads matched, the dry run left all
bytes intact, and the kernel accepted the single B confirmation.
Both immediate readbacks differed from the backup only in byte 53,
which changed from `0x0c` to `0x0e`. This disables retry-based fallback.
The normal 7.3.11 build has no confirmation interface.

Two subsequent normal restarts reached 7.3.11 with no input, one from
maintenance and one with Wi-Fi still connected. Both passed KeyMint
unlock, automatic association, a 1 MiB USB echo, kernel notes, the
display and touch checks, and [bidirectional LAN traffic](wlan-driver.md#linux-7311-storage-performance).
Two readbacks per boot matched all 36 expected ranges and an idle
update state. Both slots stayed successful. B remained active with
two attempts recorded. We moved the workstation pairing to this build
after the checks. System suspend stays disabled on the installed kernel.

### Installing the 7.3.11 side buttons with Wi-Fi

We kept the installed Phosh generation and stage 1 and used
[`stableWlanKeysKernel` with automatic Wi-Fi](phosh.md#pair-the-button-kernel-with-automatic-wi-fi).
The new boot image was 29,532,160 bytes, 8 KiB longer than the previous
7.3.11 image. We verified a private 64 MiB recovery copy against two
full reads. Restoring only the old prefix would leave the extra 8 KiB
in the partition. A rollback also requires the
[old Wi-Fi binding](wlan-profile.md#move-the-same-network-to-a-new-client-kernel).

The first USB boot used the workstation credential. After a reconnect
and two traffic checks we provisioned the same network on the encrypted
root. The second USB boot started the station automatically. Both boots
ran the same image with Power and both volume keys registered.
The original 36 ranges still matched before installation.

We flashed only `boot_b` with B already active. Fastboot reset B to
three attempts and cleared the success bit. A stayed successful.
The first storage boot used one attempt. KeyMint opened the disk,
Wi-Fi joined and Phosh started with its screen lock active.
Two readbacks matched all 36 expected ranges including the new B
prefix and original suffix.

Each row shows one two-way LAN test in Mbit/s from the Pixel's
perspective. No interface errors or drops occurred during the transfers.

| Boot | Station state | Sent | Received |
| --- | --- | ---: | ---: |
| First USB | Manual join | 418 | 445 |
| First USB | Reconnect | 379 | 413 |
| Second USB | Automatic join | 425 | 419 |
| Second USB | Station restart | 420 | 415 |
| First storage | Automatic join | 790 | 879 |
| First storage | Station restart | 684 | 922 |
| Confirmed B | Boot from maintenance | 692 | 929 |
| Confirmed B | Restart while associated | 726 | 895 |

The maintenance boot saw two attempts remaining. Both sets of 36
ranges matched the first storage boot. Two fresh backups matched, and
the dry check left all 8 KiB intact. Both confirmation readbacks differed from
the backup only in B's success bit. Two normal restarts returned to
the installed button kernel with automatic root unlock, Wi-Fi and
Phosh. Each passed a 1 MiB USB echo and two more readbacks of all
36 ranges. Both slots stayed successful and B stayed active.
We then updated the workstation pairing and verified the offline
loader and live station status.

Serial showed no recurring GPIO shutdown error or kernel panic.
The ARM64 boot warning about `ID_AA64MMFR1_EL1` remains. The boot CPU
and CPUs 4–8 differ in the `SpecSEI` field, as on the previous kernel.
Linux reports taint mask 4. This build keeps system suspend disabled.

### Manual B confirmation experiment

On this phone the flags at offset 53 were `0x04` after the first normal
boot and `0x0c` after USB boot. The first maintenance kernel rejected this
difference during the dry run. Both USB boots showed `fastboot_ok` set,
and fastboot and the on-device status agreed on the retry count. The
revised kernel required the USB flags. The private record also changed
outside the slot fields between boots. Always take fresh reads on the
same boot as the operation.

The revised dry run left all 8192 bytes intact. After explicit confirmation,
two independent direct reads matched the pre-write backup except for byte
53 changing from `0x0c` to `0x0e`. A normal systemd reboot entered the
original kernel from storage. It had no maintenance attribute, both slots
remained successful and all 36 measured image ranges matched the installed
trial. That build needed the LUKS passphrase at startup.

The normal kernel keeps LUN 3 read-only. The optional maintenance kernel
adds a privileged one-use confirmation interface to that same storage
policy. Keep it off the installed boot path. A confirmed B loses its
retry-based fallback even if a future boot breaks. A torn 4 KiB write to
DevInfo could affect **both** slots. Keep the regular USB recovery path
available and verify a working, successful Android slot before considering
a confirmation.

Build on the host using the same profile, initrd and audit as the v4
test above. The maintenance patch is applied only to this derivation.

```sh
maintenance=$(nix build --no-link --print-out-paths --impure --expr "$profile.maintenanceKernel")
python3 -B tests/handheld-image.py --maintenance "$maintenance" "$initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --maintenance --kernel "$maintenance" \
  --ramdisk "$initrd/initrd" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --v4-audit "$audit" --output "$HOME/shiba-private/slot-maintenance.img"
```

The two packer modes reject each other's kernel. Use this image only with
`fastboot boot`. Its kernel command line identifies `slot-maintenance-1`.
Recheck the selected slot, retry budget and update state in fastboot and
again from the phone. The USB image cannot establish that the installed
image worked. Require independent evidence from a normal B boot, including
the expected generation, successful disk unlock, working display and USB, and a
healthy systemd and watchdog. Revalidate the installed image against that
boot's digest and the other 35 factory ranges.

#### Operator checks

The reviewed layout is DevInfo 3.19 at LUN 3, partition 1, sectors 48–63
in 512-byte units. Verify the size, label, geometry and read-only flags.
Save two independent 8192-byte direct reads from this boot in separate
private host files. Preserve a backup outside the phone. DevInfo contains
device-specific data. Never publish it or restore the whole partition
blindly.

`python3 -B tools/shiba-slot-proof.py BEFORE AGAIN` checks the records
offline and prints the SHA256 of the original bytes. The maintenance
kernel accepts a single newline-terminated request in the SCSI disk
attribute `shiba_slot_confirm` for LUN 3. The syntax is `check-b DIGEST`
for a dry run and `apply-b DIGEST` for the separately authorized change.
There is no boot service or automatic invocation.

Both requests require the physical-root grant, the reviewed disk and
partition, two matching fresh reads, and an exact digest match. A must be
inactive and successful with flags `0x0a` and two or three tries. The
Wi-Fi build confirmation exercised three tries on A. B must
be active and unconfirmed with one to three tries remaining and
`fastboot_ok` set. The only permitted change is bit 1 at byte 53
(`0x0c` to `0x0e`). The transport admits only the
driver's specific request for native block 6 and its cache flush.
A failed submission consumes the write allowance. Never retry after an
uncertain result. Read the full partition again and investigate first.
Neither the block device nor the partition is opened for general writes.

On the same boot, use the proof tool with `--after READBACK` to check the
entire record. After a subsequent normal boot, recheck the slot flags
and installed-system health independently. This mechanism does not call
Trusty or request changes to anti-rollback counters. The bootloader still
controls its own rollback policy.

The host suite compiles the driver transaction against a synthetic device.
It covers request identity, slot flags, geometry, parsing, dirty readback,
short reads, duplicate writes and flush failures. Hardware power-loss
behavior is outside that model.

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
`147b6ef98d3c3829da948d4c556f169550bb3037`. The packaged storage observer
remains pinned to the no-reply build tested on the Pixel. Verify the v4, maintenance,
KeyMint, UFS and reconnect patches separately with

```sh
git -C "$LINUX_SHIBA" diff --full-index 653d64d4830a a3746773507d | cmp - patches/shiba-v4-handheld.patch
git -C "$LINUX_SHIBA" diff --full-index a3746773507d 578b414c3a53 -- drivers include | cmp - patches/shiba-slot-confirm.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=0 99ebe5f34df7 70a3d4d0bdba -- drivers/scsi/sd-shiba-confirm.c | cmp - patches/shiba-slot-return.patch
git -C "$LINUX_SHIBA" diff --full-index 578b414c3a53 d44391269263 -- drivers include | cmp - patches/shiba-trusty-keymint.patch
git -C "$LINUX_SHIBA" diff --full-index d44391269263 8a6cf99aae79 -- drivers/trusty | cmp - patches/shiba-keymint-test.patch
git -C "$LINUX_SHIBA" diff --full-index 8a6cf99aae79 d669020f1945 -- drivers include | cmp - patches/shiba-usb-reconnect.patch
git -C "$LINUX_SHIBA" diff --full-index 972550cb5b9d f8358128f150 -- drivers | cmp - patches/shiba-ufs-ready.patch
git -C "$LINUX_SHIBA" diff --full-index 253db8ce1e22 69617bae2f24 -- drivers include/ufs | cmp - patches/shiba-ufs-owner.patch
git -C "$LINUX_SHIBA" diff --full-index f43fac9a45f8 256e13c5b974 -- drivers/ufs/core/ufshcd.c | cmp - patches/shiba-ufs-upiu.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 064257098e00 e6b13f98e185 -- drivers | cmp - patches/shiba-ufs-geometry.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 01bdeeb1eede 9409ea8672e6 -- drivers/trusty | cmp - patches/shiba-storage-probe.patch
{
  git -C "$LINUX_SHIBA" diff --full-index --unified=1 d669020f1945 68add466f3b2 -- drivers/soc/samsung/Kconfig drivers/ufs/core include/ufs
  git -C "$LINUX_SHIBA" diff --full-index --unified=1 01bdeeb1eede 68add466f3b2 -- drivers/trusty
} | cmp - patches/shiba-storage-first.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 68add466f3b2 11a671e063c2 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-counter.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 11a671e063c2 b527d595c090 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-third.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 b527d595c090 7ba1fd5a9e27 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-last.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 7ba1fd5a9e27 72aafb2a7a46 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-pair.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 72aafb2a7a46 5e3d0f317745 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-walk.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 5e3d0f317745 2eb77382e8e0 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-open.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 2eb77382e8e0 448e073bf6a7 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-missing.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 448e073bf6a7 32aab3b25e5d -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-fallback.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 32aab3b25e5d 641f6a1f2ccf -- drivers/trusty | cmp - patches/shiba-storage-command.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 641f6a1f2ccf 2de9c77f2b05 -- drivers/trusty drivers/ufs/core include/ufs | cmp - patches/shiba-storage-ready.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 2de9c77f2b05 93d1c7524721 -- drivers/trusty drivers/ufs/core include/ufs | cmp - patches/shiba-storage-generate.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 93d1c7524721 34036a9a7aef -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-follow.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 34036a9a7aef b91f533158bd -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-next.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 b91f533158bd a3dd6391eea2 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-sequence.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 a3dd6391eea2 7cb5ff6c6f89 -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-crypt.patch
git -C "$LINUX_SHIBA" diff --full-index --unified=1 7cb5ff6c6f89 147b6ef98d3c -- drivers/trusty drivers/ufs/core | cmp - patches/shiba-storage-luks.patch
git -C "$LINUX_SHIBA" diff --full-index d669020f1945 a036e3f83630 -- drivers/trusty | cmp - patches/shiba-keymint-log.patch
git -C "$LINUX_SHIBA" diff --full-index a036e3f83630 fb6bdcdd3393 -- drivers/trusty include/linux/trusty | cmp - patches/shiba-keymint-ipc.patch
git -C "$LINUX_SHIBA" diff --full-index fb6bdcdd3393 99ebe5f34df7 -- drivers/trusty | cmp - patches/shiba-keymint-ring.patch
```

Use a matching Linux checkout for the host tests, plus Python, Ruby, Bash, jq, a C
compiler and UBSan. The last build checks the Mobile NixOS adapter against
its own reference, including built-in driver metadata. The boot packer takes
the plain `kernel-handheld` output.

## Automatic unlock milestone

Reuse the Mobile NixOS LUKS provider interface used on OnePlus 8. Shiba needs
a Pixel-specific key service. The vendor manifests identify Trusty KeyMint
as the default instance and Citadel as StrongBox. The USB diagnostic reached
Trusty KeyMint in stage 1. A [disposable AES-256-GCM test](#disposable-keymint-round-trip-across-boots)
recovered a message before disk unlock across a restart and a separate
[power-off test](#recovery-after-power-off) with the same USB image.
The [RAM volume trial](#disposable-luks2-volume) verified a real LUKS2
mapping and recovery with a separate passphrase during a single boot.
The [stage 1 provider](#disposable-mobile-nixos-provider-across-boots)
then reopened a disposable volume across boots. The
[enrollment check](#physical-root-enrollment-readiness) found an unlocked
bootloader. The physical root still requires the passphrase.

### Hardware-info probe

The USB-only `keymintKernel` uses the same embedded passphrase prompt
and physical root policy as `handheld-2`. It adds protected KVM and a
restricted port of the [Google Trusty drivers](https://gitlab.com/grapheneos/kernel_pixel_6.1/-/tree/0f4cb276261d7a272c2e96b5c3b2cd98241ea76d/private/google-modules/trusty).
The transport starts after the protected KVM host proxy initializes.
It requires `CAP_SYS_ADMIN` to open `/dev/trusty-ipc-dev0`. Userspace
can connect only to `com.android.trusty.keymint` and send only the three
bytes `82 11 80`. The driver checks a private copy and sends a constant
packet. It excludes descriptor transfers. Host tests exercise the actual
service and packet filters, including all 765 single-byte mutations.

Use the variables from the [v4 build](#single-image-v4-boot). The normal
and maintenance kernels omit Trusty. The KeyMint build omits the slot
confirmation interface. The packer checks the profile, driver symbols,
initcall order and embedded initramfs before creating the USB image.

```sh
client=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-keymint-info)
probe=$(nix build --no-link --print-out-paths --impure --expr "$profile.keymintKernel")
python3 -B tests/handheld-image.py --keymint "$probe" "$initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
image="$HOME/shiba-private/keymint-info-1.img"
python3 -B tools/shiba-handheld.py --keymint --kernel "$probe" --ramdisk "$initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
sha256sum "$client/bin/shiba-keymint-info"
```

Follow the [USB checks](#boot-over-usb-and-verify) and use only
`fastboot -s "$SHIBA_SERIAL" boot "$image"`. The static client stays
outside the image. The ARM builder tests it against a simulated packet
service. On the phone, verify `shiba_trial=keymint-info-1` and
`kvm-arm.mode=protected` in `/proc/cmdline`. Transfer the client over
SSH to a private temporary directory on the RAM-backed `/run`, check
its SHA256 against the build, then run `./shiba-keymint-info --get-hardware-info`
there as root. Remove the temporary copy when done.

For a stage 1 measurement, check that the encrypted root is still closed
before and after the query. Stage 1 creates a fresh SSH host key in RAM.
Keep this identity separate from the installed host key. Enter the
passphrase directly on the phone. After unlocking, check the boot ID
and stage 1 public key in `/run/boot/ssh-host-key` over the independently
pinned installed connection before comparing the two replies.

The client connects to the fixed service used by the
[AOSP Trusty HAL](https://android.googlesource.com/platform/system/core/+/a3b721a32242006b59cb12bd62c9133632af3a2d/trusty/keymint/src/keymint_hal_main.rs)
and sends only the [hardware-info request](https://android.googlesource.com/platform/system/keymint/+/fda4e68d32f8dfc103e0283b4bfc41503ecfb19f/wire/src/types.rs).
It accepts one complete response with a positive version, a reported TEE
security level, short printable names and a timestamp requirement flag.
It skips HAL setup and never asks for a key. An incompatible implementation,
service error or timeout fails the probe. A successful response establishes
communication only. Key release, key custody and boot policy require separate
tests. The diagnostic never runs automatically.

### Pixel 8 result

The normal `handheld-2` kernel returned a missing-device error as expected.
On the USB boot, Linux reported protected hVHE, Trusty API 5 and FF-A 1.0.
The IPC device appeared with mode 0600 and owner root. The static client
gave identical results at both checkpoints.

| Checkpoint | KeyMint version | Reported level | Timestamp token required |
| --- | --- | --- | --- |
| Stage 1 with no device-mapper root | 3 | TEE | No |
| Installed generation after touch unlock | 3 | TEE | No |

The installed SSH host confirmed the boot ID and stage 1 public key.
The root mapping was absent on both sides of the first query. The
passphrase then opened the provisioned root. Both slots retained their
success flags and retry counts. Linux reported zero writes to all 14
boot components. This test used no key operations or LUKS enrollment.
A normal restart returned to confirmed slot B with the original kernel
configuration, no Trusty IPC node and no failed systemd units.

### Disposable KeyMint test

Use only a temporary USB boot for this test. The separate
`keymintTestKernel` adds a filter for the
[KeyMint wire operations](https://android.googlesource.com/platform/system/keymint/+/fda4e68d32f8dfc103e0283b4bfc41503ecfb19f/wire/src/types.rs)
GenerateKey, Begin and Finish. It requests a fresh AES-256 key with
GCM, a 128-bit tag, no user authentication and the public application ID
`shiba-disposable-v1`. The test uses a fixed public 32-byte message.
The filter checks the application ID in each Begin request and accepts
only a Finish with the handle from that channel's Begin reply. It never
accepts a HAL setup, key import, deletion or upgrade request.

Use the v4 build variables and the same bootloader preflight as for the
hardware-info test. Keep all outputs outside the public projects.

```sh
testclient=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-keymint-test)
testkernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.keymintTestKernel")
python3 -B tests/handheld-image.py --keymint-test "$testkernel" "$initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
testimage="$HOME/shiba-private/keymint-test-1.img"
python3 -B tools/shiba-handheld.py --keymint-test --kernel "$testkernel" --ramdisk "$initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$testimage"
sha256sum "$testclient/bin/shiba-keymint-test"
```

1. Boot the image over USB with the root still locked. Check the trial
   name `keymint-test-1`, the kernel configuration and the client digest.
   Use a private directory on `/run`. Run `./shiba-keymint-test --create sample`.
   It checks the returned TEE authorizations, encrypts the test message,
   recovers it and requires a changed authentication tag to return
   `VERIFICATION_FAILED`. Only then does it create the mode 0600 file.
2. Keep the file in private volatile storage across the reboot. It contains
   a format marker, nonce, ciphertext with tag and the opaque KeyMint blob.
   Keep the file out of Git, Nix inputs, transcripts and logs.
3. Boot the same image again. Confirm a different boot ID, restore the
   file with mode 0600, then run `./shiba-keymint-test --check sample`
   before unlocking. This path skips generation and encryption. It repeats
   both decryption checks. Remove the sample and temporary client copies.

This procedure tests a disposable key under one boot configuration.
The public application ID separates the test from other uses. It provides
no proof of an authorized boot image. Keep the real disk passphrase
independent of the experiment.

#### Measured result

Key generation blocked the test on two USB boots. On the timed repeat,
two separate hardware-info queries returned version 3 and TEE before
unlock. The client wrote the full GenerateKey request (operation `0x13`).
Polling for 12 seconds yielded no event. A fresh hardware-info connection
timed out at the driver's five-second limit, and another attempt over a
minute later did the same. Linux still exposed the IPC device and served
stage 1 over SSH. No KeyMint status code or key blob came back. Neither
boot produced a sample. The [bounded storage trial](#bounded-reads-after-generation-admission)
completed generation after servicing three additional reads. The
[two-boot trial](#disposable-keymint-round-trip-across-boots) then
exercised both client modes with that storage service.

#### Host interoperability test

Run the two C clients against the Android 17 QPR2 Rust KeyMint trusted
application (TA) on a 64-bit Linux host. The test builds a temporary
copy from the pinned AOSP Git commit and uses the Shiba kernel's
`shiba-keymint-test.h` on the host socket. It requires Git, a C compiler
with GNU linker wrapping, Rust, Cargo and OpenSSL development files.
Cargo uses the checked-in dependency lock. With crates cached, set
`CARGO_NET_OFFLINE=true` to run without network access.

```sh
kmr=$(mktemp -d)
git init -q "$kmr"
git -C "$kmr" fetch --depth=1 https://android.googlesource.com/platform/system/keymint \
  aebfc98fa37d83fdfa32ddc998ab2c2cb747a4a0
bash tests/keymint-reference/run.sh "$LINUX_SHIBA" "$kmr"
```

To include this test in the handheld suite, set `SHIBA_AOSP_KEYMINT`
to the path of that Git checkout when running `tests/handheld.sh`.

All five cases passed. Each brackets the test with two successful
hardware-info queries. The host injects synthetic boot information,
a randomly generated wrapping key and an in-memory storage provider.
It discards the first TA after encryption and runs decryption in a fresh
instance with the same providers. No phone or Android services are needed.

| Case | Result |
| --- | --- |
| No boot information | GenerateKey returned `HARDWARE_NOT_YET_AVAILABLE` (−85) before calling storage |
| Provider returns −49 during generation | GenerateKey returned −49 |
| Provider returns −49 on reopening | Generation and encryption worked, then decryption Begin returned −49 |
| Boot information only | Only the boot patch tag was present among the version tags. The public message round-tripped and a changed tag was rejected |
| Boot information plus HAL metadata and AIDL v5 | All four version tags were present. Both message checks passed |

The injected errors test response handling. They do not predict how a
missing service responds. Each successful run called the factory-reset
secret provider once for generation and once per Begin, including both
decryption attempts. Hardware info used neither provider. This verifies
the packet format and shows why generating a blob elsewhere would still
leave a storage dependency at unlock. See the [hardware trial](#disposable-keymint-round-trip-across-boots)
for the separate test on the Pixel.

#### Read-only provider test

Set `SHIBA_TRUSTY_KEYMINT` to add the AOSP Trusty secret manager to the
host test. Use the system KeyMint tree from the preceding example.

```sh
trusty_km=$(mktemp -d)
git init -q "$trusty_km"
git -C "$trusty_km" fetch --depth=1 https://android.googlesource.com/trusty/app/keymint \
  38f01a37c7df556c600f2686cf5ff908eb249da6
SHIBA_TRUSTY_KEYMINT="$trusty_km" bash tests/keymint-reference/run.sh "$LINUX_SHIBA" "$kmr"
```

For `tests/handheld.sh`, set both `SHIBA_AOSP_KEYMINT` and
`SHIBA_TRUSTY_KEYMINT`. The fixture supplies a single in-memory file at
the storage session API. The writable control lets the manager create,
resize, write and commit the file during generation. Subsequent operations
deny all mutations. Each new client run starts with a fresh manager.
The test creates another fresh manager and TA before the first decrypt.

With the initialized file, both boot-only and HAL configurations passed
generation, encryption, decryption and rejection of a changed tag under
the read-only policy. The trace recorded four sessions and two file reads.

| Request | Storage calls |
| --- | --- |
| GenerateKey and first decryption Begin | Each requested a session with waiting enabled, opened the existing file with `Create`, queried its size and read once |
| Encryption Begin and second decryption Begin | Each requested a session with waiting enabled and used cached data |
| Hardware info and Finish | None |

The fixture models [create if absent](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/file.c#1038).
With a missing file it denied creation. With an empty file it denied
resize. Both generation attempts returned −49. Refusing a session at
generation or after restart, or failing the first read after restart,
also returned −49. These are immediate errors. A wait for a missing
port on the Pixel could still block.

A separate test accepts every in-memory edit and refuses only the
[initial commit](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/secure_deletion_secret_manager.rs#298).
For both missing and empty files, the manager requested a resize and 31
writes before commit. GenerateKey returned −49. A fresh manager saw the
same starting state and repeated the sequence with the same result.

This establishes the logical file operations for the disposable key.
It leaves the actual storage port, filesystem startup, recovery writes
and other RPMB clients unresolved. The fixture uses no Pixel data.

#### Boot and service order

On the three NixOS diagnostic boots with log, IPC and receive-ring
counters, UART showed KeyMint waiting for the remaining boot fields,
then entering the boot-info setter before Linux. These two source
locations match the Android 17 QPR2 [Trusty handler](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/ipc_manager_common.rs#230)
and [KeyMint setter](https://android.googlesource.com/platform/system/keymint/+/aebfc98fa37d83fdfa32ddc998ab2c2cb747a4a0/ta/src/lib.rs#630).
The setter logs before storing the root of trust. The match identifies
a useful reference revision without proving identical firmware. The
only early UART line containing `proxy` on those boots named the OTP
proxy. It gives no evidence for a running storage proxy.

Both audited Shiba releases (2026120601 and 2026121001) start
`storageproxyd` at `post-fs` after waiting for `/dev/sg1`. Their vendor
init scripts select UFS, `/dev/trusty-ipc-dev0` and `/data/vendor/ss`.
Both proxy binaries name `com.android.trusty.storage.proxy`. These checks
used the signed installer archives offline. A generic SCSI device number
is specific to enumeration order. Never assume the same path on NixOS.

In both releases, system init starts the `early_hal` class at `late-fs`.
The default Rust Trusty KeyMint service belongs to that class. Its
manifest declares AIDL v5, distinct from the hardware-info version 3.
When the data filesystem type and persist mount properties are set,
`init.persist.rc` arranges the persistent storage links and restarts
the proxy. Three existing UART captures from GrapheneOS 2026120601
showed the first proxy start about 0.59–0.60 seconds before the Trusty
KeyMint process started. The second proxy start came after
`vdc keymaster earlyBootEnded` exited successfully. The
[AOSP proxy documentation](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/README.md#57)
describes this two-stage start to support KeyMint before mounting
`/data`. The timestamps establish process order. They cannot show
which backing store the Pixel's KeyMint actually used.

#### Secure storage boundary

The reference [generation path](https://android.googlesource.com/platform/system/keymint/+/aebfc98fa37d83fdfa32ddc998ab2c2cb747a4a0/ta/src/keys.rs#514)
requests the hardware-backed wrapping key before
[blob encryption](https://android.googlesource.com/platform/system/keymint/+/aebfc98fa37d83fdfa32ddc998ab2c2cb747a4a0/common/src/keyblob.rs#374).
The [Trusty secret manager](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/secure_deletion_secret_manager.rs#389)
requests a storage session with waiting enabled for creation and lookup.
Its [build configuration](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/lib.rs#59)
selects tamper-proof storage by default or tamper-detect persistent storage
with `ss_use_tdp`. The [Shiba factory images](#shiba-storage-port-evidence)
point to the tamper-proof port.
[Trusty storage](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/proxy.c#179)
sets up client ports on proxy connection. The TEE [dispatcher](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/ipc_manager_tee.rs#121)
processes [requests synchronously](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/ipc_manager_common.rs#116).
A blocked provider could therefore stall subsequent connections. The
phone's transport counters cannot distinguish a wait for storage from
an earlier dependency such as the hardware key service. Keep the
next measurement passive. Even connecting a substitute proxy can
trigger [storage initialization](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#978).

The installed kernel enumerated the RPMB well-known LUN in sysfs
(`0xc144`, decimal 49476). Both the installed and disposable-key kernel
configs omit `CHR_DEV_SG`, `BLK_DEV_BSG`, `SCSI_UFS_BSG` and `RPMB`.
The diagnostic transport admits only the KeyMint port. The
[AOSP UFS proxy](https://android.googlesource.com/platform/system/core/+/android16-qpr2-release/trusty/storage/proxy/rpmb.c)
uses SECURITY PROTOCOL OUT even to send a read request, then SECURITY
PROTOCOL IN for the reply. The handheld SCSI guard denies both commands.
Adding a proxy binary alone would leave these restrictions in place.

`tests/handheld.sh` checks the actual IPC connect filter, the UFS
predicates and the [combined queue decision](#ufs-queue-protection)
on the host, including the RPMB commands with root writes armed.
No hardware request is involved. This establishes a missing
dependency for the stock proxy path. It does not establish where this
device's GenerateKey stalled. Keep Android data and RPMB isolated.
USB-Cereal showed Trusty startup and KeyMint messages before Linux on
both the installed boot and a repeat of the USB-only hardware-info boot.
On the latter, the live stage 1 host key matched UART before SSH use.
With the disk still locked, sysfs showed the same RPMB LUN and neither
`/dev/sg1` nor `/dev/rpmb0` existed. The query returned version 3 and
TEE on both sides of unlock. After unlock, two Linux log markers bracketed
a third successful query and a two-second wait. UART received both markers
with no intervening line. This verifies the serial path through the query,
but gives no evidence that successful requests normally produce a secure OS
log. Silence alone cannot distinguish a storage wait from other causes.

#### Shiba storage port evidence

The [offline checker](../tools/shiba-trusty-layout.py) uses a previously
audited factory ZIP and a saved capture from `tools/shiba-slot-read.sh`.
Keep both inputs outside the repository. No connected device is needed.

```sh
python3 -B tools/shiba-trusty-layout.py \
    "$private/shiba-install-2026121001.zip" "$private/slots-1.txt"
```

The checker verifies the whole ZIP digest, locates the `tzsw` payload in
the bootloader bundle and requires its length and digest to match both
saved slot records. This check covers only `tzsw`. Use the full slot
checker for boot decisions. The tool examines read-only ELF load segments
in memory and prints counts and flags for known labels. It saves no
firmware, data strings or addresses.

The three ZIPs (`2026120601`, `2026121001`, `2026121601`) all matched
the same `tzsw` bytes on both slots. They provide one firmware sample.
Among 17 AArch64 applications, one contained both KeyMint source labels
`secure_deletion_secret_manager.rs` and `ipc_manager_common.rs`. Its
read-only data contained exactly one storage client name,
`com.android.trusty.storage.client.tp`. Other applications contained
`tdp`, making the per-application check important.

The reference [secret manager](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/secure_deletion_secret_manager.rs#33)
passes `SS_PORT` to [Session::new](https://android.googlesource.com/trusty/lib/+/c5cb02566cde974ce617a6e4f9ca815901e333ea/lib/storage/rust/src/lib.rs#185).
The [port names](https://android.googlesource.com/trusty/lib/+/c5cb02566cde974ce617a6e4f9ca815901e333ea/interface/storage/include/interface/storage/storage.h#41)
identify `tp` as tamper-proof storage. This is strong evidence for TP in
Shiba's KeyMint build. Static labels cannot establish which calls ran.

A separate application contained the storage proxy and mount labels,
with `init_rpmb_fs`, `init_ns_fs`, `init_tdp_fs` and `init_nsp_fs`.
In the reference service these last two functions correspond to
[dedicated persistent filesystems](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#675).
The labels alone do not resolve whether the service requires TDP at startup.
The first proxy has no direct file mapping and the
[persistent links and restart](https://android.googlesource.com/device/google/zuma/+/ed3585cd0d6b98a63034833ad7fac992b41e7bd9/conf/init.persist.rc#35)
depend on Android storage. The [measured file opens](#storage-proxy-open-order)
support deferred TDP on this build.

#### Early storage test on the host

**Keep the Android backing directory absent.** Creating an empty
`/data/vendor/ss` in an initramfs can change a storage startup decision.
The [Zuma service](https://android.googlesource.com/device/google/zuma/+/refs/heads/main/conf/init.zuma.rc)
and both audited vendor images specify a directory and UFS, with no
direct file mappings. In this configuration the [proxy](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/storage.c#529)
can create the file `0` if its parent exists. Trusty checks the maximum
size available to a regular file, then probes its first byte.

| Result for the Android backing file | Reference startup behavior |
| --- | --- |
| Open fails, including an absent directory | Skip Android-backed storage and continue with any already initialized filesystems |
| Maximum-size query fails with a generic error | Abort startup |
| Open succeeds and the first read returns no data or an error | Request `FS_INIT_FLAGS_DO_CLEAR` for the tamper-detect filesystem |
| The first byte is available | Continue without requesting a clear in this probe |

In the [reference initialization code](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#583)
with RPMB enabled, the tamper-detect filesystem keeps its superblocks
on RPMB. A clear request can [schedule a new superblock](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/super.c#943).
An empty temporary directory is therefore unsafe as a substitute for
the Android directory. The backing-file cases stop at the mount request
and supply synthetic results. The separate mount tests below exercise
the next decision with synthetic metadata.

With Android files absent and simulated RPMB initialization successful,
the [port selection](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#1057)
depends on the build. TP is tamper-proof storage and TDP is persistent
tamper-detect storage.

| TDP layout | Ports available to KeyMint in this model |
| --- | --- |
| Shares the RPMB filesystem | TP and TDP |
| Separate, initialized after Android storage | Only TP |
| Separate, required early | TP and TDP if the persistent backing opens. Otherwise startup fails |

All three layouts failed when the simulated TP mount failed. Both
separate TDP layouts also ran with a dedicated nonsecure persistent
filesystem (NSP). When Android storage was missing, enabling NSP made
no difference to early TP availability. With Android storage and TDP
available, failure to open the required NSP file stopped startup and
tore down all three mounted filesystems.

Use a separate directory for the public AOSP sources. The test checks
the three downloaded file digests and reads the pinned commit directly.
It needs a Linux host with Python, Git, a C compiler and UBSan.

```sh
storage=$(mktemp -d)
git init -q "$storage/ta"
git -C "$storage/ta" fetch --depth=1 https://android.googlesource.com/trusty/app/storage \
  b7230939b7263c4908bacef9b43a98eed4e1424f
core=https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a
lib=https://android.googlesource.com/trusty/lib/+/c5cb02566cde974ce617a6e4f9ca815901e333ea
curl -fsSL "$core/trusty/storage/proxy/storage.c?format=TEXT" | base64 -d > "$storage/storage.c"
curl -fsSL "$core/trusty/storage/proxy/rpmb.c?format=TEXT" | base64 -d > "$storage/rpmb.c"
curl -fsSL "$lib/interface/storage/include/interface/storage/storage.h?format=TEXT" | base64 -d > "$storage/storage.h"
python3 -B tests/keymint-reference/storage.py "$storage"
```

Set `SHIBA_AOSP_STORAGE` to `$storage` to include the test in
`tests/handheld.sh`. The tests exercise the reference file handlers on
a disposable regular file, UFS command sequencing against a memory-only
sink, and 140 combinations of backing-file state, persistent storage
availability, TP mount result and layout. They use simulated transport.
None opens Trusty or a block device.

#### Read-only storage proxy on the host

The same `storage.py` command runs a [synthetic proxy](../tools/shiba-storage-model.c)
against the pinned AOSP [message builders and response checks](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/tipc_ns.c#67).
The [adapter](../tests/keymint-reference/readonly.c) checks the field
offsets, sizes and operation numbers against the pinned headers.
The proxy has no file or device backend. Its default mode returns
opaque test patterns and stops at the message boundary. A separate
[direct test](#direct-storage-request-test) uses the same decoder to
drive the simulated UFS queue. Both use synthetic data.

The proxy accepts a counter query and one- or two-block UFS reads.
The fixed fixture pairs 128 RPMB data blocks into 64 filesystem blocks
of 512 bytes each. Discovery tests configure a separate synthetic
capacity between 1 and 65,536 blocks. Each request must carry exactly one
outbound frame, zero reliable-write bytes, no flags and the expected
response length. The proxy checks the inner operation and all fields
of the request frame, treating the nonce as opaque. It reports the
early open probes for `0`, `alternate/0` and `persist/0` as missing when
requested with `Create`. It never returns a file handle. Refusals carry
no data.

The [wire tests](../tests/keymint-reference/readonly-test.c) cover all
16-bit operation values in a data-read frame, truncated and oversized
messages, invalid fields, writes with and without commit flags, and a
valid read after a refused write. The caller's receive buffer stayed
unchanged on errors.

#### Standalone ARM64 simulator

The [test executable](../tools/shiba-storage-proxy-test.c) runs the same
parser in a separate process. It is packaged separately from the boot
images. It accepts only `--simulate` with a connected anonymous Unix
`SOCK_SEQPACKET` socket on standard input. The session ends after 64
requests or two idle seconds. Short headers, truncated packets and
attached descriptors end the session without a reply. A complete denied
request receives a header without data.

The [packet tests](../tests/keymint-reference/simulator.py) need no
external sources. They compile a native executable by default. To run
the packaged binary, use an ARM64 host or one configured for ARM64
emulation. The last command uses the AOSP checkout from above.

```sh
sim=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-storage-proxy-test)
export SHIBA_STORAGE_SIMULATOR="$sim/bin/shiba-storage-proxy-test"
python3 -B tests/keymint-reference/simulator.py
python3 -B tests/keymint-reference/storage.py "$storage"
```

The executable models 32,768 blocks for the three-probe control. This
choice makes no claim about the handset's capacity. The client compares
each complete packet with the in-process model. The first, second and
third probe fault tests respectively close the socket, shorten the
reply by one byte and append one byte. All three stop discovery in both
startup layouts. No test connects to Trusty or issues a UFS command on
the Pixel. The existing passphrase path and kernel restrictions remain
in place.

With Android files absent, the three startup layouts gave these results.
TP and TDP have the meanings in the table above.

| Layout | Result with a clean synthetic TP mount |
| --- | --- |
| TDP shares TP storage | TP and TDP available |
| Dedicated TDP initialized after Android storage | TP available, TDP absent |
| Dedicated TDP required early | Startup stopped at the missing persistent file |

All seven builds stopped before client registration when the configured
size exceeded capacity or the TP mount required a write. The five original
builds keep alternate lookup disabled. The two additional builds enable
the [alternate lookup](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#553)
with dedicated TDP and NSP. They check the order of both missing data
files in the deferred case and require only `persist/0` in the early case.

**Automatic capacity detection is a separate startup requirement.**
The storage application contained the general size diagnostic and
lacked the static-size diagnostic. This is consistent with the
[automatic size branch](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#460).
The [reference search](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#188)
starts with a one-block read at 65,535. The fixed fixture refuses
this request and startup stops.

In discovery mode each probe passes through the pinned `rpmb_send`
and the host proxy. An out-of-range one-block probe gets a complete
synthetic reply tagged as an address miss. Only that tag gives the
search `-ENOENT`. Each tag carries the full 16-bit address, so reads of
blocks 255 and 511 remain distinct from a counter query. A two-block
read crossing the limit is refused without returning partial data.

The host fixture's IPC error and the host's `-ENOENT` share the same
numeric value. The adapter maps any failed transport to `-EIO`. In
the 32,768-block model, interrupting the first, second or third probe
stopped startup immediately. This includes failure after an address
miss and failure after a successful read.

The four startup controls gave the following counts through the proxy.

| Model capacity in 256-byte blocks | Probes | Address misses |
| ---: | ---: | ---: |
| 128 | 11 | 10 |
| 16,384 | 4 | 3 |
| 32,768 | 3 | 2 |
| 65,536 | 1 | 0 |

With both dedicated filesystems enabled and no Android backing files,
all four reached TP registration if TDP could wait. All four stopped at
`persist/0` when TDP was mandatory early. These controls give no measurement
of the Pixel's capacity. Preserve the distinction between transport and
device errors in any future implementation. The NixOS UFS and IPC policies
are unchanged.

**KeyMint with discovery at boot and cold reopen**

Run both host tests together with the pinned sources above.

```sh
SHIBA_AOSP_STORAGE="$storage" SHIBA_TRUSTY_KEYMINT="$trusty_km" \
  bash tests/keymint-reference/run.sh "$LINUX_SHIBA" "$kmr"
```

The [provider test](../tests/keymint-reference/discovery.rs) runs
a fresh C startup model with alternate lookup enabled for each KeyMint TA, including
before the first decryption. The 32,768-block case and all three probe
faults run through the standalone simulator. The other capacities use
the in-process model. Only TP port availability crosses into
the Rust fixture. An unavailable port denies the session immediately.
The real device could wait instead. The Rust fixture holds a synthetic
file in memory and permits initialization only in a separate setup
step. All measured runs deny mutations.

| Condition | Host result |
| --- | --- |
| TDP deferred, initialized file, any of the four capacities | Generation, encryption, cold decryption and rejection of a changed tag passed |
| TDP required early, missing `persist/0` | No TP port. Generation returned −49 |
| Fixed bound, injected discovery I/O failure or UFS queue refusal | Generation returned −49. A failure introduced only on restart made decryption Begin return −49 |
| TP available, file missing or empty | Creation or resize was refused. Generation returned −49 |

This checks the effect of port registration on the reference manager.
The model assumes a clean TP mount and keeps the manager's file separate
from the simulated block reads. It cannot determine the shipping TDP
policy, the state of the handset's storage or whether a real mount
requires writes.

The [mount test](../tests/keymint-reference/mount.c) runs
[`fs_init_from_super`](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/super.c#704)
after simulated superblock selection. It models root probes and records
when a write would be staged. A clean mount queued no write but marked
the filesystem writable. Missing metadata initialized an empty filesystem
in memory. A smaller device left it read-only. Explicit clear, recovery
clear after a failed probe and checkpoint restore each queued a write.
The proxy refused a separate synthetic write in each case.

#### Trusty storage transactions in memory

To add the [transaction tests](../tests/keymint-reference/transactions.c)
to the early storage test, use the same `$storage` directory, tar and the
OpenSSL development headers and library. The optional
`OPENSSL_INCLUDE_DIR` and `OPENSSL_LIB_DIR` variables select their paths.
The runner exports the pinned Git objects into a temporary directory.

```sh
host=$(mktemp -d)
trusty=https://android.googlesource.com/trusty
git init -q "$host/common"
git -C "$host/common" fetch --depth=1 "$trusty/lk/common" 88d7c8506ad3ef8fc8d80f82fd6259916728e67e
git init -q "$host/trusty"
git -C "$host/trusty" fetch --depth=1 "$trusty/lk/trusty" a73ac68f8e38ad281a3dac5361c9360b0c89cf52
git init -q "$host/lib"
git -C "$host/lib" fetch --depth=1 "$trusty/lib" c5cb02566cde974ce617a6e4f9ca815901e333ea
SHIBA_TRUSTY_STORAGE_HOST="$host" python3 -B tests/keymint-reference/storage.py "$storage"
```

For `tests/handheld.sh`, set both `SHIBA_AOSP_STORAGE` and
`SHIBA_TRUSTY_STORAGE_HOST`. The test builds the pinned AOSP storage
service's client handlers, filesystem, block cache and transaction code.
It seeds an in-memory disk with test bytes, saves a copy and requires an
exact match at every subsequent unmount. The proxy checks the request
shape for each block operation. Successful reads use the corresponding
bytes from the memory disk. Refusals reach the cache through the
[write error mapping](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#244).

The [provider](https://android.googlesource.com/trusty/app/keymint/+/38f01a37c7df556c600f2686cf5ff908eb249da6/secure_deletion_secret_manager.rs#266)
reads 32 bytes from an initialized file and returns without an explicit
commit. The file handle closes and the Rust [transaction destructor](https://android.googlesource.com/trusty/lib/+/c5cb02566cde974ce617a6e4f9ca815901e333ea/lib/storage/rust/src/transaction.rs#221)
discards the transaction. The filesystem test exercises that sequence
and an explicit commit as a control.

| Case | Result on the memory disk |
| --- | --- |
| Cold mount, open existing file with `Create`, size, read, close | Seven filesystem block reads and zero writes with either ending |
| Refused data read | The read failed. After discard the same handle read the original bytes. |
| Cached overwrite | Discard and disconnect issued no writes. Both inline and deferred commits failed on the first write. The original bytes remained readable. |
| Open missing file with `Create` | Discard issued no writes. Committing the creation alone attempted a write. |
| Initialize missing or empty file | All 31 edits succeeded in cache. The first write failed at commit. A fresh mount preserved the original state in each case. |
| Clear requested at mount | Two successive commits each tried the pending superblock first. Neither reached a data write. |

The 32-block control hit the free-space reserve before flushing. It gave
the same transaction error as the refused write, so the test checks both
the reserve diagnostic and the actual number of write attempts.

The provider and filesystem tests run separately. Neither uses Pixel
storage, establishes the installed Trusty layout or tests RPMB
authentication. The block counts describe this fixture. The separate
[handset test](#disposable-mobile-nixos-provider-across-boots) uses
a disposable volume.

#### UFS queue protection

The [queue test](../tests/keymint-reference/ufs_queue.py) compiles
the handheld kernel's admission functions and the start of
`ufshcd_queuecommand`. The [fixture](../tests/keymint-reference/ufs-queue.c)
models the Shiba device tree, request metadata, root write grant and
SCSI completion. It stops at the controller state switch, before the
controller hold and DMA mapping. It expects exactly one `DATA PROTECT`
completion with ASC `0x27` for each refusal.

Run the standalone test against the handheld configuration or supply a
normalized non-maintenance build configuration as a second argument.
The second test also needs the pinned AOSP checkout from above.

```sh
python3 -B tests/keymint-reference/ufs_queue.py "$LINUX_SHIBA"
python3 -B tests/keymint-reference/storage.py "$storage" --kernel "$LINUX_SHIBA"
```

All 48 cases rejected SECURITY PROTOCOL IN and OUT across three
transfer sizes, LUN 0 and the RPMB LUN, both passthrough states and
both root grant states. A normal read passed. A root write passed
only on the root LUN with its grant armed and passthrough off.
The same results held for the flake's pinned display kernel and the
handheld tree with the slot confirmation hook disabled.

On the handheld tree, the queue also admits the standard six-byte
TEST UNIT READY with no data on the RPMB LUN. The host fixture rejected
a seven-byte command and both attempts to attach data. This checks
admission only. The fixture cannot establish whether the Pixel supports
that command on the well-known LUN or whether it can consume a startup
attention there.

With the AOSP sources, the test checks all 12 command bytes and the
direction and transfer size. It independently submits each of the
observer fixture's 19 OUT and 12 IN commands to the queue model.
All were refused. The observer still uses synthetic completions so
the test covers later commands and retries.

The separate startup case passes the first capacity probe from the
reference client through the proxy's UFS command builder. The test
adapter maps the protection completion to a terminal access error.
Both startup layouts stopped after one OUT with no IN, address miss,
file open or TP registration. This error mapping is a proposed NixOS
behavior. The tests use no live SG ioctl or Trusty connection.

#### Kernel read transaction prototype

The `linux-shiba` handheld branch contains the transaction reader in
`drivers/ufs/core/shiba-rpmb-read.c` and the UFS transport in
`drivers/ufs/core/shiba-rpmb-ufs.c`. Only the opt-in
`CONFIG_SHIBA_UFS_TRUSTY_READ` build links them. The transport has no
registered device, exported symbol, userspace frame interface or automatic
startup request. Only the [single-reply trial](#single-trusty-storage-reply)
can open it on a physical device. The other packaged kernels keep the
queue policy above. The adapter tests below run on the host.

The caller supplies an operation, a starting address, a block count
and a 16-byte nonce. The kernel constructs a zero-initialized request
frame. A counter query requires a zero address and count. A data read
requires one or two blocks inside the 16-bit address space. The caller
cannot supply a raw frame, a command descriptor or write data.

Each transport lifetime has one shared port. A freshly zeroed reader
must claim both the port and the adapter. Another port on the same
adapter cannot claim it. Closing the losing port leaves the original
owner intact. A second claim or a concurrent exchange gets `-EBUSY`.
Copying the reader does not transfer ownership. The adapter holds the
final completion until the reader has checked every frame. Losing the
claim before commit discards the reply.
Both byte counts must match exactly on a successful exchange. Before copying any
response, the reader checks every frame's type, nonce, starting
address, count and result. Even the second frame must report the
original starting address. A one-block data probe can return an
intact address failure with an empty data field. A transport error
cannot produce that result. A failed transfer or inconsistent reply
retires the port and leaves the caller's entire output zeroed.

The simulated transport can also claim a full count after a partial
copy. Both valid frame types end in a zero byte. With a zeroed buffer
the old reader accepted a 511-byte copy reported as 512 bytes. The
reader now initializes each frame's result and type to `0xffff`.
Every accepted result and type must overwrite all four bytes. The
transport must leave uncopied bytes untouched. This catches missing
tails even in the first frame of a pair. Trusty still needs to
authenticate the frame contents.

The host test omits each possible suffix and each individual result
or type byte, keeping the reported transfer size and successful UFS
completion fixed. It covers a counter query, a single read, an address
miss and both positions in a pair. All 2,575 cases returned `-EPROTO`,
cleared the output and prevented another request on the same port.

The first valid query on a fresh port must pass a
[no-data readiness check](#no-data-readiness-test) before sending a frame.
One clean result suffices. The only retry is a second readiness check
after exactly CHECK CONDITION and complete current SCSI sense (fixed
`0x70` or descriptor `0x72`) with UNIT ATTENTION, ASC `0x29` and
ASCQ `0x00`. A second notice, missing qualifier or transport error
retires the port before any frame leaves. Later queries on the same
port reuse readiness. The reader never retries an OUT, even if the
transport reports zero bytes sent.

A controller reset has a separate path. `shiba_rpmb_revoke()` stops
admission without taking the transfer mutex. A callback already admitted
may finish. If revocation wins the race with the final commit, the caller
gets no reply. `shiba_rpmb_shutdown()` drains callbacks in process context
outside reset and I/O locks. Keep the reader and port alive until all
callers have stopped. A revoked port stays closed.

The [memory fixture](../tests/keymint-reference/rpmb-reader.c) runs
the kernel source with host locks and a synthetic transport. With
`--kernel`, the separate AOSP startup test also compares the reader's
outgoing frame with all 512 bytes supplied by the pinned client.
The tests use the kernel's SCSI sense normalizer and replay the
observed startup sequence before the first capacity probe. Two
readiness checks lead to one OUT and one IN. Teardown races with
each of those four callbacks. The synthetic replies stay in the fixture.
Trusty must verify successful reads. The fixture compiles the adapter
lock and ownership transitions from the [USB test](#no-data-readiness-test).
It uses opaque command tokens, with no SCSI submission path. The phone’s
response fields on a capacity miss remain unknown.

The handheld kernel's `ufshcd_transfer_rsp_status()` can omit a nonzero
residual when UFS reports overflow. The reader checks both the SCSI
result and the original UFS response. It requires a successful controller
status, matching LUN and task tag, matching SCSI status, clear transfer
flags and zero residuals. All successful commands and all frame
transfers require a zero UFS response code. The first no-data check
also accepts UFS code 1 with the observed 18-byte fixed-format reset
notice. That result only permits a second no-data check. The simulated
transport also supplies a count of valid response bytes independent of
the header. It must equal 32 plus the data segment length. A good
completion has no segment. A reset notice requires a two-byte sense
length followed by exactly that many bytes, at most 18. The buffer
adapter reports capacity, marker changes and the independent count
separately. These lengths describe the response UPIU. The RPMB frame
transfer has its own byte count.

The reader checks raw controller status and requires a contiguous
changed prefix within the programmed capacity before inspecting the
header. The prefix must cover the entire declared response. Only the
observed code 1 fixed reset permits a longer prefix, exactly 64 changed
bytes for 52 declared. Reporting 64 as the receipt count fails.

When the adapter has no independent count, it leaves
`received_upiu_bytes` zero. A consistent response then gets
`SHIBA_COVERED_GOOD` or `SHIBA_COVERED_RESET`. The
`SHIBA_RPMB_COUNTED_ONLY` policy closes the port on either result.

`SHIBA_RPMB_TRUSTY_AUTHENTICATES` admits those two results for the
read-only counter and data operations. It still requires the frame
callback's exact byte count. Trusty must verify successful data and
counters before relying on them. The UFS transport independently checks
address failures against region zero. A contradiction in the
controller status, header, sense, coverage or count gives
`SHIBA_INVALID` and closes the port under either policy.

The host tests sweep all 65,536 values of each 16-bit length field,
vary the receipt count from 0 through 512 and vary the capacity with
the receipt count held fixed. They inject 363 completion failures
across the counter query and one- and two-block reads. Each failure
closes the adapter, returns an empty output buffer and prevents any
retry on the same port.

#### Opt-in UFS transport

The adapter takes a SCSI device reference and claims the Shiba host's
RPMB logical unit once. It requires the single-queue controller and
legacy RPMB mode. The ordinary guard still checks discovery INQUIRY.
After the claim, the queue checks the command pointer, exact device,
passthrough flag, CDB, direction and buffer length before DMA. A second
dispatch of the same command closes the port. The only OUT payload is
the reader's own zero-initialized counter or data query.

The transport lets Linux choose a direct mapping or a bounce buffer.
It marks every mapped receive segment before submission so a zeroed
bounce page cannot conceal an incomplete frame when Linux copies it back.
The CDB and mapped length stay at 512 or 1,024 bytes. Requests requiring
extra DMA padding are rejected. It also fills the response slot with
markers before submission and snapshots the raw controller status,
task tag, UPIU, marker coverage, SCSI result
and residual before descriptor reuse. It checks the result and residual
again after synchronous completion. The IN stays pending until the
reader validates every frame. Reset, abort and removal revoke ownership.
The caller must keep the host alive and stop new callers before closing.

The pinned Trusty storage code returns `-ENOENT` for an address failure
before comparing the MAC or nonce. The adapter therefore uses the UFS
descriptor's cached region-zero size, in units of 512 data blocks. It
rejects missing or unrepresentable geometry, an in-range address failure,
a successful out-of-range read and any pair crossing the boundary. Only
an intact one-block miss outside the region can reach the caller. This
is a consistency check. It cannot authenticate an error response.

The [host test](../tests/keymint-reference/ufs-adapter.c) runs the
kernel adapter, queue gate and completion conversion with simulated
block requests and descriptor memory. It runs the kernel's alignment
decision, bounce allocation and completion copy with memory-only pages.
Direct and 4 KiB-aligned bounce mappings each pass counter, single, pair,
last-block and capacity-miss handling plus 39 fault cases. These include
a missing final byte in a counter, a miss and either frame of a pair,
reply allocation failure, and a queue requiring padded transfers. The AOSP
startup test mirrors the accepted requests from each 32,768-block
simulator session on a single adapter. It compares every generated
request byte, response size and miss decision. Three interrupted
sessions stop after zero, one and two complete probes. The simulator
supplies the client replies throughout this comparison.

#### Direct storage request test

Set `SHIBA_TRUSTY_STORAGE_HOST` as described above and run

```sh
SHIBA_TRUSTY_STORAGE_HOST="$host" python3 -B tests/keymint-reference/storage.py "$storage" --kernel "$LINUX_SHIBA"
```

In this mode the pinned AOSP client receives the actual frames returned
by the simulated UFS adapter. Linux uses the same decoder for the
category-only observer and `drivers/trusty/shiba-storage.c`. The decoder
passes only the validated read
operation, start address, frame count and nonce to the adapter. A counter
query requests one response and carries a block count of zero on the wire.
Writes, malformed packets and pairs crossing the capacity limit stop
before dispatch. A callback error or incorrect length produces a generic
storage error with a cleared payload. The test covers every return value
from -1 through 1,024 for a 512-byte request.

The simulated device uses a fixed test key to authenticate successful
responses. After the IPC round trip the test runs the pinned
`rpmb_check_response()` on the received bytes. An out-of-range address
failure still follows the separate geometry check. The early file opens
use the existing missing-file fixture. Key setup and filesystem mounts
remain modeled.

Both device sizes below use the Exynos alignment mask of 4,095 and
the UFS padding mask of 3. Every data phase uses a bounce buffer.

| Synthetic device and startup mode | Result |
| --- | --- |
| 65,536 blocks, dedicated TDP deferred | One size probe registered TP and TDEA. A counter, the final pair and a single read then passed on the same adapter. |
| 32,768 blocks, dedicated TDP deferred | Three size probes registered TP and TDEA. The same subsequent reads passed. |
| Either size, dedicated TDP required early | Size discovery passed. The missing persistent file stopped registration. |
| Underflow on the only probe, or probe 1, 2 or 3 of the smaller device | Each layout stopped on the failed probe and registered no client ports. |

The host test never sends packets to the Pixel. The [USB observer](#first-trusty-storage-request)
connected to the live storage port without replying. These tests cover
neither physical frame DMA nor the handset's response on a capacity miss.

#### One Trusty read on the host

The built-in kernel experiment pairs `CONFIG_SHIBA_TRUSTY_TRANSPORT`
and `CONFIG_SHIBA_UFS_TRUSTY_READ` with `CONFIG_SHIBA_STORAGE_PROBE`
disabled. The private `shiba_storage_first_read()` entry in
`drivers/trusty/shiba-storage-first.h` requires the caller to hold the
UFS host and an exclusive reader. The channel pins the default Trusty
device if the caller passes NULL. The host tests use simulated devices.

Only the 65,536-block geometry and the observed `read-single` class
qualify. The callback checks the connected endpoints and copies one
552-byte request before returning the receive buffer. The waiting thread
validates the private copy and reserves a transmit buffer before device
I/O. A successful reply consists of the 24-byte storage header and one
512-byte frame. An incomplete transfer yields no reply. Linux wipes the
private request and reply, and clears returned transmit buffers before
reuse. The next request contributes only a category. The call consumes
the single attempt even on error.

The [channel fixture](../tests/keymint-reference/storage-first.c) runs
18 cases plus a wrong-capacity control. It includes premature, duplicate
and late messages, disconnect during a read, a failed submission and a
missing follow-up. The pinned client starts with a single read at a
synthetic address. The fixture submits the kernel's reply to the client's
response check and injects a synthetic follow-up to test classification.
The first-underflow case sends no reply. Separate startup tests exercise
the kernel message handler directly across several requests on the same
simulated UFS adapter. They compare malformed-message replies with the
independent host model. They also check the exact outgoing query and
refuse writes before queue allocation. Ten further cases exercise the
USB trial's actual trigger with a simulated host, including failed
power management, unavailable reader, refusal and timeouts. Each case
checks access control, command syntax and rejection of a second attempt.

The trigger fixture models the [observed counter follow-up](#single-trusty-storage-reply)
with synthetic data. It checks for one UFS request and response, one
storage reply and channel shutdown. The channel fixture also covers a
different follow-up requesting the final block.

#### What a successful completion can establish

The reader rejects every nonzero four-bit controller status, including
the response size mismatch status. To test what the remaining fields
can establish, the fixture holds controller success and the SCSI result
fixed. It runs the kernel's response buffer initialization, copies each
possible prefix and compares all 52 bytes with a complete response.
These are synthetic replies based on the [no-data test](#no-data-readiness-test).
The test assumes an undetected short copy. Neither handset command
demonstrated such a fault.

| Synthetic reply | Declared bytes | Shortest identical prefix with tag 13 | Error hidden by the cleared tail |
| --- | ---: | ---: | --- |
| GOOD | 32 | 4 | Residual of one |
| Fixed reset sense | 52 | 47 | Nonzero sense qualifier |
| Descriptor reset sense | 42 | 37 | Nonzero sense qualifier |

With tag zero the GOOD prefix drops to three bytes. Across both tags
the reader rejected 252 short copies of valid replies and 252 of
malformed replies when given the actual copy length. A missing count
also failed. Reconstructing a count from the header would lose the
distinction in the table.

The fixture also uses the USB diagnostic's marker initializer on all
four phases. It varies the changed prefix from 0 through 512 for the
three synthetic replies and both tags. It checks each single-byte
hole, including a collision where a valid byte equals its marker.
An isolated change at the far end of the slot also fails.

For each row and tag, the fixture stops copying just before the error
byte and pads with zeros to the end of the expected changed prefix.
All six resulting 512-byte slots match their complete controls byte
for byte, including the 12 extra changes on the fixed reset. The model
rejects a known short count and classifies the unknown count as
`SHIBA_COVERED_GOOD` or `SHIBA_COVERED_RESET`. The zeros are synthetic.
The handset diagnostic recorded counts only. Controller success and
these marker observations
alone cannot distinguish the two cases.

The SCSI return fixture compiles the kernel's UFS status translation,
residual setter and successful return tail together. It also checks the
current UFS RPMB caller. That caller supplies no `scsi_exec_args`, so it
does not receive a residual count.

A synthetic 17-byte underflow returned success. Linux zeroed the last
17 bytes of the data buffer. The count reached the caller only when the
fixture supplied `scsi_exec_args.resid`. With no residual pointer, the
caller saw success and the zeroed tail. A raw UPIU overflow flag returned
success without a residual. Each nonzero OCS returned an error.

These are separate boundaries. The residual describes the RPMB frame
data in the PRDT. It does not describe how many response UPIU bytes the
controller wrote. A Shiba transport must request and validate the frame
residual while also retaining raw OCS, UPIU flags and marker coverage.
The existing upstream RPMB call shape is insufficient for that contract.

The authentication fixture compiles the pinned Trusty
`rpmb_check_response()` predicate. It recomputes the HMAC-SHA256 over
the same 284 bytes in each frame. It rejected changes to all 316 bytes
from `key_mac` through the end of a one-block response, a stale nonce,
a changed address and a changed first frame in a two-block response.
The 196 leading pad bytes are outside the authenticated and checked
fields, as expected.

Of the 512 zero-padded short prefixes, 511 produced a distinct frame and
failed. A 511-byte copy followed by a one-byte zero fill matched the
valid frame exactly because the omitted low response-type byte was
already zero. Trusty accepted that byte-identical frame. Authentication
therefore cannot establish the transfer length.

The pinned key derivation reads its input without a MAC, derives a
candidate key and immediately calls `rpmb_verify()`. That second read
requires the candidate-key MAC and the original content to match. Keep
that fail-closed sequence intact. The composed Shiba contract needs a
zero frame residual and Trusty authentication. Neither replaces the
other.

```sh
python3 -B tests/keymint-reference/rpmb_reader.py "$LINUX_SHIBA"
python3 -B tests/keymint-reference/storage.py "$storage" --kernel "$LINUX_SHIBA"
```

#### Early UFS command counts

The [reference proxy](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/rpmb.c#432)
emits one OUT for a nonzero
[`reliable_write_size`](https://android.googlesource.com/trusty/lib/+/c5cb02566cde974ce617a6e4f9ca815901e333ea/interface/storage/include/interface/storage/storage.h#441),
one OUT for a nonzero `write_size` and one IN for a nonzero `read_size`.
The [reference caller](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/rpmb.c#464)
requests a result after a reliable write. This gives two common patterns.

| Successful command sequence | Counter | Consistent with |
| --- | --- | --- |
| OUT, IN | `single` | Reading the counter or data |
| OUT, OUT, IN | `paired` | Reliable write followed by the result request |

The host test runs the proxy sequencing, sense decoding and retry
functions and the observer's SCSI callbacks. It supplies synthetic
normalized sense to the kernel callbacks and the corresponding fixed
format sense to the proxy. Both one-block and multi-block transfers give
the expected counts. An initial power-on/reset unit attention caused the
[reference proxy](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/rpmb.c#280)
to retry the first OUT. A read then took three commands, a reliable write
four. Both incremented `errors` and left `single` and `paired` unchanged.

The [observer](../tests/keymint-reference/stock-observer.c) is for a
temporary Android reference kernel only. For the matching Shiba ACK
revision `514632557abd`, use a disposable source tree. Place it and
`ufs-pattern.h` under `drivers/scsi/` and add `obj-y += stock-observer.o`
there. The current observer also needs the [open counters](#storage-proxy-open-order)
and their header in that tree. It registers
existing SCSI, UFS completion and Android mount tracepoints before userspace, leaving
the signed `sg` module intact. It checks the RPMB well-known LUN, protocol,
direction and command completion status. It never reads transfer buffers
or sends storage commands. The NixOS builds do not include the observer.

Require the UART marker `shiba-ufs armed`, then one `before-data` and one
`after-data` report on the same boot. The split is the first successful
ext4 or F2FS mount on `/data`. The second report ends the observation
when delayed work runs after 60 seconds. The two windows can span more
than one proxy process. Reject a missing marker, `unavailable`, `no-mount`,
nonzero `errors` or `incomplete`, and an empty early window. An operation
crossing the split invalidates both windows.

Interpret the counts as transport evidence only. They cover all clients
on that LUN. They cannot establish who requested a write, whether the
device accepted it, or whether KeyMint requires it. A clean zero for
`paired` would support a read-only experiment. It would not establish
that all boots work without writes. Keep the existing NixOS UFS policy
and the passphrase fallback in place during qualification. See
[boot and update policy](#boot-and-update-policy) before considering
an Android boot with NixOS installed on B.

On the measured `2026121001` boot, the observer armed at 1.26 seconds.
The device registered the RPMB LUN as `sg1`. The data mount completed
at 13.77 seconds.

| Window | Single | Paired | Errors | Incomplete |
| --- | ---: | ---: | ---: | ---: |
| Before data | 10 | 0 | 1 | 0 |
| After data | 8 | 3 | 0 | 0 |

The second window shows that the observer could detect paired commands.
The first is inconclusive. The counter discards the affected sequence
after an error. The available proxy logs did not establish a retry or
identify the discarded request. This boot predates the additional
counters below.

The revised observer keeps the same acceptance criteria. It reports
aggregate counts only. Each error event increments exactly one of
the following counters. A single request can produce several events.

| Counter | Event |
| --- | --- |
| `bad` | Unexpected command length, protocol, protocol-specific field, direction or invalid IN size |
| `rejected`, `timeout`, `requeue` | Dispatch rejected, command timed out or host returned `DID_REQUEUE` |
| `ua` | Current unit attention with CHECK CONDITION and a successful host status |
| `status` | Other nonzero command result, including deferred or invalid sense |
| `residual` | Nonzero residual length with an otherwise successful result |
| `sequence` | Overlap, mismatched completion or invalid OUT count |
| `split` | An unfinished group at the mount boundary carried into the second window |

`first_reset` is a subset of `ua`. It marks power-on/reset (ASC
`0x29`) on the first OUT of the window. `suffix1` and `suffix2` count
discarded groups with one or two successful OUTs after the last error
and before the next successful IN. For example, a lone `first_reset`
with `suffix1` matches the retried read in the host test. These counters
cannot identify the original request or its caller. Never add them to
the clean totals.

#### Reset on the first command

On a second temporary boot of `2026121001` on A, the revised observer
armed at 1.27 seconds. The complete report at the data mount
(8.59 seconds) repeated the original totals
of 10 single, zero paired, one error and zero incomplete. The only
error was power-on/reset unit attention on the first OUT. The discarded
group then had one successful OUT followed by IN (`suffix1=1`,
`suffix2=0`). The ten clean singles exclude that group.

This matches the retried read in the proxy test. The reliable-write
control produced two successful OUTs following the same initial error.
The observation explains the error on this boot. It cannot identify the
issuer, prove that the next command retried the same request or assign a
cause to the earlier boot's error.

At 61.46 seconds the second window repeated all four original totals
(eight single, three paired, zero errors, zero incomplete). UART cut
off during the next field. The remaining counters are unavailable.
Keep this run classified as inconclusive under the clean-window rule.
The result supports testing a read-only storage service on the host.
It does not qualify device access or a change to the NixOS UFS guard.

Android still reported the owner updater disabled. Both fastboot
checks before the diagnostic and both before the NixOS USB return
agreed on slot state. A stayed confirmed and active. B stayed
unbootable. After SSH unlock, two readbacks of all 36 boot ranges
matched the pre-test hashes.

#### Checking the startup retry conditions

The earlier `first_reset` counter identified the sense key and ASC.
It did not establish ASCQ or the number of bytes transferred. In this
Android kernel, `scsi_dispatch_cmd_done` precedes the update to
`cmd->sense_len`. The UFS driver also leaves the SCSI residual count
at its initial value. A zero there cannot establish what the device
reported.

The observer pairs the first OUT with
`android_vh_ufs_compl_command` before SCSI completion. It checks
the command identity, UFS response type, LUN, task tag and status.
It records only flags derived from the UFS response header, length
fields and SCSI completion metadata. A missing or mismatched response
leaves `upiu=0`. The host fixture covers those cases, duplicate
completions, short sense, nonzero ASCQ, both residual flags and
partial, full and zero residual counts.

The first paired capture repeated the same ten clean singles, one
startup attention and one discarded single before the mount. The
SCSI result was exactly CHECK CONDITION on a 512-byte request.
`upiu=0` left the response unmatched. Both residual flags were zero
by construction, so that run provided no evidence of transfer length.

The next revision counts UFS completions on the RPMB LUN (`hooks`).
For successful UFS responses (`good`) it counts how many echoed
the LUN (`echoed`) and task tag (`tagged`). The first OUT has a
separate set of checks. Record all three lines from the same reset.
This example shows an unambiguous full residual for a one-frame OUT.

```text
reset status=1 sense=1 q0=1 one=1
seen=1 dup=0 lun=1 rsp=1 echo=1 tag=1 code=1 check=1
upiu=1 under=1 over=0 full=1 zero=0
```

`status` requires the exact SCSI result. `sense` requires complete
current sense data and `q0` confirms ASCQ zero. `one` means 512 bytes
requested. The second line checks for exactly one completion for
the same SCSI command, the expected request LUN, response type, LUN
echo, matching task tag, zero UFS response code and CHECK CONDITION.
Only `upiu=1` confirms all of those checks. The observer can show
candidate metadata when an echo, tag or code check fails. Keep that
sample inconclusive.

`under` and `over` reflect the UFS underflow and overflow
flags. `full` means all requested bytes were reported as residual.
`zero` means a zero residual, which cannot justify the retry.

The second temporary boot of GrapheneOS `2026121001` with this
measurement repeated the earlier SCSI counts. Before the mount, 36 of
37 UFS completions on the RPMB LUN were successful. After the mount,
all 25 succeeded. All 61 successful responses echoed the LUN and tag.
These controls include other commands on the LUN, so their totals can
exceed the number of SECURITY PROTOCOL commands.

The first OUT produced the following report.

```text
reset status=1 sense=1 q0=1 one=1
seen=1 dup=0 lun=1 rsp=1 echo=1 tag=1 code=0 check=1
upiu=0 under=0 over=0 full=0 zero=1
```

The LUN and task tag matched. The device returned complete current
sense with ASCQ zero. The UFS response code was nonzero (`code=0`
means the zero-code check failed). Neither transfer flag was set,
and the residual field was zero. This result cannot establish that
zero bytes were sent. The actual UFS code was not logged. The
fixture reproduces this combination of flags with a synthetic nonzero
code. The reader rejects a startup notice on an OUT for every
reported transfer length.

#### Cached UFS geometry test

The separate `ufs-geometry-1` USB image reports the UFS driver's cached
region-zero size and mode during ordinary logical unit discovery. It
also checks the queue's alignment and padding masks with a representative
512-byte boundary. It issues no extra SCSI or RPMB commands. The adapter,
Trusty transport, readiness probe and slot controls are excluded. The
embedded unlock environment is the automatic USB reconnect profile.

```sh
geometry=$(nix build --no-link --print-out-paths --impure --expr "$profile.ufsGeometryKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/ufs-geometry-1.img"
python3 -B tests/handheld-image.py --ufs-geometry "$geometry" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --ufs-geometry --kernel "$geometry" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use the USB boot checks above with `--trial ufs-geometry-1`. The serial
verifier requires `shiba_trial=usb-reconnect-2` and `shiba.ufs_geometry=1`.
Check the private capture with

```sh
python3 -B tests/keymint-reference/ufs_ready.py --check-geometry < "$private_uart"
```

The checker requires one report with a region size of 1 through 128
units, legacy RPMB mode, a single hardware queue, lengths in 32-bit
words and a valid alignment result. It reports the alignment result
separately because the combined check cannot distinguish address
alignment from padding. Each unit holds 512 data blocks. A zero size
leaves capacity unknown. These checks describe cached state and cannot
establish that a data transfer will work.

The physical USB trial reported region zero as 128 units, legacy mode,
a single queue and descriptor lengths in words. The 512-byte alignment
check failed. The four ordinary logical units reported an alignment
mask of 4,095 after unlock, matching the Exynos driver. The UFS source
sets the padding mask to 3. The region holds 65,536 data blocks, which
the reference client's size search discovers with one successful
read at address 65,535 in the simulation.

The geometry diagnostic issued no extra commands and kept the hardware reader disabled.
SSH unlock, encrypted root, display and touch passed. Two fresh readbacks
matched all 36 boot ranges, and the slot flags were unchanged. The bounce
buffer fix passed host simulation and an ARM64 build. Physical frame
transfer and a live Trusty storage connection remain untested.

#### No-data readiness test

This USB-only profile tests whether TEST UNIT READY can report the
startup notice before a client submits a frame. It reuses the automatic
USB reconnect initrd. The single extra enabled kernel option is
`CONFIG_SHIBA_UFS_READY_TEST`. SG, BSG, the RPMB framework, the Trusty
transport and slot confirmation stay disabled. The normal UFS data
guard still blocks SECURITY PROTOCOL IN and OUT. Keep this diagnostic
out of installed boot images.

The diagnostic adds a restriction on the RPMB well-known LUN. During
discovery the queue accepts only INQUIRY at the canonical SCSI address.
The probe closes discovery before checking that the host is operational
and the LUN has no other requests in flight. Each readiness request must
match the command object allocated by the probe, with an exact six-byte
CDB and no transfer. Admission consumes that grant. Only its matching
controller completion can advance the probe.

Error recovery, abort, controller or logical unit reset, shutdown and
removal revoke an active claim. A command already admitted may finish.
After revocation its completion cannot authorize another request. The
probe releases each request after synchronous execution returns and
leaves the LUN closed for the rest of that host's lifetime. These
restrictions apply only to the temporary diagnostic.

Run the [host fixture](../tests/keymint-reference/ufs_ready.py) with
the handheld kernel tree. It compiles the probe against a simulated
SCSI device and the handheld queue policy. Its 26 cases cover competing
commands, LUN aliases, missing completions, repeated discovery, recovery
and SCSI outcomes. Another 100 trials race two claimants and then race
revocation against dispatch. All injected errors run on the host.

```sh
python3 -B tests/keymint-reference/ufs_ready.py "$LINUX_SHIBA"
ready=$(nix build --no-link --print-out-paths --impure --expr "$profile.ufsReadyKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/ufs-ready-1.img"
python3 -B tests/handheld-image.py --ufs-ready "$ready" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --ufs-ready --kernel "$ready" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Follow the USB boot checks above. For UART verification and SSH key
preparation use `--trial ufs-ready-1`. The verifier requires the normal
`shiba_trial=usb-reconnect-2` used by stage 1 plus `shiba.ufs_ready=1`.
It rejects the marked image when expecting an ordinary reconnect boot.

During discovery, the probe sends a six-byte TEST UNIT READY to the
RPMB well-known LUN with no data buffer and no requested SCSI retries.
It submits a second command only after success or current reset
attention with a zero residual. Both commands have a two-second
request timeout. The kernel logs each controller completion separately.
The probe runs at most once per boot and leaves no control interface.

```sh
python3 -B tests/keymint-reference/ufs_ready.py --check-log < "$private_uart"
python3 -B tests/keymint-reference/ufs_ready.py --check-upiu < "$private_uart"
python3 -B tests/keymint-reference/ufs_ready.py --check-lengths < "$private_uart"
python3 -B tests/keymint-reference/ufs_ready.py --check-markers < "$private_uart"
```

The SCSI checker requires one matching completion per command and a final
`closed` record. Older six-line logs lack that record. Two clean
results demonstrate readiness alone. A current `06/29/00` on the
first command followed by success on the second supports handling the
notice before a read.

The second check also requires a `shiba-ufs-upiu` record immediately
before each completion. The LUN and tag fields are match flags. The
record includes the raw controller status, UFS response code, SCSI
status, transfer flags, residual and reported lengths. It omits payloads.
The check compares the two reported lengths with the SCSI result.
It cannot independently measure how many bytes the controller delivered.

The length check compares the UTP transfer request descriptor (UTRD)
at issue and completion. It also checks the completion queue entry (CQE)
when the driver uses multiple queues. The diagnostic records raw lengths
and the programmed unit in bytes. A CQE length of `-1` means that the
driver received no CQE. The probe only observes the descriptors.

For ordinary SCSI requests, `ufshcd_host_memory_configure()` programs
512 bytes of response space. With the byte granularity quirk the length
field starts at 512. Otherwise it starts at 128 four-byte units. The
checker requires two different declared response sizes and compares
each field with both the starting value and those sizes. A match on
two observations alone cannot prove an independent hardware count.
The five host controls cover both units, an unchanged CQE, and synthetic
length updates in the UTRD and CQE separately.

On one USB boot of the Pixel 8 with A active, UART recorded both
commands before the stage 1 banner. The two Linux results were

| Request | Controller result | SCSI result | Current sense | Residual |
| --- | --- | --- | --- | --- |
| First | 2 | CHECK CONDITION | Fixed format, `06/29/00` | 0 |
| Second | 0 | GOOD | None | 0 |

Each request had exactly one controller completion. No data was
requested on either command. The zero residual here says nothing
about the earlier 512-byte OUT. The six UART records matched the
kernel log after manual SSH unlock. The embedded initrd matched the
ordinary reconnect image. The slot flags and both readbacks of all
36 boot ranges matched the baseline.

The repeat with the host adapter claim produced the same two results.
The seventh record, `closed`, appeared before the disk prompt. All seven
records matched the live kernel log after manual SSH unlock. The booted
kernel notes and configuration matched the USB image. The slot flags and
both post-boot reads of the 36 ranges matched the previous boot. This run
exercised ordinary completion on the phone. Only the host tests injected
resets or competing commands.

The next USB boot captured both controller response headers before
the SCSI layer released the commands. The LUN and tag matched on both
responses. Both had controller status zero, transaction type `0x21`,
clear flags and zero residuals.

| No-data request | UFS response code | SCSI status | Segment bytes | Sense bytes |
| --- | --- | --- | --- | --- |
| First | 1 | CHECK CONDITION, `70/06/29/00` | 20 | 18 |
| Second | 0 | GOOD | 0 | 0 |

The original model rejected the first response because it required
code zero even for the initial reset notice. The revised fixture
replays the observed sequence and separately tests code 1 on clean
commands, descriptor sense, shorter fixed sense and both frame phases.
Those cases retire the port. UART and the live kernel agreed on all
nine records. The slot flags and two reads of all 36 boot ranges still
matched the prior boot after SSH unlock.

The descriptor trial on the same handset used the single-queue path.
Both commands started and finished with a UTRD length of 128 four-byte
units (512 bytes). No CQE was present. The descriptor fields `cds` and
`ldbc` stayed zero. The two declared sizes were 52 bytes (32 + 20) and
32 bytes (32 + 0). UART and the live kernel agreed on all 13 records.
Slot flags and both reads of all 36 boot ranges matched the prior boot.

These descriptor fields provide no independent receipt count on this
path. Using the 512-byte capacity as the count would reject both replies.
Using the declared size would make the length comparison circular.
The simulated reader tests both missing counts and capacity substitution.
The USB diagnostic still submits only the two no-data commands.

The Pixel reported `0x300` in `ufshci_capabilities/version` and bound to
`google,zumapro-ufs`. The host fixture compiles Linux's completion
functions and compares the `zumapro` and `gs101` quirk settings. It
checks all 16 overall command status (OCS) values for clean and reset
responses in both queue modes. On the Pixel's profile a response size
mismatch (OCS 4) produces `DID_ERROR`. With the `gs101` workaround a
nonzero response code or status can override that error during SCSI
translation. The raw descriptor still contains the error. Neither
translation gives the reader a byte count.

The marker diagnostic fills the 512-byte response area of each owned
readiness command before submission. It counts the initial run of
changed bytes, unchanged bytes within the declared reply, changes
beyond it and total changes. The log contains only counts. A byte
written with the same value as its marker appears unchanged.

| Pixel response | Declared bytes | Changed prefix | Unchanged inside | Changed beyond |
| --- | ---: | ---: | ---: | ---: |
| Fixed reset notice | 52 | 64 | 0 | 12 |
| Clean completion | 32 | 32 | 0 | 0 |

The 12 extra changes are consistent with padding. Two observations
cannot establish the alignment or how a controller handles a short
reply. A changed marker proves only that the byte changed in memory.
The strict reader policy requires an independent count. The
[opt-in UFS transport](#opt-in-ufs-transport) leaves that count unknown
and applies the read-only Trusty policy.

`--check-markers` checks all 15 records in order. It requires the
fixed startup notice followed by success, matching raw status and
unchanged single-queue descriptor lengths. The host tests replay both
the Pixel's pattern and an exact 52/32-byte copy. They reject a hole,
a short prefix, an isolated tail change and a full buffer overwrite.
UART, pre-unlock SSH and the installed system agreed on all 15 records.
Both reads of the 36 boot ranges and the slot flags matched the
preboot capture.

This establishes that the readiness check can receive the startup
notice on this handset. It does not establish that a subsequent
SECURITY PROTOCOL request will succeed. The separate memory fixture
tests the ordering before a simulated read. The USB boot has no
frame transport and keeps the queue guard in place.

#### UFS response sizes

The first line for each window reports `s` for single groups, `p` for
paired groups and `d` for discarded suffixes with one or two successful
OUTs. Each triple counts IN completions of 512 bytes, 1,024 bytes and
larger multiples of 512 bytes, in that order. Require the triples to
sum to `single`, `paired` and `suffix1 + suffix2` respectively. The three
error detail lines are only emitted for a nonzero error count.

The [observer](../tests/keymint-reference/stock-observer.c) uses the
SCSI buffer length on successful IN completion with zero residual.
It rejects zero and unaligned lengths. The host test verifies that a
1,024-byte request with a 512-byte residual contributes to neither size
bucket. A retry after an initial reset stays in the discarded group.

The [reference counter read](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/rpmb.c#239)
and a single-block capacity probe each request one 512-byte response
frame. A frame holds 256 bytes of block data. Reading one 512-byte
filesystem block therefore takes two frames in the reference model.
These lengths cannot identify a caller, address or device result.

The [host sweep](../tests/keymint-reference/startup.c) runs the pinned
zero-hint capacity search with synthetic device statuses for every
capacity from 1 through 65,536 blocks. Only the largest completes in
one probe. Every smaller capacity takes at least three probes, and
34 different capacities take 11. These counts exclude the counter read,
filesystem reads and retries. They apply only to a complete search
using that algorithm.

On the third observed USB boot of `2026121001` on A, the observer armed
at 1.26 s, split at 8.84 s and stopped at 62.50 s. UART captured both
complete reports before profile unlock. Neither window had an incomplete
group.

| Window | Group | 512 bytes | 1,024 bytes | Larger |
| --- | --- | ---: | ---: | ---: |
| Before data | Single | 3 | 7 | 0 |
| Before data | Paired | 0 | 0 | 0 |
| Before data | Discarded after first OUT reset, one successful OUT | 1 | 0 | 0 |
| After data | Single | 0 | 8 | 0 |
| After data | Paired | 3 | 0 | 0 |

The only error was the initial reset unit attention. The ten clean
early singles exclude the discarded suffix. All three paired groups
ended in one frame, consistent with a reliable-write result request.
The early window still fails the clean-window rule.

Even counting the discarded suffix, the four early one-frame
completions cannot cover the 11 probes in the 128-block example.
The 16,384-block control would use all four. If the window includes
one counter read and a complete zero-hint search, at most three
completions remain for probes. The sweep leaves
two possibilities under those assumptions. A 32,768-block model takes
three probes and a 65,536-block model takes one. The latter leaves two
other one-frame completions to explain. The
[startup path](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/rpmb_key.c#134)
can also issue a one-block read, and other clients share the LUN.
The trace alone leaves the physical capacity unresolved. The later
[cached UFS geometry test](#cached-ufs-geometry-test) measured the
65,536-block case. The NixOS RPMB policy remains unchanged.

#### Storage proxy open order

The [reference startup code](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#998)
opens `persist/0` first when it requires persistent tamper-detect storage
(TDP) early. With deferred TDP it [tries the data file first](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/block_device_tipc.c#873)
and can register the TP port if that file is unavailable.

For the temporary Android build, copy
[`shiba-proxy-open.h`](../tests/keymint-reference/shiba-proxy-open.h)
to `include/linux/`. Supply an overlay for `fs/open.c` generated by
[`stock-open.py`](../tests/keymint-reference/stock-open.py) with the
original file as stdin and a separate output file as stdout. It checks
the exact input digest before adding counters around `do_filp_open`.

During the same two windows as the UFS test, the observer checks
read-write opens by processes named `storageproxyd`. It compares the
kernel's copy of the name with four exact paths under `/data/vendor/ss/`.
Only the category and result reach the counters. The code never issues
an open or inspects file contents. Process names are a diagnostic filter
and cannot authenticate the issuer.

Require all three `shiba-ss` lines per window. The `first` field records
the first matching open attempt, with 0 for none, 1 for `0`, 2 for
`alternate/0`, 3 for `persist/0` and 4 for `persist/nsp`. Each triple
counts successes, `ENOENT` and other errors. Reject a nonzero `pending`
or `overlap`. Require a successful later persistent open as a control
before drawing conclusions from zero earlier persistent opens.

The [host test](../tests/keymint-reference/proxy.c) uses the pinned
[proxy open handler](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/storage.c#529)
with disposable regular files. A missing parent directory produces two
`ENOENT` results for one create-if-absent request. The second open adds
`O_CREAT`. An existing file needs just one successful open.

On GrapheneOS `2026121001` on A, the observer armed at 1.27 s. The first
data mount split the windows at 7.98 s, and recording ended at 61.47 s
of kernel time. The first matching path in each window was `0`. No
matching opens overlapped or crossed the boundary. Both windows ended
before profile unlock.

| Relative path | Before data | After data |
| --- | --- | --- |
| `0` | Two missing | One success |
| `alternate/0` | Two missing | No attempts |
| `persist/0` | No attempts | One success |
| `persist/nsp` | No attempts | One success |

The proxy test reproduced both sets of counts. The early opens match
the deferred TDP model, including fallback when the main file is missing.
The early-required model attempts `persist/0` before `0` and stops when
that file is missing. Successful opens of both persistent files later
in the same boot confirm that the filter could see them.

This supports keeping Android's backing files absent in the NixOS
prototype. The counters do not establish TP registration, identify the
KeyMint caller or establish whether the RPMB mount ever needs a write.
Both [UFS response-size windows](#ufs-response-sizes) matched the
previous boot, including the initial reset. Keep the RPMB guard in place.
The updater remained disabled. Two readbacks after the NixOS USB return
matched all 36 opening ranges, and both slot states were unchanged.

#### First Trusty storage request

The temporary `storage-probe-1` profile connects once to the fixed
`com.android.trusty.storage.proxy` port from inside the kernel. It
classifies the first message, returns the receive buffer to Trusty and
disconnects without sending a storage reply. The probe reports the
category and marks data from source address zero with `zero-source`.
It never returns a frame, file name, nonce or counter value. It has no
UFS or file backend. The usual character device still accepts only
the KeyMint hardware-info request.

The first USB boot reported `invalid-envelope`. That build expected the
data source to match the remote endpoint from connection setup. The
reference Trusty driver [advertises an endpoint on connection](https://android.googlesource.com/trusty/lk/trusty/+/a1bb76cca18d6297a2732058999d55ec6ac0ca96/lib/trusty/tipc_virtio_dev.c#959)
and [sends ordinary data with source zero](https://android.googlesource.com/trusty/lk/trusty/+/a1bb76cca18d6297a2732058999d55ec6ac0ca96/lib/trusty/tipc_virtio_dev.c#882).
The revised probe requires both endpoints to be established and the
destination to match the local channel. Any nonzero source must still
match the remote endpoint. Linux zeroes new buffers because the
[reference sender](https://android.googlesource.com/trusty/lk/trusty/+/a1bb76cca18d6297a2732058999d55ec6ac0ca96/lib/trusty/tipc_virtio_dev.c#1343)
can leave the shared-memory count untouched. The probe rejects nonzero
counts, flags and reserved fields.

Build with the [handheld profile](#build) variables, the v4 factory
audit and the automatic USB reconnect initrd.

```sh
probe=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageProbeKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-probe-1.img"
python3 -B tests/handheld-image.py --storage-probe "$probe" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-probe --kernel "$probe" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use the temporary USB boot procedure with `--trial storage-probe-1`.
The UART verifier requires `shiba_trial=usb-reconnect-2`,
`shiba.storage_probe=1` and `kvm-arm.mode=protected`. Before unlocking,
verify the live kernel and stage 1 identity. Run the hardware-info client
before and after the following commands from the privileged stage 1 shell.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/virtio/devices/*/storage_probe
test "$#" = 1
test "$(cat "$1")" = idle
printf 'observe\n' > "$1"
cat "$1"
```

Reading the attribute has no side effects. The write consumes the
only attempt for this boot, including on timeout or disconnect. The
five-second observation window starts after the connection request
is queued. Channel setup and shutdown have their own transport timeouts.
Read the attribute again if the write reported an error.

The [test](../tests/handheld-storage-probe.c) runs the probe with a
simulated channel, including late messages, wrong peers, refused
connections and repeated triggers. The [reference storage test](#direct-storage-request-test)
compares the classifier with the independent proxy decoder on AOSP
client messages. A request category alone cannot establish that Trusty
mounted storage or that KeyMint can generate a key.

Before LUKS unlock on the second USB boot, the Pixel reported
`read-single zero-source`. The first request on the storage channel
asked for one RPMB data block below the last address. The source was
zero and the destination matched the connected Linux endpoint. The
earlier probe would have rejected this header. The single-block request
is consistent with [Trusty storage initialization](https://android.googlesource.com/trusty/app/storage/+/b7230939b7263c4908bacef9b43a98eed4e1424f/rpmb_key.c#134).
Its category alone cannot identify the block's purpose or the caller.

On both boots, the KeyMint hardware-info query returned TEE version 3
before and after the observation while the encrypted root stayed closed.
The probe sent no RPMB command and no storage reply. Neither build
included key generation. Both SSH unlocks reached the installed NixOS
generation on the same boot as the observation. Each boot passed a
1 MiB USB transfer and two readbacks of all 36 boot ranges. The ranges
and slot flags stayed unchanged.

#### Single Trusty storage reply

The temporary `storage-first-1` USB profile uses the same initrd as
`storage-probe-1`. It adds a private kernel reader and a separate
administrator trigger. No request runs at boot. The administrator
cannot supply an address, nonce, frame or file name. The ordinary
Trusty character device still accepts only KeyMint hardware info.
The trial has no facility for programming an RPMB key, modifying RPMB
data, generating KeyMint keys or enrolling a disk.

Build a private image using the [handheld profile](#build)
and the verified v4 audit.

```sh
first=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageFirstKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-first-1.img"
python3 -B tests/handheld-image.py --storage-first "$first" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-first --kernel "$first" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use a temporary USB boot with `--trial storage-first-1`. Check
`shiba_trial=usb-reconnect-2`, `shiba.storage_first=1` and
`kvm-arm.mode=protected` on UART, then verify the stage 1 SSH key,
running kernel and closed encrypted root. The following stage 1
command initiates a real RPMB read only when Trusty requests one
qualifying block on the measured 65,536-block geometry.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'read\n' > "$1"
cat "$1"
```

UFS sends a request frame through SECURITY PROTOCOL OUT before
receiving the block through SECURITY PROTOCOL IN. Only Trusty receives
the storage reply. The kernel classifies the next request without
servicing it, disconnects and releases the reader. The attribute
returns a category or error. Reading it again cannot start another
operation. The five-second waits for the first request and the
follow-up are separate from device I/O and channel setup.

On the first physical trial, the Pixel reported `counter` while the
encrypted root was closed. This means the initial single-block read
completed, Linux queued its 536-byte reply to Trusty, and the next
message requested the RPMB write counter. Linux did not issue a
counter query to UFS or send a second reply. The report contains no
counter value or frame data. The transport advanced one step. This
does not establish that Trusty authenticated the block, mounted its
storage or can generate a key.

KeyMint hardware info returned TEE version 3 before and after the
exchange. SSH passphrase unlock then reached the installed NixOS
generation on the same boot. Both readbacks matched all 36 opening
ranges, slot flags were unchanged and the boot write checks passed.
There were no kernel faults, failed units or USB controller errors.
The USB link passed a 1 MiB round trip. The trigger still reported
`counter` after unlock.

#### Single read followed by a counter query

The `storage-counter-1` USB trial answers the observed initial
single-block request and one subsequent counter query on the same
Trusty channel. The kernel's build-time sequence fixes both their
order and the two-reply limit. A third message contributes only its
category. Repeated data reads, writes and malformed counter requests
stop the trial before another UFS transfer.

The separate `CONFIG_SHIBA_STORAGE_COUNTER_TEST` option requires
the first-read trial. The default first-read build retains its
one-reply limit. The image packer checks the additional option,
the literal trigger in the image and the distinct boot marker.
Both variants preserve the passphrase unlock environment.

```sh
counter=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageCounterKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-counter-1.img"
python3 -B tests/handheld-image.py --storage-counter "$counter" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-counter --kernel "$counter" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use `--trial storage-counter-1` to verify UART. Require
`shiba.storage_counter=1` alongside the reconnect and protected KVM
markers. Verify the live kernel and stage 1 SSH identity before
running the trial on the closed encrypted root.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'read-counter\n' > "$1"
cat "$1"
```

The trigger rejects the original `read` command and consumes the
only attempt even on failure. A counter request transmits a query
frame through UFS, then returns the response only to Trusty. No
counter value or frame contents appear in the report.

The host fixture runs 18 channel cases for each reply limit,
10 first-read trigger outcomes and 24 counter-trial outcomes.
Counter cases cover wrong peers, duplicate messages, short frames,
failed submission, disconnect, invalid ordering and timeouts.
The fixture checks distinct synthetic nonces and operation IDs in
both replies, then verifies that the third request remains unanswered.

On the physical trial, the Pixel reported `read-single` before disk
unlock. Linux completed the initial data read and the counter query,
queued both replies to Trusty, then classified another single-block
read below the final address. It disconnected without servicing that
third request. The report exposes neither a counter value nor a block
address. The new synthetic single-read follow-up verifies this stopping
point.

KeyMint hardware info returned TEE version 3 before and after the
exchange, and the encrypted root remained closed. The third request
shows further progress through the storage protocol. It does not
establish a completed storage mount or working KeyMint key generation.

The installed NixOS generation started after SSH passphrase unlock on
the same boot. Both fresh readbacks matched all 36 opening ranges,
and the slot flags stayed unchanged. The boot write checks passed.
There were no kernel faults, failed units or USB controller errors,
and a 1 MiB USB round trip matched. The trigger continued to report
`read-single` after unlock.

#### Third storage reply

The temporary `storage-third-1` profile answers a single-block read,
a counter query and another single-block read in that order. The
fourth message is classified without a reply. The kernel requires
`CONFIG_SHIBA_STORAGE_THIRD_TEST`, which depends on the counter trial,
and the distinct `read-third` trigger. The first-read and counter
profiles keep their original limits.

```sh
third=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageThirdKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-third-1.img"
python3 -B tests/handheld-image.py --storage-third "$third" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-third --kernel "$third" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use `--trial storage-third-1` for the UART check. The diagnostic marker
is `shiba.storage_third=1`. Verify the running kernel, stage 1 SSH key
and closed encrypted root before issuing the command.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'read-third\n' > "$1"
cat "$1"
```

The three exchanges return their frames only to Trusty. Userspace
receives a category or error. The channel closes after the fourth
message, a failed exchange or a timeout. The trigger consumes the
single attempt and the read claim closes before the sysfs call returns.
No key generation or enrollment is part of this profile.

The host fixture runs 18 channel cases for each reply limit and
33 trigger outcomes for the third-read profile. It checks the actual
third response against a synthetic nonce, address, operation ID and
payload, and verifies that no fourth UFS exchange occurs. Fault cases
cover a short third read, submission failure, wrong peers, duplicate
messages, invalid ordering and late replies.

The first physical trial reported `read-last` while the encrypted root
was closed. The initial single-block read, counter query and third
single-block read all completed, and Linux queued their three replies
to Trusty. The fourth message requested one block at the final
16-bit address. Linux classified it and disconnected without a fourth
UFS exchange. This matches the successful host fixture's stopping
point.

KeyMint hardware info returned TEE version 3 before and after the
trial. The new request is consistent with the start of the reference
capacity search. Its category alone does not establish the purpose
of the preceding reads, a completed storage mount or working key
generation.

SSH passphrase unlock reached the installed NixOS generation on the
same boot. Both fresh readbacks matched all 36 opening ranges and
the slot flags were unchanged. The boot write checks passed. There
were no kernel faults, failed units or USB controller errors, and
a 1 MiB USB round trip matched. The trigger still reported
`read-last` after unlock.

#### Fourth storage reply

The temporary `storage-last-1` profile completes the three exchanges
above, then answers only a single-block read at the final address.
It classifies the fifth message without replying. The kernel requires
`CONFIG_SHIBA_STORAGE_LAST_TEST` and the distinct `read-last` trigger.
The previous profiles retain their one-, two- and three-reply limits.

```sh
last=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageLastKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-last-1.img"
python3 -B tests/handheld-image.py --storage-last "$last" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-last --kernel "$last" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use `--trial storage-last-1` for the UART check. The diagnostic marker
is `shiba.storage_last=1`. Verify the running kernel, stage 1 SSH key
and closed encrypted root before issuing the command.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'read-last\n' > "$1"
cat "$1"
```

Only Trusty receives the four replies. Userspace receives a request
category or error. The channel and read claim close before the call
returns, and another trigger on the same boot is rejected. This profile
does not enable RPMB data writes, key generation or disk enrollment.

The host fixture checks 45 trigger outcomes for this profile and 18
channel cases for each of the four limits. It verifies the fourth
response's synthetic nonce, operation ID, final address and payload.
Wrong categories, peers, duplicates, short replies, submission failures
and timeout races stop the exchange. Fifth requests receive no reply,
including valid reads and counter queries.

The first physical trial reported `read-pair` while the encrypted root
was closed. All four exchanges completed, including the final-block
read. Linux classified the fifth message as a two-block read and
disconnected without issuing that read. A synthetic fifth-pair case
also checks that the UFS and reply counts remain four.

KeyMint hardware info returned TEE version 3 before and after the
exchange. Trusty advanced past the final-address probe. This does not
establish a completed storage mount or working key generation.

SSH passphrase unlock reached the installed NixOS generation on the
same boot. Both fresh readbacks matched all 36 opening ranges, and
the slot flags stayed unchanged. Boot write checks passed. There
were no kernel faults, failed units or USB controller errors, and
a 1 MiB USB round trip matched. The trigger still reported
`read-pair` after unlock. UART recording ended with no transmitted
bytes or errors.

#### Fifth storage reply

The temporary `storage-pair-1` profile completes the four exchanges
above, then answers one two-block read from the same Trusty peer.
It classifies the sixth request without replying. The kernel requires
`CONFIG_SHIBA_STORAGE_PAIR_TEST` and the distinct `read-pair` trigger.
The previous profiles retain their original limits.

```sh
pair=$(nix build --no-link --print-out-paths --impure --expr "$profile.storagePairKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-pair-1.img"
python3 -B tests/handheld-image.py --storage-pair "$pair" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-pair --kernel "$pair" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use `--trial storage-pair-1` for the UART check. The diagnostic marker
is `shiba.storage_pair=1`. Verify the running kernel, stage 1 SSH key
and closed encrypted root before issuing the command.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'read-pair\n' > "$1"
cat "$1"
```

The fifth reply requires 1,048 bytes: a 24-byte header and two
512-byte RPMB frames. The sender checks transmit capacity before the
UFS exchange and requires the complete result before queueing it.
Both frames go only to Trusty. Userspace receives a category or error.
The channel and read claim close before the call returns, and a
second trigger is rejected. This profile does not enable RPMB data
writes, key generation or disk enrollment.

The host fixture checks 57 trigger outcomes for this profile and 18
channel cases for each of the five limits. It checks both frames'
synthetic nonces, address, block count, operation ID and complete data
fields. An undersized transmit buffer stops before the fifth UFS
request. Truncation in either response frame prevents a reply. Wrong
categories, peers, duplicates, submission failures and timeout races
also stop the exchange. Sixth reads and file-open requests receive no
reply.

The first physical trial reported `read-pair` while the encrypted
root was closed. All five replies completed, including the two-block
read. Trusty then requested another two-block read. Linux classified
that sixth message and disconnected without issuing it.

KeyMint hardware info returned TEE version 3 before and after the
exchange. This confirms the larger reply path works with the shipped
Trusty service. It does not establish a completed storage mount or
working key generation.

SSH passphrase unlock reached the installed NixOS generation on the
same boot. Both fresh readbacks matched all 36 opening ranges, and
the slot flags stayed unchanged. Boot write checks passed. There
were no kernel faults, failed units or USB controller errors, and
a 1 MiB USB round trip matched. The trigger still reported
`read-pair` after unlock. UART recording ended with no transmitted
bytes or errors.

#### Bounded two-block read sequence

The temporary `storage-walk-1` profile preserves the four startup
replies, then answers at most eight two-block reads from the same
Trusty peer. A different request is classified without being serviced.
The thirteenth request is also only classified if the read cap is
reached. The kernel requires `CONFIG_SHIBA_STORAGE_WALK_TEST` and the
distinct `read-walk` trigger. Earlier profiles retain their fixed
limits.

```sh
walk=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageWalkKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-walk-1.img"
python3 -B tests/handheld-image.py --storage-walk "$walk" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-walk --kernel "$walk" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use `--trial storage-walk-1` for the UART check. The diagnostic marker
is `shiba.storage_walk=1`. Verify the running kernel, stage 1 SSH key
and closed encrypted root before issuing the command.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'read-walk\n' > "$1"
cat "$1"
```

After a channel attempt, the status adds `replies`, `pairs`,
`distinct` and `repeats` counts. The last three count only two-block
reads whose replies were queued. A repeated address is one that
appeared in an earlier answered pair request; it can be a legitimate
reread and does not by itself prove a retry. The private comparison
array is erased at completion. The summary never contains addresses,
nonces or block contents. Opening or resuming the UFS device can fail
before a channel attempt; those errors retain their plain labels.

The transition to the variable read sequence is published before
queueing the fourth reply. This handles a different operation that
arrives immediately, including a shorter file-open message. Malformed
messages, wrong peers, duplicate messages, I/O failures and timeouts
still terminate the attempt. The channel and read claim close before
the sysfs call returns. No file operation, RPMB data write, key
generation or enrollment is enabled.

The host fixture checks 69 trigger outcomes for this profile and 18
channel cases for each of the six limits. It verifies distinct,
alternating and repeated synthetic addresses, stops after zero, one,
four or eight pairs, and checks both-frame truncation and timeout
races. Counts exclude failed replies. The full-cap case queues exactly
12 replies and makes no thirteenth UFS request. The private comparison
array is zero after each completed attempt.

The first physical trial returned
`file-open replies=8 pairs=4 distinct=4 repeats=0` while the encrypted
root was closed. The four startup replies and four two-block reads
completed. Each pair request used a distinct address. Trusty then
requested a file open, so the trial ended before the read cap without
servicing that file operation.

KeyMint hardware info returned TEE version 3 before and after the
exchange. These reads progressed to the file-storage stage without
revisiting an address. No backing file was opened or created, and the
trial does not establish a completed storage mount or working key
generation.

SSH passphrase unlock reached the installed NixOS generation on the
same boot. Both fresh readbacks matched all 36 opening ranges, and
the slot flags stayed unchanged. Boot write checks passed. There
were no kernel faults, failed units or USB controller errors, and
a 1 MiB USB round trip matched. The category and counts were unchanged
after unlock. UART recording ended with no transmitted bytes or
errors.

#### Backing-file request classification

The temporary `storage-open-1` profile keeps the bounded read sequence
above and adds metadata for the file request that ends it. It requires
`CONFIG_SHIBA_STORAGE_OPEN_TEST` and the distinct `inspect-open` trigger.
The file request receives no reply and cannot reach a filesystem API.

```sh
opened=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageOpenKernel")
auto_initrd=$(nix build --no-link --print-out-paths --impure --expr "$profile.autoReconnectRamdisk")
image="$HOME/shiba-private/storage-open-1.img"
python3 -B tests/handheld-image.py --storage-open "$opened" "$auto_initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --storage-open --kernel "$opened" --ramdisk "$auto_initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$image"
```

Use `--trial storage-open-1` for the UART check. The diagnostic marker
is `shiba.storage_open=1`. Verify the running kernel, stage 1 SSH key
and closed encrypted root before issuing the command.

```sh
set -eu
test ! -e /dev/mapper/mobile-root
set -- /sys/bus/platform/devices/*/shiba_storage_first
test "$#" = 1
test "$(cat "$1")" = idle
printf 'inspect-open\n' > "$1"
cat "$1"
```

The summary retains the read counts and adds three fields:

| Field | Meaning |
| --- | --- |
| `file` | `data` for the exact protocol name `0`, `alternate` for `alternate/0`, `persist` for `persist/0`, or `nsp` for `persist/nsp`. Other names become `other`; short bodies become `invalid`. |
| `open` | `existing`, create/exclusive/truncate combinations, or `other` for unknown flag bits. |
| `msgflags` | Known message flag bits, bounded to 0–127. Value 128 means unknown bits were present; their value is discarded. |

If no file request was observed, these fields read
`file=none open=none msgflags=0`.
Open flags are create=1, exclusive=2 and truncate=4. Known message
bits are batch=1, pre-commit=2, post-commit=4, pre-commit checkpoint=8,
transaction checkpoint=16, repair acknowledgement=32 and stage-if-checkpoint=64.
These are protocol flags, not Linux `open(2)` flags. They are observed,
not executed. Names are matched exactly without a terminating NUL.
Unknown name bytes are never retained or printed.

The classifier is compiled against the pinned AOSP protocol header in
the host suite. Static assertions check flag values and field sizes.
The tests exercise 4,096 known name/flag combinations, unknown names,
unknown flag bits, partial bodies and malformed headers. Buffer reuse
checks ensure the saved categories do not reference the incoming
message. The channel fixture checks 74 outcomes for this profile,
including file requests before, within and after the bounded sequence.

The first physical trial returned
`file-open replies=8 pairs=4 distinct=4 repeats=0 file=data open=create msgflags=0`
while the encrypted root was closed. Trusty requested the exact
protocol name `0`, with create-if-missing and no exclusive, truncate
or message flags. The four pair requests again used four distinct
addresses.

The pinned AOSP proxy resolves that name below its configured storage
directory and opens it read-write, adding creation only when the file
is absent. The diagnostic stopped before replying to the open request.
It did not check whether a backing file exists, open one or create one.
KeyMint hardware info returned TEE version 3 before and after the
exchange; key generation and automatic disk unlock remain unverified.

SSH passphrase unlock reached the installed NixOS generation on the
same boot. Both fresh readbacks matched all 36 opening ranges, and
the slot flags stayed unchanged. Boot write checks passed. There
were no kernel faults, failed units or USB controller errors, and
a 1 MiB USB round trip matched. The category, counts and file metadata
were unchanged after unlock. UART recording ended with no transmitted
bytes or errors.

#### One missing-file response

The temporary `storage-missing-1` profile follows the bounded read
sequence and can return one standard `STORAGE_ERR_NOT_FOUND` response.
It accepts only the observed open request: exact name `0`, create flag
alone and zero message flags. Other names and modes remain observation
only. This response does not check, open or create a host file.

Build `$profile.storageMissingKernel` and pack it with
`--storage-missing`, using the same ramdisk and v4 audit as above.
Use `--trial storage-missing-1` for UART verification. The boot marker
is `shiba.storage_missing=1`; the explicit sysfs trigger is
`missing-once`. Verify the running image, UART-matched SSH key and
closed encrypted root before triggering it.

The response contains only the 24-byte protocol header, with the
original operation ID, response command and error code 5. The next
request is classified and the channel closes. The code cannot return
to the read loop after sending this response. Its limits are twelve
read/counter replies and one absent-file reply, with five seconds per
request. No filesystem access, RPMB data write, key generation or disk
enrollment is enabled.

The summary adds `missing=0|1`. The `replies` count includes the
absent-file response; `pairs`, `distinct` and `repeats` count only
the preceding reads. File metadata describes the next request once
the absent-file response is queued. Missing-response failures have
`missing-error`, `missing-refused`, `missing-timeout` or
`missing-channel-error` status.

The host fixture covers 89 outcomes for this profile, including early
and capped opens, a repeated open, alternate names, a following write,
short buffers, timeout, disconnect and queue failure. It checks that
the missing response causes no additional UFS command. The predicate
and protocol constants are also checked against the pinned AOSP
header across 4,096 name/flag combinations.

The first physical trial returned
`file-open replies=9 pairs=4 distinct=4 repeats=0 file=alternate open=create msgflags=0 missing=1`
before disk unlock. The eight read/counter replies matched the
previous sequence. Trusty accepted the error for `0` and next requested
the exact name `alternate/0` with create-if-missing and no message
flags. That request received no reply. KeyMint hardware info returned
TEE version 3 before and after; the same encrypted root stayed closed.
This establishes the next backing-file request, not successful key
generation or automatic unlock.

SSH passphrase unlock reached the installed system on the same boot.
Two fresh readbacks matched all 36 opening ranges; slot flags and
boot components stayed unchanged. There were no kernel faults,
failed units or USB controller errors, and a 1 MiB USB round trip
matched. The request summary stayed unchanged after unlock. UART
recording completed with no transmitted bytes or errors.

#### Alternate backing-file fallback

The temporary `storage-fallback-1` profile extends the missing-file trial
by one reply. After answering `0`, it can answer exactly `alternate/0`
with the same standard not-found error. Both requests must have only
the create-if-missing flag and zero message flags. An alternate request
before the primary, a repeated name or another open mode is classified
without a reply.

This follows the primary/alternate sequence in the reference service's
`block_device_ns_open_file_with_alternate()`. If both opens fail,
`init_ns_fs()` reports that host-backed storage is not ready. Opening
an empty replacement file instead requests initialization, so file
creation remains a separate integration step. The physical trial
checks the next request; it does not assume the installed service's
remaining behavior matches the reference source.

Build `$profile.storageFallbackKernel` and use `--storage-fallback`
for packing and image tests. The UART profile is
`--trial storage-fallback-1`, the boot marker is
`shiba.storage_fallback=1`, and the sysfs trigger is `missing-both`.
Use the same verified stage 1 and closed-root checks as the preceding
trial. The profile remains a temporary USB boot.

At most twelve read/counter replies precede the two missing-file
responses. After those responses the code cannot issue another UFS
command or file reply. Each wait is bounded to five seconds. The
summary's `missing` field can now reach 2; `replies` includes those
responses, while the other counts describe only the reads. No host
file is opened or created, and no RPMB data write, key generation or
disk enrollment is enabled.

The host fixture checks 112 channel outcomes, including early and
capped sequences, repeated primary and alternate names, changed open
flags, a following write request, peer mismatch, buffer allocation
failure, short buffers, queue errors, duplicate messages, timeout and
disconnect. Both replies must echo their respective operation IDs;
neither may produce a UFS command. The exact alternate-name predicate
is also checked against the pinned AOSP header with the existing
4,096 name/flag combinations and malformed-message cases.

The first physical trial returned
`other replies=10 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2`
while the encrypted root was closed. Trusty received both not-found
responses and then sent a request outside the current classifier's
named categories. That request received no reply, and its body was
not retained. The result does not identify the operation or prove
that storage initialization completed. KeyMint hardware info returned
TEE version 3 before and after on the same locked boot.

SSH passphrase unlock reached the installed NixOS generation on that
boot. Two fresh captures matched all 36 opening ranges, with unchanged
slot flags and no boot-component writes. Kernel, service and USB error
checks passed, as did a 1 MiB USB round trip. The request summary was
unchanged after unlock. UART capture ended with zero transmitted bytes
and no errors. That trial did not retain the unrecognized command;
the following metadata extension addresses that limit.

The same `storage-fallback-1` profile now adds three fields when
classifying a request outside the existing file-open/RPMB categories:

| Field | Meaning |
| --- | --- |
| `command` | A fixed name from the pinned AOSP command enum, `other` for an unknown command, or `none` if no such request was classified. Invalid envelopes become `invalid`. |
| `bytes` | Validated message length including the 24-byte header, at most 65,535. Zero when absent or invalid. |
| `flags` | Known protocol flag bits, 0–127. Value 128 means unknown bits were present; those bits are discarded. |

This is header metadata, not validation of a command's payload. It
retains no operation ID, file handle, unknown command number or body
bytes. It does not add a reply or UFS operation. The trigger, marker,
configuration and two-error-response limit are unchanged; verify the
exact new image and running kernel notes when collecting this report.

The host metadata test uses all 14 command constants from the pinned
AOSP header. It checks unknown commands and flags, short prefixes,
incorrect lengths, response messages, error/reserved fields and
the 16-bit length boundary under address and undefined-behavior
sanitizers. Buffer-reuse checks ensure the saved label does not point
into an incoming message. Channel tests confirm that ready, transaction,
write and unknown commands after both missing-file replies remain
observation only, including malformed follow-ups.

The first metadata-enabled physical trial reported
`other replies=10 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2 command=ready-for-clients bytes=24 flags=0`.
The ten replies were the previous eight read/counter responses and
two missing-file responses. The following request was
`STORAGE_READY_FOR_CLIENTS`, whose protocol definition indicates that
the storage client ports have been created. It contained only the
24-byte header and no message flags. The trial did not acknowledge
the notification or retain a payload.

KeyMint hardware info returned TEE version 3 before and after on the
same locked boot. This identifies the storage-ready stage; it does
not yet establish a usable long-lived proxy, successful key generation
or automatic disk unlock.

SSH passphrase unlock reached the installed system on that same boot.
Both fresh readbacks matched all 36 opening ranges, with unchanged
slot flags and no boot-component writes. No kernel faults, failed
units or USB controller errors were found; a 1 MiB USB round trip
matched. The complete command report stayed unchanged after unlock.
UART capture ended with zero transmitted bytes and no errors.

#### Ready acknowledgement and bounded connection

The temporary `storage-ready-1` profile adds the standard response to
the observed notification. The pinned
[AOSP handler](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/proxy.c#213)
sets a successful result and sends only the header. Its
[response helper](https://android.googlesource.com/platform/system/core/+/f27a8b52f9bf2b6c185c244ea0d7373df6ecfd8a/trusty/storage/proxy/ipc.c#96)
sets the response bit and preserves the operation ID. The trial
matches that response only for a complete 24-byte request with
command 30, zero flags, zero result and zero reserved field, after
both missing-file responses. The reply is command 31, result zero
and size 24, with the original operation ID.

Build `$profile.storageReadyKernel` and use `--storage-ready` for
packing and image tests. The UART profile is `storage-ready-1`,
the boot marker is `shiba.storage_ready=1`, and the trigger is
`ready-once`. Verify the exact running kernel, stage 1 SSH key and
closed encrypted root as above. This remains a USB-only diagnostic.

The root-only `shiba_storage_ready` attribute reports `idle`,
`starting`, `ready` or `closed` without waiting for the trial's
write callback to finish. `ready` means the acknowledgement was
queued and the connection is still open. This lets a host start a
hardware-info query after that point and check that the connection
stayed ready until the query returned. It does not establish that
a storage-backed KeyMint operation will succeed.

The connection closes after its first subsequent request or after
twenty seconds, whichever comes first. No subsequent request receives
a reply. The maximum is twelve read/counter replies, two missing-file
responses and one ready acknowledgement. The summary adds
`ready=0|1`; `replies` includes that acknowledgement while `missing`
still counts only the two file errors. `ready-timeout` with `ready=1`
records expiry of the observation window, not failure of the preceding
acknowledgement. Other failures use `ready-error`, `ready-refused`
or `ready-channel-error`.

The first control queries KeyMint hardware info before the trial,
during the ready window and after the connection closes. No file I/O,
RPMB data write, key generation or disk enrollment is enabled. The
host fixture covers 124 outcomes, including early and repeated ready
notifications, allocation and queue errors, disconnect, the twenty-second
deadline, and read/write requests that must remain observation only.
It verifies the exact acknowledgement bytes, no additional UFS command,
admin-only status access, and the ready/closed state transitions.

The first physical ready control reported
`ready-timeout replies=11 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2 command=none bytes=0 flags=0 ready=1`.
The acknowledgement was the eleventh reply. No subsequent storage request
arrived during the twenty-second window. KeyMint hardware info returned
the same TEE version 3 result before, during and after it; the independent
status attribute read `ready` immediately before and after the middle
query, then `closed` after the bounded trial completed. All three queries
ran on the same boot with the encrypted root closed. This establishes
the connection control, not successful key generation or automatic unlock.

SSH passphrase unlock reached the installed NixOS generation on that
same boot. Two fresh readbacks matched all 36 opening ranges, with
unchanged slot flags and no boot-component writes. Kernel, service and
USB error checks passed, and a 1 MiB USB round trip matched. The trial
summary remained unchanged after unlock. UART capture ended with zero
transmitted bytes and no errors.

#### One generation request during storage readiness

The temporary `storage-generate-1` profile uses `storageGenerateKernel`,
the packer's `--storage-generate` option, marker
`shiba.storage_generate=1` and trigger `ready-generate`. It inherits
the preceding read limits, missing-file responses, ready acknowledgement
and twenty-second window. It still closes at the first subsequent storage
request without answering it.

While that connection is ready, the kernel admits the existing disposable
client's exact GenerateKey packet once per boot. The claim is consumed
before allocating a shared TX buffer, including on allocation or queue
failure. A different packet, repeat, request before readiness or request
after closure is rejected. Hardware-info queries remain available. This
profile does not enable the older Begin/Finish filter or log observers.
The summary adds `keymint=0|1`, which records admission of the one attempt,
not successful key creation or even successful queueing.

Run the native client's `--generate-only` mode during the reported ready
window. It validates the returned authorizations and discards any opaque
blob in RAM. It takes no file argument, saves no envelope and performs
no encryption, decryption or disk enrollment. Record its status and the
next storage-request category, then query hardware info again. An error
or timeout is a measurement, not evidence of a usable key.

Host checks exercise the actual admission predicate in every channel
phase, packet truncations and mutations, repeats, allocation and queue
failures, and the private-copy boundary. The storage fixture retains all
124 scenarios under undefined-behavior and address sanitizers. The client
fixture requires generation-only to emit one packet and no follow-up on
both successful and failed synthetic replies.

The first physical trial admitted the fixed GenerateKey request and
then reported
`read-pair replies=11 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2 command=none bytes=0 flags=0 ready=1 keymint=1`.
Trusty requested another canonical two-block read after the ready
acknowledgement. The proxy closed without servicing it. The eleven
replies remained the startup reads, two missing-file responses and
ready acknowledgement; the new read received no reply.

The client waited twelve seconds for GenerateKey and timed out without
receiving a key. Hardware info had returned TEE version 3 before the
trial, but was unavailable afterward. A further query after SSH disk
unlock failed at connection with `Connection timed out`. The recorded
category does not identify a logical file or prove which internal
KeyMint dependency was waiting. It gives the next bounded control:
answer one such read after generation admission and observe what follows.
No RPMB data write, backing-file operation or disk enrollment was enabled.

SSH passphrase unlock reached the installed generation on the same boot.
Two fresh readbacks matched all 36 opening ranges, with unchanged slot
flags and no boot-component writes. Kernel, service and USB error checks
passed, as did a 1 MiB USB round trip. The request summary stayed unchanged
after unlock. UART capture ended with zero transmitted bytes and no errors.
The phone remained in unlocked NixOS; KeyMint had not recovered in the
post-unlock retry, so the next generation trial requires a fresh boot.

#### One read after generation admission

The first revision, `storage-follow-1`, used `storageFollowKernel`,
packer option `--storage-follow`, marker `shiba.storage_follow=1` and
trigger `generate-read`. It keeps the preceding startup sequence and
one fixed disposable GenerateKey admission. After admission, it can
answer exactly one canonical two-block read from the same Trusty peer.
It then classifies the next request without replying, or closes after
the existing five-second follow-up timeout. The ready window before that
read remains twenty seconds.

The summary adds `follow=0|1` for the extra reply. Startup pair counts and
address statistics exclude it. Total replies include it, with a maximum
of sixteen: twelve startup reads or counter queries, two missing-file
responses, one ready acknowledgement and the extra read. A reply count
does not establish that generation succeeded; use the client's result.
No RPMB data writes, backing-file operations, Begin/Finish or enrollment
are added. The client validates any returned authorizations and discards
the opaque blob in RAM.

The host fixture covers 140 channel and storage outcomes, including the
one-reply limit, a request before admission, peer changes, unsupported
requests, duplicates, disconnects, buffer allocation failures, short
transfers and queue failures. The production C paths pass both address
and undefined-behavior sanitizers. All twelve storage profiles and the
existing provider, passphrase and UART checks pass the full host suite.

The first physical trial reported
`read-pair replies=12 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2 command=none bytes=0 flags=0 ready=1 keymint=1 follow=1`.
The extra read completed and its reply was queued. Trusty then requested
another canonical two-block read; the proxy closed without answering it.
The new request's address was not recorded, so this does not establish
whether it repeated the previous address.

GenerateKey again timed out after twelve seconds without returning a key.
The hardware-info precheck returned TEE version 3; the postcheck was
unavailable. This establishes one more serviced storage request, not
functional key generation. A hardware-info retry after SSH disk unlock
also failed to connect, so a fresh boot is needed for the next control.

SSH unlock reached the installed generation on the same boot. Both fresh
readbacks matched all 36 opening ranges, with unchanged slot flags and no
boot-component writes. Kernel, service and USB error checks passed,
including a 1 MiB USB round trip. The request summary stayed unchanged
after unlock. UART capture ended with zero transmitted bytes and no errors.
The phone remained in unlocked NixOS.

#### Two reads after generation admission

The second revision of `storageFollowKernel` and `--storage-follow` used trial
`storage-follow-2`, marker `shiba.storage_follow=2` and trigger
`generate-read-two`. The extra patch follows the one-read revision.
The UART checker recognizes both revisions and requires their matching
marker values.

This revision answers up to two canonical two-block reads after the
single fixed GenerateKey admission. It stops at any other request, at
the request following the second reply, or after the five-second
follow-up timeout. The initial ready window remains twenty seconds.
Total replies can reach seventeen. Startup pair statistics still
exclude these two reads, while `follow=0|1|2` counts their queued replies.

The added `follow_same=0|1` compares the addresses of the two admitted
reads. A value of one means both addresses matched. Interpret zero
alongside the reply count, since the second request may never arrive.
Raw addresses are cleared when the connection closes, and data contents
are passed only to Trusty. The existing read-only UFS operations, fixed
GenerateKey packet and disposable client remain in use.

The host fixture now covers 144 channel and storage outcomes. Added
cases cover repeated addresses and a peer change, short transfer or
duplicate request during the second read. The same C paths pass address
and undefined-behavior sanitizers.
All twelve storage profiles and the existing provider, UART and passphrase
checks pass the full host suite. The ARM64 driver compile also passed.

The first physical two-read trial reported
`read-pair replies=13 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2 command=none bytes=0 flags=0 ready=1 keymint=1 follow=2 follow_same=0`.
Both additional replies completed. Their requested addresses differed.
Trusty then requested another canonical two-block read, and the proxy
closed without answering it. The third address was not recorded.

The generation client timed out after twelve seconds without receiving a
key. Hardware info returned TEE version 3 before the trial and was
unavailable afterward. The two distinct addresses establish that these
requests covered different block ranges. They do not identify the
logical objects being read or how many reads generation requires.

SSH passphrase unlock reached the installed generation on the same boot.
A hardware-info retry still failed to connect after unlock. Both fresh
readbacks matched all 36 opening ranges, with unchanged slot flags and
no boot-component writes. Kernel, service and USB error checks passed,
including a 1 MiB USB round trip. The request summary stayed unchanged.
UART capture ended with zero transmitted bytes and no errors. The phone
remained in unlocked NixOS, ready for a fresh boot of the next control.

#### Bounded reads after generation admission

The third revision of `storageFollowKernel` and `--storage-follow` used trial
`storage-follow-3`, marker `shiba.storage_follow=3` and trigger
`generate-read-sequence`. The extra patch extends the preceding limit
to eight canonical two-block reads after the fixed GenerateKey admission.
The loop stops at any other request, at the request after the eighth
reply, or at the five-second follow-up timeout. The initial ready window
remains twenty seconds.

The summary retains `follow` for queued replies and adds `follow_seen`,
`follow_distinct` and `follow_repeats`. These three counters describe
admitted requests, including a request whose transfer or reply failed.
Their counts cannot exceed eight. Distinct and repeated counts sum to
the admitted count. Addresses are cleared on closure and never printed.
Startup counters remain separate, with at most twenty-three total
storage replies across startup and the generation window.

The client still sends only the fixed disposable GenerateKey request.
The existing read-only storage exchange and missing-file responses are
unchanged. This profile adds no file operations, RPMB data writes,
Begin/Finish or disk enrollment.

The host fixture covers 148 outcomes. It checks the eight-read limit,
an all-repeated sequence, three-address cycles, failures at the last
read, and a different command partway through. The actual C paths pass
address and undefined-behavior sanitizers, and the ARM64 compile passed.
All twelve storage profiles and the existing provider, UART and passphrase
checks passed the full host suite. Two packaged images were identical.

The first physical bounded-sequence trial generated a disposable
TEE AES-256-GCM key before the encrypted disk was unlocked. The client
validated the reply and authorizations, reported success and discarded
the opaque key blob in RAM. Its version-tag presence report was
`os=0 patch=0 vendor=0 boot=1`.

The storage result was
`follow-timeout replies=14 pairs=4 distinct=4 repeats=0 file=none open=none msgflags=0 missing=2 command=none bytes=0 flags=0 ready=1 keymint=1 follow=3 follow_seen=3 follow_distinct=3 follow_repeats=0`.
Three additional two-block reads completed at distinct addresses, with
no repeats. The proxy then reached its five-second follow-up timeout
without receiving another storage request. GenerateKey had already
returned successfully. Both the precheck and postcheck returned matching
TEE version 3 hardware information.

This revision verified one live generation request with read-only storage
support before LUKS unlock. It stopped before encryption or decryption.
No backing-file operation, RPMB data write or disk enrollment was enabled.

SSH passphrase unlock reached the installed generation on the same boot.
Both fresh readbacks matched all 36 opening ranges, with unchanged slot
flags and no boot-component writes. Kernel, service and USB error checks
passed, including a 1 MiB USB round trip. The storage summary remained
unchanged after unlock. UART capture ended with zero transmitted bytes
and no errors. The phone remained in unlocked NixOS.

#### Disposable KeyMint round trip across boots

The two-boot measurements below used `storage-follow-4`, marker
`shiba.storage_follow=4` and the one-shot trigger `disposable-crypt`.
The current `storageFollowKernel` and `--storage-follow` build produces
the [RAM volume revision](#disposable-luks2-volume). It also supports
the fixed-message test. Use the v4 build variables from the
[hardware-info probe](#hardware-info-probe) and the same preflight.

```sh
testclient=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-keymint-test)
testkernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.storageFollowKernel")
python3 -B tests/handheld-image.py --storage-follow "$testkernel" "$initrd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
testimage="$HOME/shiba-private/storage-follow-5.img"
python3 -B tools/shiba-handheld.py --storage-follow --kernel "$testkernel" --ramdisk "$initrd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" --output "$testimage"
sha256sum "$testclient/bin/shiba-keymint-test"
```

On each verified USB boot, prepare the checked client in a private
directory under `/run` before starting the storage trial. With the root
still locked, write the matching trigger (`disposable-luks` for
revision 5, `disposable-crypt` for revision 4) followed by a newline to
`/sys/bus/platform/devices/13200000.ufs/shiba_storage_first` from a
background job. This write blocks until the trial closes. Wait up to
15 seconds for the adjacent `shiba_storage_ready` attribute to report
`ready`, stopping on `closed` or a failed trigger. Run the client once
during readiness, wait for the job and read the summary from
`shiba_storage_first`. Check the client result independently. The proxy
may time out waiting for another request after the client has exited
successfully.

One channel per boot can use either of two paths. The first starts with
the fixed GenerateKey request, encrypts the public test message, then
decrypts twice. The second starts with the two decryptions. Each Finish
must match its Begin handle. The client checks the recovered plaintext
and requires `VERIFICATION_FAILED` after changing the tag. The kernel
checks the request order and format.
The `keymint=1` field records admission on either path.

The follow-up window allows at most sixteen two-block reads across all
operations, with up to 31 storage replies including startup. The existing
UFS and missing-file restrictions still apply. The host tests cover both
paths, out-of-order requests, a competing channel and exhausted budgets.

Run `shiba-keymint-test --create sample` and then `--check sample` on a
fresh boot of the identical USB image. Use the [disposable sample
procedure](#disposable-keymint-test) for transfer and cleanup. Keep the
disk closed until the client exits and the storage connection closes.
Unlock with the independent passphrase after each test.

On the first USB boot, the client generated a TEE AES-256-GCM key with
version-tag presence `os=0 patch=0 vendor=0 boot=1`. It encrypted the fixed
32-byte message, recovered it and observed `VERIFICATION_FAILED` for the
changed tag. The storage summary matched the generation-only run, with
four distinct startup pairs and three more distinct two-block reads
during the trial. The client succeeded before the five-second storage
timeout. The phone-side copy was removed after transfer to private
RAM-backed storage on the workstation.

After a clean restart, the boot ID changed and the USB image was
byte-identical. With LUKS still closed, `--check` recovered the original
message using the saved envelope without issuing GenerateKey or encrypting
again. KeyMint again rejected the modified tag. The storage summary
matched the first boot exactly, including 14 replies and three distinct
follow-up reads. KeyMint reported TEE version 3 before and after each
test. Both copies of the disposable sample were removed.

This establishes reuse across a clean restart into the same image.
Neither run used a disk key, opened a backing file, wrote RPMB data
or changed LUKS enrollment.

After each SSH passphrase unlock the installed generation started on
the same boot. Two readbacks matched all 36 opening ranges each time.
Slot flags were unchanged and no boot-component writes were recorded.
Both runs passed the kernel, service, display, touch and USB checks,
including a 1 MiB echo. UART capture reported no errors and transmitted
zero bytes on both runs.

#### Recovery after power off

For a separate test, create a fresh sample as above. After the manual
unlock and readbacks, restart cleanly into bootloader fastboot. Verify
the slot state and pause there. Leave the USB-Cereal adapter on the
phone and the serial lead on the host.

1. Disconnect the host-facing USB data lead and keep the phone off
   wireless power. Select **Power off** in fastboot.
2. Wait 20 seconds with the screen dark. Hold Volume Down and Power
   until Fastboot Mode appears, release both and reconnect the data
   lead to the same port.
3. Check the device identity, slot state and image digest again. Boot
   the identical USB image. Match the SSH host key to the new stage 1
   serial record and check that the Linux boot ID changed. Run `--check`
   before disk unlock.

On the Pixel the operator confirmed shutdown and a manual power-button
start. USB data was absent for 42.6 seconds. The last bootloader
timestamp before the pause was 12.1 seconds. Serial resumed at 8.1
seconds in the new bootloader session. The early PMIC messages were
missing while the data lead was out. No boot reason was visible in
the kernel command line or bootconfig. This tests the fastboot
power-off procedure. It does not establish which power rails lost power.

KeyMint recovered the original 32 bytes without regenerating the key
and returned `VERIFICATION_FAILED` for the altered tag. Both boots
reported 14 storage replies including three distinct follow-up reads.
The storage connection closed with LUKS still locked. The client and
sample were removed. No RPMB data writes or LUKS enrollment occurred.

After each manual SSH unlock, both readbacks matched all 36 opening
ranges. A remained active and confirmed, B remained marked unbootable,
and no boot-component writes were recorded. Kernel and service checks,
the 1 MiB USB echo and receive-only UART checks passed on both boots.

#### Disposable LUKS2 volume

The standalone USB trial is `storage-follow-5`, with marker
`shiba.storage_follow=5` and trigger `disposable-luks`. Use the
[build above](#disposable-keymint-round-trip-across-boots) and the
[USB preflight](#boot-over-usb-and-verify). Keep the physical disk locked
until the test finishes. Each boot has one storage window. Choose either
the RAM volume trial or the earlier fixed-message client for that boot.

From the verified stage 1 SSH session, use a fresh mode 0700 directory
under `/run`. Copy the native static `shiba-keymint-test` binary and the
three scripts `tools/shiba-keymint-ram.sh`, `tools/crypto-ram-device.sh`
and `tools/crypto-ram-policy.sh` into it. Verify all four SHA256 digests
against the workstation copies. From that directory, run
`sh ./shiba-keymint-ram.sh` with no arguments. It starts the storage
window itself. After cleanup, remove these four files and the directory.

The harness creates a new private tmpfs with an 80 MiB limit. It formats
only a 64 MiB regular file there, before attaching it to the unused
`/dev/loop0`. It checks the backing path, loop geometry, mapping name,
LUKS2 UUID prefix, sole slave and dm-crypt target. The provider accepts
only the source `/dev/loop0` and mapper `shiba-km-ram`. It rechecks the
loop identity and requires the physical root to remain closed.

| Step | Check on the Pixel |
| --- | --- |
| Recovery setup | Slot 0 uses an independent throwaway passphrase generated in tmpfs. |
| KeyMint enrollment | The client wraps 32 fresh random bytes with a disposable TEE AES-256-GCM key and supplies the bytes to slot 1 through a pipe. |
| Provider open | A new process decrypts the envelope and passes the result to `cryptsetup` on stdin. The verified mapping accepts a public marker and closes. |
| Authentication failure | Changing one bit of the tag produces `VERIFICATION_FAILED` (−30) and no mapping. |
| Recovery | The harness opens slot 0 and reads the original marker through the verified mapping. |
| Cleanup | The mapping closes, the loop detaches, the tmpfs unmounts and the real disk stays locked. |

The shell keeps one Trusty channel on descriptor 8 across the three
client processes. Only the single encrypt Finish in this window accepts
a variable 32-byte input. The older standalone KeyMint test still
requires its fixed public message. No plaintext KeyMint input goes into
an argument, log or key file. The recovery phrase and both envelopes
live only in the temporary filesystem.

All six checks passed on the handset. KeyMint reported TEE version 3
before and after. The storage summary matched the fixed-message test
with 14 replies and three distinct follow-up reads. The proxy closed
after its normal idle timeout. All 67 internal storage nodes showed
zero completed writes before and after the test while LUKS was locked.
After the independent SSH passphrase unlock, the installed generation
started on the same boot. Both readbacks matched all 36 opening ranges
and the slot flags stayed unchanged. The kernel and service checks,
the 1 MiB USB echo and receive-only UART capture passed.

The native ARM64 and host client tests exercise binary key delivery
and the changed-tag error. The host transaction fixture covers ten
failures including an incorrect backing device, a missing mapping,
an unexpected timeout and incorrect data after recovery.

The test harness launched over SSH and drove the fallback itself.
Mobile NixOS still requires the usual passphrase for the physical root.

#### Disposable Mobile NixOS provider across boots

Build `keymintStageKernel` and `keymintStageRamdisk` from the same
handheld expression and package them with `--keymint-stage`. This is a
temporary USB diagnostic with UART profile `storage-follow-6`. The packer
checks the test scripts and limits the provider to `shiba-km-ram` on
`/dev/loop0`. The physical root has no provider. Never install this image
as a default boot. It waits for a workstation before unlocking the disk.

Use the [v4 build inputs](#hardware-info-probe) and the
[USB preflight](#boot-over-usb-and-verify). Keep all build outputs private.

```sh
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.keymintStageRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.keymintStageKernel")
python3 -B tests/handheld-image.py --keymint-stage "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --keymint-stage --kernel "$kernel" --ramdisk "$rd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$HOME/shiba-private/storage-follow-6.img"
```

Use the identical verified image twice. Keep both USB-Cereal leads
attached. On each boot verify the new SSH key against serial, check the
kernel and client, and wait for `/run/shiba-km-stage/ready`. The control
directory is `/run/shiba-km-stage` and the private volume directory is
`/run/shiba-km-ram`. Publish each mode by renaming a complete file to
`mode` inside the control directory. Each host wait lasts up to five
minutes. Leave the keyboard untouched during the trial.

1. Publish `create`. The setup task formats a regular file in tmpfs and
   verifies the loop attachment. Mobile's LUKS task runs the provider.
   It adds a disposable hardware-wrapped key to the test volume and
   attempts to open it with an altered tag.
2. Require both the control file `refused` and Mobile's
   `/run/mobile-luks-unlock/shiba-km-ram.ready`. Run
   `/bin/sh /etc/boot/shiba-keymint-stage.sh recover` over the verified
   SSH session. This supplies the disposable recovery phrase directly
   to Mobile's locked-open wrapper. No user passphrase is needed here.
3. Wait for `export`. The task has removed the recovery phrase, written
   a public marker through the checked mapping, closed it and detached
   the loop. Copy only `backing.luks` and `envelope` to a fresh private
   workstation tmpfs directory. Check sizes, ownership, mode 0600 and
   both hashes before creating `exported` in the control directory.
4. After the normal disk unlock and a clean restart into the same image,
   copy both files into the new private volume directory. Verify the
   same hashes and permissions before publishing `restore`. The provider
   now connects on a fresh channel. It can open only test slot 1.
   Require `opened`, then `done` after the marker comparison and cleanup.
   Remove both host copies and their directory.

On **each** boot, require `done`, an absent test mapping, a detached
loop, removal of the private mount, unchanged UFS write counters and
the normal `mobile-root.ready` before using `shiba-unlock`. The
physical layout task depends on successful test cleanup. On an
unexpected prompt or missing checkpoint, keep the real passphrase out
of the test and return to the known-good USB boot.

On the Pixel the first transfer succeeded but the bootloader rejected
an 8,419,680-byte compressed LZ4 block and returned to fastboot before
Linux started. The packer now splits oversized blocks in the legacy
frame and checks the decompressed kernel. The same kernel and initrd
then booted twice. The earlier revision 5 kernel still produced its
original compressed bytes.

The first boot reported KeyMint verification failure (−30), published
the test recovery prompt and opened slot 0 through the recovery wrapper.
The second boot opened slot 1 automatically and recovered the marker
without the temporary recovery phrase. Both runs recorded 14 storage
replies and three distinct follow-up reads. All 67 UFS nodes had zero
completed writes before the physical disk unlock. KeyMint reported TEE
version 3 before and after each run. The two readbacks on each installed
boot matched all 36 starting ranges. Slot flags, USB data, UART identity,
kernel and service checks passed on both boots.

#### Trusty log counters

Only the disposable test kernel includes a reader for the
[Trusty v1 shared log](https://gitlab.com/grapheneos/kernel_pixel_6.1/-/blob/0f4cb276261d7a272c2e96b5c3b2cd98241ea76d/private/google-modules/trusty/drivers/trusty/trusty-log.h).
It keeps raw text out of printk and userspace. As root, sample the cumulative
counters before and after each request and during an idle interval with

```sh
cat /sys/bus/platform/drivers/shiba-keymint-log/*/keymint_counts
```

Each read counts complete lines and searches them for case-insensitive
substrings. A line can match several categories. Check `long` for lines over
383 bytes and `overrun` for discarded samples. The test leaves the KeyMint
port filter and UFS restrictions in place.

On a fresh USB boot the first nine lines included two KeyMint matches and
one proxy match. A proxy match alone cannot establish that a proxy is running.

| Checkpoint | Complete lines | Result |
| --- | ---: | --- |
| Locked, after two seconds idle | 9 | Baseline unchanged |
| Hardware info | 9 | Version 3, TEE |
| GenerateKey and five seconds after its timeout | 9 | No reply or sample |
| First new hardware-info connection | 10 | Connect timeout |
| Second new hardware-info connection | 11 | Connect timeout |
| After manual unlock on the same boot | 11 | Installed system running |

All category counts stayed at their initial values. There were no storage,
RPMB, wait, failure or panic matches, skipped long lines or overruns. The
two new lines lack enough information to identify the cause.

#### Trusty IPC counters

On the disposable kernel, read the following attribute as root. Keep the
disk locked for the entire measurement. Use one client at a time.

```sh
cat /sys/bus/virtio/devices/*/keymint_ipc_counts
```

The counters cover one Trusty IPC device. Each field is atomic. Read twice
and use matching samples when computing deltas. The driver tags the local
descriptor at the queue site without reading message contents.

| Fields | What they count |
| --- | --- |
| `connect`, `data`, `close` | Outbound descriptors successfully queued by type |
| `*_done`, `*_drop` | Descriptors returned normally or marked dropped by the transport |
| `queue_errors` | Failed queue submissions |
| `rx` | All buffers returned on the receive queue, including control traffic |
| `conn_rsp`, `connected` | Valid-length connection responses and accepted connections |
| `peer_close`, `connect_timeout` | Disconnect requests from Trusty and Linux connection timeouts |
| `data_rx`, `delivered` | Framed non-control messages and messages placed on the client read queue |

Establish an idle baseline and run the hardware-info query. Sample before
and during GenerateKey, after the client closes, then during a fresh
hardware-info connection. Sampling while the operation is pending separates
the original request from cleanup after the 12-second timeout. A returned
descriptor only establishes that the transport released the buffer.
It cannot show which KeyMint code ran or whether it accessed storage.

#### Locked IPC result

The control and disposable test ran on the same USB boot before manual
unlock. The table shows increments from immediately before each operation
through client close. The initial idle interval had no activity.

| Operation | Connect returned | Connection accepted | Data buffer returned | All RX buffers | Data delivered | Close returned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hardware info (version 3, TEE) | 1 | 1 | 1 | 2 | 1 | 1 |
| GenerateKey (12-second reply timeout) | 1 | 1 | 1 | 1 | 0 | 1 |
| New hardware-info connection (5-second timeout) | 1 | 0 | 0 | 0 | 0 | 1 |

All three samples taken while GenerateKey was waiting already showed the
data descriptor returned. The only RX buffer was the connection response.
The follow-up connection descriptor also returned while the client waited,
but no connection response reached Linux. There were no queue errors, drops
or peer disconnects. The counts stayed unchanged through manual unlock.

This rules out the Linux client overlooking a reply already in its read
queue on this run. No key blob was returned. In `trusty-virtio.c`,
`check_all_vqs()` checks both queues on the same worker. It continued
processing outbound completions after the missing reply.

#### Receive queue

On a disposable boot, read both attributes twice at each checkpoint.
Use matching samples because the driver and Trusty advance separate
counters. Keep the disk locked until the last sample.

```sh
for sample in 1 2; do
  cat /sys/bus/virtio/devices/*/keymint_ipc_counts
  cat /sys/bus/virtio/devices/*/keymint_rx_ring
done
```

Each Shiba receive buffer occupies one descriptor. For this split ring,
`avail` counts buffers Linux has offered, `used` counts completions Trusty
has published and `consumed` is the low 16 bits of Linux's `rx` counter.
Both differences below use 16-bit arithmetic.

* `pending = used - consumed` counts completions Linux has yet to take.
* `posted = avail - used` counts buffers Linux offered for which Trusty
  has yet to publish a completion.

In a quiet interval, expect `pending=0` and `posted=size`. Check `callbacks`,
`refill_errors` and `broken` alongside these values. Reading the attribute
leaves the queue and its interrupt settings unchanged. It cannot establish
whether a service is holding a buffer internally.

#### Receive queue result

The Pixel reported 32 receive descriptors. Across 13 paired samples,
`posted` stayed at 32 and `pending`, `refill_errors` and `broken` stayed
at zero. The used index, consumed count and callback count agreed at
each checkpoint.

| Checkpoint | Available index | Used index | Consumed | Data messages delivered |
| --- | ---: | ---: | ---: | ---: |
| Startup and idle | 33 | 1 | 1 | 0 |
| After successful hardware info | 35 | 3 | 3 | 1 |
| Three samples during GenerateKey | 36 | 4 | 4 | 1 |
| After its timeout and close | 36 | 4 | 4 | 1 |
| During and after a new connection attempt | 36 | 4 | 4 | 1 |
| After manual unlock | 36 | 4 | 4 | 1 |

The connection response accounted for the only new receive completion
during GenerateKey. No data reply or late connection response was visible
in the ring. This gives no reason to force a receive interrupt or to retry
the same command with a longer Linux poll timeout. The measurement does
not identify a specific missing Trusty dependency.

### Physical root enrollment readiness

**Release qualification remains open.** On the successful second
`storage-follow-6` boot, both bootloader preflights reported
`unlocked=yes`, slot A. The USB image booted into the installed NixOS
system. Linux had `CONFIG_BOOT_CONFIG` disabled and no
`androidboot.verifiedbootstate` field on the command line. These are
observations from fastboot and Linux. We have no hardware attestation
for this boot.

Android classifies an unlocked device as
[Unverified (orange)](https://source.android.com/docs/security/features/keystore/attestation).
The [KeyMint root of trust](https://source.android.com/docs/security/features/keystore/features#root_of_trust_binding)
includes the verification key and lock state. The successful disposable
open establishes that the TEE can use this key across restarts. It gives
no assurance that only an approved NixOS boot can use it. A kernel-side
check of the command line or a match against the UART log cannot supply
that assurance. **Do not relock this development phone.** Android's
[boot flow](https://source.android.com/docs/security/features/verifiedboot/boot-flow)
requires data deletion when locking.

After a single successful USB boot of the provider image, finish the
ordinary passphrase unlock. Keep USB connected. Use the private serial
capture starting before the two fastboot preflights and ending after
the installed SSH banner. Supply the independently pinned installed SSH
entry, never the temporary stage 1 pin.

```sh
python3 -B tools/shiba-keymint-readiness.py "$capture" \
  --installed-known-hosts "$SHIBA_KNOWN_HOSTS"
```

The checker verifies one accepted USB boot, matching preflight answers,
both SSH identities, the early public host record from this boot and
the test cleanup markers. Multiple USB boot attempts in a single log
are ambiguous. The checker rejected both an older trial and the first
provider log containing a bootloader retry. The installed system checks
the active mapper and its
sole physical backing before and after reading
[LUKS2 metadata](https://man7.org/linux/man-pages/man8/cryptsetup-luksDump.8.html).
Only the summary and public SSH record cross the link. On the development
Pixel, slot 0 was the only keyslot, used Argon2id and was bound to the
data segment. No tokens were present. This metadata check does not
exercise a passphrase. The two preceding independent SSH unlocks did.

Exit 3 means the inspection completed and unattended enrollment is
blocked. Exit 1 means the evidence could not be verified. There is no
enrollment command or permissive result in the readiness tool. The
standard and disposable images still reject a provider for `mobile-root`.
To exercise that assertion, set the same public key input as for the
handheld build and run the following from the repository root. This
evaluates those profiles and checks that the opt-in development image
requires its fixed provider and passphrase fallback. It uses a synthetic
layout and needs no phone.

```sh
nix eval --offline --impure --raw --file tests/handheld-keymint-policy.nix
```

Before relying on automatic unlock for a release, establish the following.

1. Verify a signed boot chain under the intended trusted key, including
   the kernel, embedded stage 1, boot policy and vendor device tree.
   Review pre-unlock access and keep the diagnostic provider out of that
   release image.
2. Establish hardware-enforced release for the intended boot identity
   and [rollback policy](https://source.android.com/docs/security/features/verifiedboot/verified-boot#rollback-protection).
   Qualify disposable key recovery on an approved update and recovery
   after interrupted updates. Do not count a reported lock flag alone.
3. Retest independent recovery with the existing passphrase. Plan a
   private header backup and restoration test before adding a separate
   keyslot. Any device lock change or disk modification requires its own
   migration plan. Keep the current slots and header intact in this test.

### Development root unlock

This is an opt-in USB boot for a development handset. It boots the installed
encrypted NixOS system from `nixos-root`. **Someone with the unlocked
handset may be able to boot another image and request the same key.**
The application ID separates test and development requests. It is public
and provides no proof of boot identity. Treat the enrolled handset as
capable of unlocking itself regardless of which image was last used.
Booting the passphrase-only image does not revoke enrollment.

The kernel change is linux-shiba `0594e36830966bd6993efd2b9c4eea1c452af966`.
Only the development image selects `CONFIG_SHIBA_DEVELOPMENT_UNLOCK`.
It retains the bounded read-only RPMB path and one KeyMint session per
boot. The dedicated client generates a random 32-byte LUKS input,
encrypts it with a TEE AES-256-GCM key and verifies decryption before
calling cryptsetup. Plaintext travels into cryptsetup through a pipe.
The LUKS2 header carries the wrapped key, nonce, ciphertext and tag in
`shiba-keymint-dev` token 0 bound to slot 1. No workstation file or
network request participates in unsealing. The passphrase stays in slot 0.

Build with the [handheld inputs](#disposable-mobile-nixos-provider-across-boots)
and the same private audit and layout. Keep the resulting images private.

```sh
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.developmentRootRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.developmentRootKernel")
python3 -B tests/handheld-image.py --development-root "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --development-root --kernel "$kernel" --ramdisk "$rd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$HOME/shiba-private/development-root.img"
```

#### Enroll once

1. Verify the normal passphrase and a separate passphrase-only USB
   recovery image. Check the physical partition and slot layout against
   the reviewed device. Save a private `cryptsetup luksHeaderBackup`
   outside the phone, verify its metadata and compare the complete backup
   against the start of that same partition. Keep this backup protected.
   It preserves the old unlock state even if credentials later change.
2. Follow the [USB preflight](#boot-over-usb-and-verify) with UART profile
   `storage-follow-7`. The first boot has no token and must reach manual
   recovery with the storage worker still idle. Check the backup against
   the locked volume again and verify the current SSH pin against UART.
3. Run `shiba-unlock --enroll-keymint` in a private terminal. This is the
   only enrollment step. It asks for the current passphrase on the handset's
   SSH TTY. Keep power connected. The two header operations are separate.
   [Adding the key](https://man7.org/linux/man-pages/man8/cryptsetup-luksAddKey.8.html)
   and testing slot 1 precede
   [importing the token](https://man7.org/linux/man-pages/man8/cryptsetup-token.8.html)
   and reading it back. If interrupted, use slot 0 and inspect the header
   privately. The tool refuses to overwrite an existing slot or token.
   Do not automatically remove a slot or restore an old header.
4. Use ordinary `shiba-unlock` to finish that boot and verify recovery.
   Boot the identical image again with no input. Verify the installed
   system over pinned SSH, check the new boot ID and root mapping and
   compare the boot ranges. On a provider failure use the on-screen
   keyboard or prepare a fresh UART pin for `shiba-unlock`.

#### Repeat USB boots

With no options, `tools/shiba-boot.py` waits for the paired phone in
fastboot and loads one local image. Only `--restart` and `--from-android`
request a reboot. None of these commands flash or select a slot. Keep
`~/.local/share/pixel8-shiba-usb/development-root-1` private (0700).
It contains the checked `boot.img` and a private `binding.json` (0400
each). Copy `image` and `bytes` from the packer report, `usb_port` and
`version-bootloader` from the confirmed bootloader preflight and set
`serial_sha256` to the SHA-256 of the handset's fastboot serial without
a newline. Run `shiba-boot --check` offline, then `shiba-boot` to wait
up to two minutes for that phone. Recheck the pairing after changing
ports or updating firmware. The host still needs the handset to enter
bootloader fastboot. Ordinary boots follow the selected slot.

#### Button-free restart from NixOS

The paired USB loader requires **A selected, successful and bootable**.
Entering fastboot can consume an attempt on an unconfirmed B before the
host checks the slot. Both `--ready` and `--restart` read the slot flags
over pinned SSH on the running boot and refuse an incompatible state
before requesting a restart. Keep `shiba-slot-status.sh` next to
`shiba-boot.py`. The independent checks in fastboot still apply.

With the paired workstation connected, use `shiba-boot --ready` for a
read-only check. Run `shiba-boot --restart` to perform one complete cycle.
Leave USB attached throughout the restart. The command succeeds only
when it sees a new boot ID over the installed system's pinned SSH link
with the expected kernel configuration, active watchdog, KeyMint activity
and encrypted root mounted.

Use the current `--development-root` image for both the running phone and
the next USB boot. In the same private directory, install the independently
verified installed-system SSH host entry as `installed-known-hosts` (0400).
Use the installed pin even when the initrd offers SSH. Add `config_sha256`
to `binding.json` with the SHA-256 of the kernel derivation's `config`.
Keep the workstation's USB network configuration active across disconnects.
An older cold-reboot kernel still needs the Volume Down shortcut for the
first boot into this profile.

The [kernel change](https://git.4ray.co/jean/linux-shiba/commit/dd16fc3b7ea171f98335bcf95137258293747086)
uses the existing secure Zuma PMU and Linux syscon reboot-mode driver.
The bootloader supplies a stock `/pixel-reboot` node. The early Shiba
device-tree handoff checks its PMU reference and command offset, disables
that node in memory and supplies only `mode-bootloader` on the PMU child.
The development image requests `reboot=warm`. No userspace register
write, Android boot control message or slot switch is involved.

To stop in Fastboot Mode, run `systemctl --reboot-argument=bootloader reboot`
as root on the qualified Pixel with no host loader waiting. An ordinary
reboot still follows the selected slot. To load NixOS from Fastboot Mode,
run plain `shiba-boot` on the paired workstation. If the phone stays in
fastboot, check the cable and port. If it stops at recovery, use the
keyboard or verify the new UART key and run `shiba-unlock`. A timeout
never triggers another restart or another image transfer.

The initial boot into this kernel needed Volume Down. Two subsequent
`shiba-boot --restart` cycles completed with USB-Cereal attached and
no manual input. Each UART capture showed one Linux bootloader request,
the firmware reason `reboot bootloader`, fastboot, one new kernel and
one switch to the installed root. The installed system answered over
pinned SSH with distinct boot IDs. From the restart request through the
independent health report took about 65 seconds in each run. The LUKS
header, both readbacks of all 36 boot ranges and the slot flags matched
the baseline. A stayed selected. These tests covered an orderly restart
with a connected host. Watchdog resets and power-on follow separate paths.

#### Return from GrapheneOS A

With A selected, a plain `systemctl reboot` on the Pixel starts the
installed GrapheneOS build. To return to NixOS, unlock Android once
on the handset, keep USB attached and run `shiba-boot --from-android`
on the paired workstation. This path needs an already authorized ADB
connection. For NixOS development cycles, `shiba-boot --restart` skips
the Android boot and its interactive unlock.

The Android path uses the same warm USB image and installed SSH pin.
Add an `android` object to the private `binding.json` with four string
fields from the reviewed GrapheneOS installation.

| Field | Expected value |
| --- | --- |
| `build` | `ro.build.version.incremental` |
| `release` | Android kernel release from `uname -r` |
| `vbmeta` | `ro.boot.vbmeta.digest` |
| `updater_sha256` | SHA-256 of the System Updater APK in the signed release |

The host checks the paired USB port and serial, completed Android boot,
slot A, build identity and [System Updater pause](#system-updater-pause)
twice before requesting bootloader fastboot over ADB. It checks the APK
path and digest, the disabled state for user 0, and absence of the client
process and scheduled jobs. These checks cannot establish whether
`update_engine` has work in progress. Avoid this route during an update.
If a check fails, inspect the phone before retrying. The tool never
changes the updater state. In fastboot it applies the usual USB image
and slot checks, then waits for the installed NixOS system over SSH.

On the development Pixel, a normal restart from the warm kernel reached
GrapheneOS A (`2026121001`). After one Android unlock, the return command
took about 75 seconds to reach the installed NixOS system. UART recorded
one bootloader request, one new kernel and one switch to the installed
root. KeyMint unlocked the root without a passphrase. Independent checks
confirmed a new boot ID, the expected SSH identities, the same LUKS
header and two matching readbacks of all 36 boot ranges. Both slots
retained their flags. B was still mixed and marked unbootable then.

#### Installed root test

With no token, stage 1 offered recovery and left the storage worker idle.
The verified 16 MiB header backup matched the locked partition. After
interactive enrollment, both the slot 0 metadata and its entire keyslot
area matched the backup. Ordinary SSH passphrase recovery completed that
boot. On a second boot with the same 28,323,840-byte USB image and a new
boot ID, the provider opened `mobile-root` without input. The installed
system mounted ext4 over dm-crypt on the expected partition. The complete
enrolled header was unchanged across that restart.

Both boots reported 14 storage replies, three follow-up reads, one
KeyMint claim and a closed worker. The diagnostic `follow-timeout`
describes the idle wait for another storage request after those replies.
The successful mapper open and installed-system checks establish the
unlock result. The UART and SSH identities matched, both readbacks of
all 36 boot ranges matched the baseline, and the USB data check passed.
No boot partition was flashed. Only a disposable
sample has been tested across power-off.

### Side buttons on an awake Pixel

The stock `/gpio_keys` node describes all three buttons. The regular
[development image](#development-root-unlock) has evdev and leaves
the node unbound. The separate `sideKeysKernel` profile adds only
`CONFIG_INPUT_KEYBOARD=y` and `CONFIG_KEYBOARD_GPIO=y`. It disables
the default AT keyboard driver and keeps suspend off. Linux handles
the GPIO interrupts and debounce through its standard `gpio-keys`
driver. No board patch or extra firmware is needed.

Use the same private inputs and development ramdisk. This profile
inherits development root unlock. Keep a verified passphrase recovery
image and the regular USB boot image. Keep the existing pairing intact.

```sh
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.developmentRootRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.sideKeysKernel")
python3 -B tests/handheld-image.py --side-keys "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --side-keys --kernel "$kernel" --ramdisk "$rd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$HOME/shiba-private/side-keys.img"
```

Boot that verified image temporarily with `fastboot boot`. Confirm the
kernel, installed root and USB SSH before touching the buttons.
On this installation logind maps a short Power press to shutdown.
Hold a low-level inhibitor for the duration of the test. Set `pixel`
to the pinned installed-system SSH target.

```sh
ssh "$pixel" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-side-keys --why="Side button verification" perl -' < tools/shiba-side-keys.pl
```

Wait for the ready message, then briefly press and release Volume Up,
Volume Down and Power, separately. The reader opens only the event
device under `/sys/devices/platform/gpio_keys`. It reports a press
and release for each key and rejects a dropped event or incomplete
sequence. The inhibitor expires when the command ends. Avoid further
Power presses. Check the boot ID and system health before returning
to the regular USB kernel.

On the development Pixel the new driver registered alongside Goodix.
The stock pinctrl groups were `gpa6-2` (Volume Up), `gpa4-1` (Volume
Down) and `gpa4-0` (Power). Each physical button delivered a press and
release through evdev and advanced its own GPIO interrupt count.
The encrypted root unlocked automatically and USB stayed up on the
same boot. This test covers input while awake. It leaves the choice
of screen blanking, shutdown and wake behavior to a separate test.

### Read-only battery gauge

The regular `--development-root` USB image registers the read-only
MAX77759 on its own. A built-in late initcall looks up the replacement
HSI2C11 adapter by its device tree node. It requests one client at
`0x36` only on the matching board and adapter. It drops an unbound
client and leaves an occupied address alone. Absence or failure of
the gauge does not gate USB or the disk unlock. The development
ramdisk, passphrase recovery and Wi-Fi test kernels keep their
separate roles.

On the installed system, read `/sys/class/power_supply/shiba-battery`.
For instance, `capacity` gives percent, `temp` tenths of a degree
Celsius, `voltage_now` microvolts and `current_now` signed microamps.
With a freshly booted Pixel connected to the pinned USB host, check
all seven properties and the port controller without changing either
client.

```sh
umask 077
ssh "$pixel" sh -s -- --registered < tools/shiba-gauge.sh > "$HOME/shiba-private/dev-gauge-report"
python3 -B tests/handheld-gauge-report.py --registered --report "$HOME/shiba-private/dev-gauge-report"
```

Existing USB pairings keep their original image until updated.
Save the verified pairing first. Update the image and both pinned
digests (image and kernel configuration) together. Verify the boot
and recovery checksums, then test the [paired restart](#button-free-restart-from-nixos).

The Pixel 8 registered the gauge once on each of two development boots,
including a paired restart. Four samples per boot passed the checks
for all seven properties. The client stayed bound, the USB controller
reported zero errors and both 1 MiB transfers matched. This driver
only reads the gauge. It does not configure charging.

#### Manual gauge qualification

Use the separate `gaugeKernel` to test manual registration and removal.
It keeps the development root unlock and ramdisk. It adds
`CONFIG_BATTERY_MAX17042=y` and `CONFIG_SHIBA_MAX77759_GAUGE=y`. The
USB port controller and battery gauge share HSI2C11. Only the port
controller is active at boot on this manual profile.

```sh
rd=$(nix build --no-link --print-out-paths --impure --expr "$profile.developmentRootRamdisk")
kernel=$(nix build --no-link --print-out-paths --impure --expr "$profile.gaugeKernel")
python3 -B tests/handheld-image.py --gauge "$kernel" "$rd/initrd" "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --gauge --kernel "$kernel" --ramdisk "$rd/initrd" \
  --v4-audit "$audit" --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$HOME/shiba-private/gauge.img"
```

Keep the regular USB image and a verified passphrase recovery image.
Boot the verified test with `fastboot boot`. Confirm the running
configuration and installed root. Set `pixel` to the pinned SSH target.
Run one sampler at a time and keep the USB cable attached.

```sh
umask 077
ssh "$pixel" 'sh -s' < tools/shiba-gauge.sh > "$HOME/shiba-private/gauge-report"
python3 -B tests/handheld-gauge-report.py --report "$HOME/shiba-private/gauge-report"
```

The sampler checks the port, creates a temporary I²C client at
`0x36`, and removes it on exit. It refuses to take over an existing
client. The driver requires the disabled stock MAX77759 node, type 2,
a 5 mΩ shunt, identity `0x6200` and task period `0x1680` or `0x2d00`.
The driver skips gauge initialization, model programming, alert
changes and IRQ setup. The register map allows reads from nine
addresses and blocks writes. This profile provides no charge
control or charging status.

For each of four samples the host checks the Linux power supply values
against register reads immediately before and after. Each field needs a
stable pair at least once. The task period must stay constant throughout
the sample. The signed charge counter advances in steps of 1,000 µAh
at `0x1680` and 2,000 µAh at `0x2d00`. It is a relative counter. Use
capacity for the percentage.
Verify USB and system health after client removal, then return to the
regular development kernel.

On the development Pixel the first probe recognized the gauge and
rejected its task period of `0x2d00`. The sampler removed the unbound
client. The revised profile accepted both observed periods. On a
fresh USB boot all seven properties matched stable register pairs.
Removing the gauge left the port controller responsive. The same
boot passed a 1 MiB data transfer with zero controller errors.

### Qualification sequence

1. Generation, encryption, authenticated decryption and rejection of a
   modified tag passed before disk unlock across a [clean restart](#disposable-keymint-round-trip-across-boots)
   and a separate [fastboot power off](#recovery-after-power-off).
2. [Boot authorization](#physical-root-enrollment-readiness) remains open.
   The measured USB boot does not meet the physical-root release policy.
3. The [stage 1 provider](#disposable-mobile-nixos-provider-across-boots)
   passed an altered-envelope recovery and an automatic open across
   boots. Missing-device and timeout paths still need handset checks.
   Keep the wrapped envelope outside the public source and the plaintext
   outside the store, arguments, logs and persistent files.
4. The [development profile](#development-root-unlock) passed enrollment,
   independent recovery and unattended unlock of the installed root.
   Preserve the recovery passphrase when testing kernel or firmware changes.
5. [Return from GrapheneOS A](#return-from-grapheneos-a) passed with the
   same enrolled root and USB development image.

The next milestone is [Wi-Fi](wlan-pcie.md), followed by a touch-oriented Wayland
session, charging and audio. Keep deep sleep experiments on the
recovery profile until wake is reliable.

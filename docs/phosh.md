# Phosh on the Pixel 8

For a regular boot with screen authentication, use the
[installed session](#opt-in-installed-session). The preview is a short
test for machines still running the console.

## Temporary preview

Start on the unlocked 7.3.11 NixOS console with a trusted USB SSH
connection. The preview runs on tty8 for up to three minutes. It
does not switch the NixOS generation, write a boot image, change
the saved station profile or enable suspend.

This is an **unlocked demo session**. Keep the handset in sight. Use
only disposable text and leave the screen lock alone. The temporary
user has no password, and the session has no login manager. If a lock
screen appears, stop the preview over USB or wait for the console.
Never use the disk passphrase on the Phosh lock screen.

Build on the workstation with an AArch64 builder. Use the pinned
installed-system SSH connection from the [station setup](wlan-profile.md).
The following example uses its existing known-hosts file.

```bash
set -euo pipefail
preview=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-phosh-preview)
pin=$HOME/.local/share/pixel8-shiba-usb/development-root-1/installed-known-hosts
phone=(ssh -F /dev/null -T -b 172.16.88.1 -i "$HOME/.ssh/id_ed25519"
  -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes
  -o HostKeyAlgorithms=ssh-ed25519 -o GlobalKnownHostsFile=/dev/null
  -o UserKnownHostsFile="$pin" root@172.16.88.2)
nix-store --export $(nix-store -qR "$preview") |
  "${phone[@]}" 'nix-store --import >/dev/null'
"${phone[@]}" "$preview/bin/shiba-phosh-preview"
```

The public package closure stays in the handset store until garbage
collection. The launcher requests a temporary systemd identity and a
seatd socket restricted to that group. Phoc uses Pixman on simpledrm
and treats `Unknown-1` as the built-in panel. At scale 2 the 1080×2400
panel provides a 540×1200 logical desktop. [The keyboard](../nix/phosh-keyboard.nix)
uses Instantnoodle's wvkbd fork, Phosh adapter and text input monitor.
The configured heights are 320 in portrait and 180 in landscape.
Open Text Editor, tap a blank page and type a short test word.

To stop early from a second pinned SSH session, run
`systemctl stop shiba-ui.service`. The foreground launcher switches
back to tty1. A separate timer also requests tty1 after 195 seconds.
Check that `getty@tty1.service` is active, `/sys/class/tty/tty0/active`
reads `tty1` and both `/run/shiba-ui` and `/run/seatd.sock` are gone.
Use `journalctl -b -u shiba-ui -u shiba-seat` for startup errors.

The demo has no GNOME session manager, sound server, NetworkManager,
telephony or sensor services. It does not exercise the battery indicator,
lock authentication or suspend. Keep using USB for management.

On the development Pixel, the initial 3× preview with Stevia accepted
touch input in Text Editor, but the keys were too small. With the 2×
preview Phoc reported 1080×2400 at 60 Hz. The operator opened Text
Editor and confirmed that the desktop and wvkbd sizes were comfortable
and that typing worked. This covered portrait orientation only.

## Opt-in installed session

[The module](../modules/shiba-phosh.nix) is part of the opt-in
`stablePhoshSystem` stage 2 build. Existing console builds do not
import it. Start from the running 7.3.11 installed system with a
working USB connection. With the private inputs and `profile` expression
from the [handheld build](handheld.md), build the system on the workstation.

Choose the account **before** first activation. The default
`$profile.stablePhoshSystem` uses an unprivileged account named
`handset`. For a personal account, keep a small Nix file outside the
checkout and reuse it on every build. Set `SHIBA_PHOSH` to its absolute
path. An example for an administrator follows.

```nix
{ user = "operator"; administrator = true; }
```

The administrator joins `wheel` and runs `sudo` from Console using the
screen password. This grants full administrative access. Choose a strong,
unique password. The option does not add SSH keys or enable password
authentication over SSH. Both profiles keep the existing USB recovery
connection. Do not put a password or hash in the Nix file.

```bash
: "${SHIBA_PHOSH:?set the path to the private Phosh settings file}"
system=$(nix build --impure --no-link --print-out-paths \
  --expr "$profile.stablePhoshSystemFor (import (builtins.toPath (builtins.getEnv \"SHIBA_PHOSH\")))")
nix-store --export $(nix-store -qR "$system") |
  "${phone[@]}" 'nix-store --import >/dev/null'
"${phone[@]}" "$system/bin/switch-to-configuration dry-activate"
```

Keep this closure private. It includes the authorized SSH public key
and machine layout digest. The kernel and initrd links in the system
output do not replace the Android boot image. Keep the confirmed slot
and its paired Wi-Fi client in place.

Before a live test, record the resolved paths of `/run/current-system`
and `/nix/var/nix/profiles/system`. Check that the running system and
the profile point to the same working console generation. Review the
dry run, including any changes to SSH and networking. On the original
console generation the firewall accepts SSH globally and the station
adds its own drops for Wi-Fi. The current generation permits SSH on
USB only. Before a firewall reload, stop an active station from the
workstation with `shiba-wifi run stop` and check that `wlan0` is down.
Keep both the paired firmware and the saved station credential in place.
The next normal boot will activate the radio again.

On a provisioned phone, mask the boot helper for the rest of this boot
after stopping Wi-Fi. Run the following on the **Pixel** as root, with
`system` set to the imported store path. The timer reboots into the
previous console after five minutes if USB access is lost. Run the test
in a separate unit so that an SSH disconnect cannot interrupt activation.

```bash
set -eu
profile=/nix/var/nix/profiles/system
console=$(readlink -f "$profile")
test "$(readlink -f /run/current-system)" = "$console"
test "$(readlink -f /run/booted-system)" = "$console"
test -x "$system/bin/switch-to-configuration"
cmp "$console/shiba-watchdog-handoff.json" "$system/shiba-watchdog-handoff.json"
test "$(cat /sys/class/net/wlan0/operstate)" = down
systemctl mask --runtime shiba-wifi-boot.service
systemd-run --unit=shiba-stage2-restore --on-active=5min "$console/sw/bin/systemctl" --no-block reboot
systemd-run --unit=shiba-stage2-test --wait "$system/bin/switch-to-configuration" test
```

Verify a fresh USB SSH connection, the success of the test unit,
`systemctl is-system-running`, the resolved target of `/run/current-system`
and the unchanged console profile. Stop `shiba-stage2-restore.timer`
with `systemctl stop` once these checks pass. Rebooting still returns
to the console until you select another profile. The test creates
local accounts and updates configuration on the encrypted root.

For a longer trial, once the live switch has finished, an already
activated radio can rejoin the development network using the paired
workstation profile. Run `shiba-wifi run online`, then
`shiba-wifi run status`. This does not change the installed profile.
Leave the boot helper masked until restart.

The account starts locked. Phosh checks for a password before starting
on tty1, so a blank display is expected on first activation. Verify
USB SSH again. Read the selected account with
`user=$(systemctl show phosh.service -p User --value)`. Check that
`passwd -S "$user"` reports `L` and that Phosh is inactive. From a
workstation terminal run
[`tools/shiba-phosh-password.sh`](../tools/shiba-phosh-password.sh)
to set a separate screen password through the pinned connection. This
runs the Pixel's interactive `passwd`. The password never goes into a
command argument, Nix option or file in the project. To change it later
use `passwd "$user"` as root on the Pixel.

After enrollment, run `systemctl start phosh.service` on the Pixel.
Check that the first screen is locked. Test unlock, typing, relocking
and USB access before selecting a new default. Rolling back to an
older configuration that omits the account can remove its password.
Treat the home directory as persistent even after such a rollback.

Changing the configured name creates a different NixOS user. To keep
an enrolled account, stop the old session and rename the user and home
before switching. Verify that the target name and home are unused, no
processes remain for the old UID, and the new login retains that UID,
the private home and password status `P`. Do not start a new session
under the old account during migration.

The installed session keeps networkd, USB SSH and the existing Wi-Fi
service. Automatic suspend is off. Screen authentication and KeyMint
disk unlock are separate. A screen password does not protect against
booting another image on an unlocked bootloader.

With `SHIBA_PUBLIC_KEY` set as for the handheld build, run
`nix eval --impure --file tests/handheld-phosh.nix` from the repository
root to compare the desktop and console settings without activating them.

## Keyboard access while locked

Phosh hides the application's keyboard when locking. It must still be
possible to open a new keyboard over the unlock prompt. The installed
session uses Instantnoodle's wvkbd fork, Phoc's `osk` surface namespace,
the Wayland input-method monitor and the GTK focus patch. The OSK
service restarts on exit. The desktop accessibility preference for
the on-screen keyboard stays enabled even in docked mode.

Run both host checks from the checkout. These use a private compositor
and empty entries. The first checks rendered keys and D-Bus visibility
across an app-to-lock transition, dismissal, reopening and rotation.
The second checks focus while switching entry modes.

```bash
nix build --no-link .#checks.x86_64-linux.phosh-keyboard-visibility \
  .#checks.x86_64-linux.phosh-entry-im
```

Check the physical session separately. Start locked and unlock locally.
Open Text Editor, type disposable text and leave the keyboard visible.
Lock the screen. Swipe up and use the keyboard button to open the full
keyboard. Switch back to the keypad, reopen wvkbd and unlock with it.
Confirm typing works again in the editor. A D-Bus visibility flag alone
cannot establish that the keys rendered or that authentication worked.

## Power and volume buttons with Wi-Fi

Use a temporary USB boot to check the buttons on the installed Phosh
system. The stock device tree describes all three buttons in
`/gpio_keys`. The trial adds the standard Linux GPIO keyboard to the
[7.3.11 Wi-Fi client](wlan-driver.md#linux-7311-on-the-installed-root).
Both use the same stage 1. Keep the paired boot image for recovery.

Use the private inputs in that guide, the pinned `phone` SSH command
above and the `lz4`, `mkbootimg` and `unpack_bootimg` tools.
Choose `--defer-wifi` for a temporary button test.
It masks automatic station startup for this boot so the installed
profile stays paired to its original kernel.

```bash
set -euo pipefail
umask 077
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableWlanKeysKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -B tests/handheld-image.py --wlan-keys "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --wlan-keys --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/wlan-keys-usb.img"
```

Use `fastboot boot` on the paired Pixel only. Leave the slots unchanged.
Once the installed system answers, check the service mask.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'test "$(systemctl show -p LoadState --value shiba-wifi-boot.service)" = masked'
```

Use the [temporary station](wlan-profile.md#station-on-a-temporary-usb-boot)
with this kernel. Activate it and run `station online`. Verify traffic
before and after the button test. Start the reader from the workstation.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-side-keys --why="Phosh button test" timeout 600 perl - --power-twice' \
  < tools/shiba-side-keys.pl
```

The reader opens only the GPIO event node. The inhibitor stops logind
from acting on Power while Phosh receives the events. Unlock Phosh,
press and release Volume Up and Volume Down separately, then briefly
press and release Power. Once the screen goes dark, wait five seconds
and briefly press Power again. The reader requires two distinct Power
presses and releases. Check that the display lit up, the same session
is still locked and the full keyboard can unlock it. A tap or the
[USB recovery command](#display-wake-on-the-installed-wi-fi-kernel)
can restore a blank display. Linux stays awake throughout this test.

Check `station reconnect`, run `station stop` and `station deactivate`,
then reboot normally to restore the installed kernel and automatic Wi-Fi.

### Why the trial disables system wake for the buttons

The stock tree marks all three keys as wake sources. During a reboot,
`gpio_keys_shutdown()` calls the suspend routine even when the kernel
has no system sleep support. The first trial tried to arm a wake IRQ
and logged `-ENXIO` because the Zuma IRQ chip has no `irq_set_wake`
callback. On this build there is no `power/wakeup` switch in sysfs.

The [temporary board patch](../patches/shiba-gpio-keys-awake.patch)
leaves system wake disabled for Shiba's `gpio_keys` device when
`CONFIG_PM_SLEEP` is off. Evdev and Phosh still handle screen wake.
A future suspend build needs a working wake interrupt path and its
own wake tests.

### Pixel 8 button results

On the 7.3.11 USB trial, evdev reported a press and release for each
volume button and two separate Power presses and releases. The first
Power press blanked and locked the display. The second lit it about
seven seconds later with authentication still required.

Repeating with the test reader and inhibitor gone, Power locked Phosh
while wvkbd was open in Text Editor. The app keyboard hid, the display
woke on the next Power press and the full keyboard opened over the
lock screen. Local authentication returned to the same editor.
Neither Phosh nor the keyboard service restarted. Both cycles kept
Wi-Fi carrier. A separate reconnect and bidirectional LAN transfers
passed without interface errors or drops on the first boot.

With the shutdown fix, the same buttons registered and the full
keyboard unlocked the session again. Two Wi-Fi reconnects worked.
The receive drop counter rose by one between samples and stayed
unchanged during all three transfers. Both error counters stayed at
zero. Serial confirmed that the wake IRQ and shutdown errors were
gone. Slot B restarted with automatic unlock and Wi-Fi. All 36 boot
ranges matched. Audio volume and wake from suspend remain untested.

### Pair the button kernel with automatic Wi-Fi

For an upgrade, use the same kernel and stage 1 with `--boot-wifi`.
The packer requires exactly one of the two Wi-Fi options with
`--wlan-keys`. The images differ only in the service mask in the v4
command line. Neither image includes the station credential or firmware.

```bash
python3 -B tools/shiba-handheld.py --wlan-keys --boot-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/wlan-keys.img"
```

Follow the [Wi-Fi profile migration](wlan-profile.md#move-the-same-network-to-a-new-client-kernel)
in order. Keep the old kernel and workstation pairing for recovery.
Remove the old handset profile while still running the old kernel.
Boot `wlan-keys.img` over USB to test the station and provision it,
then boot the same bytes over USB again to test automatic startup.
Check the buttons, Phosh, traffic and reconnects before considering
the [slot B upgrade](handheld.md#updating-the-installed-wi-fi-kernel-to-7311).

## Display wake on the installed Wi-Fi kernel

**Tap the screen once to wake it**, then swipe up. On
`stableWlanKeysKernel`, a brief Power press locks and blanks the screen.
Press Power again to show the lock screen. If the full keyboard was
open in an app, use the keyboard button on the lock screen to reopen it.
The earlier `stableWlanClientKernel` has touchscreen input only.
Both builds keep Linux awake during display blanking. The three-minute
idle timeout blanks the screen and requires authentication.

During the first trial the display looked dark even though the DRM
output reported `On`. A display cycle and a brightness increase
restored visibility. Phosh's logarithmic brightness mapping on this
panel takes the default 30% idle value to a hardware level of 140 out
of 3514. Requesting and cancelling dimming reproduced 1074 → 140 →
1074. The profile now keeps the selected brightness up to blanking.
The user can re-enable idle dimming. This change does not affect the
lock timeout, authentication or suspend policy.

For a USB recovery check, run the following on the Pixel as root.
It requests the lock and lights the screen again. The calls target
the current Phosh user. `SetActive false` requests display power only.
Phosh 0.54 reports the lock duration through `GetActiveTime`. After the
delay it should be positive and the screen should still ask for the
password. The initial logind `LockedHint` can be stale when the shell
locked before it connected to logind.

```bash
set -eu
user=$(systemctl show phosh.service -p User --value)
runtime=/run/user/$(id -u "$user")
saver() {
  runuser -u "$user" -- env XDG_RUNTIME_DIR="$runtime" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    busctl --user call org.gnome.ScreenSaver /org/gnome/ScreenSaver \
      org.gnome.ScreenSaver "$@"
}
saver Lock
sleep 2
saver SetActive b false
saver GetActiveTime
```

## Handset results

On the development Pixel, locking with wvkbd open in Text Editor hid the
app keyboard. The operator opened the full keyboard on the lock screen,
returned to the keypad, reopened wvkbd, unlocked locally and resumed
typing. Both the shell and OSK service kept their original processes.
One headless landscape test logged a pending Phoc layout transaction
while passing the rendering checks. The handset journal showed no
such timeout during the portrait test.

A tap woke the explicitly blanked display before the 60-second safety
timer expired. With the new idle setting, a normal storage boot started
the locked Phosh session, USB SSH and the saved Wi-Fi station. All 84
samples from 43 to 212 seconds of uptime showed requested and actual
brightness of 1074. The display blanked after 180 seconds of session
idle time. A tap lit it again while the session remained locked.
The operator unlocked with the same password after reboot. This
checks display wake with Linux awake. It does not exercise system
suspend.

## Freezing the installed Phosh session

The [RAM wake test](ram-sleep.md#power-wake-with-touch-and-usb) leaves
the installed system offline. This separate USB trial runs Phosh from
the writable encrypted root. It tests whether userspace and kernel
threads can freeze, the storage queues can drain and the same locked
desktop can resume. The UFS link stays active. The kernel keeps Wi-Fi
off until reboot. System sleep and CPU hotplug remain disabled.

Use the private inputs and pinned SSH connection from the side-key
test. Save work first. Keep USB data and serial attached, record serial
from before boot and retain the working B image. A failed test on a
mounted root may need a hardware restart.

```bash
set -euo pipefail
umask 077
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshFreezerKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-freezer "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-freezer --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-freezer.img"
```

The Nix build applies the changes from linux-shiba
`091f6c6938dc53f29fe9d71297f04217eae6f7d8` to the pinned side-key
kernel so the normal B build and its paired station profile stay unchanged.
Only `FREEZER`, `SHIBA_UFS_FREEZER_TEST` and `SHIBA_PHOSH_FREEZER_TEST`
are added to its enabled settings. Check the embedded initrd against
the known-good B build. Use only a temporary fastboot boot of the
verified image. Check the USB route, fresh boot ID, kernel configuration
and build ID against that image before running the following once.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py "$capture"
```

With the Wi-Fi service masked, the runner binds the platform driver
on PCIe channel 1 to expose the test control. It requires an empty PCI
bus and leaves the link down. It locks Phosh, writes a disposable file
on the encrypted root and waits for a fresh watchdog interval. After
syncing, it sets a two-second timeout per freezer stage. The kernel
allows one attempt.
It drains four data queues and the device well-known LUN, exercises the
powered UFS suspend and resume callbacks, then watches for commands
with the queues open for six seconds. The runner restores the previous
timeout, verifies both old and new data with direct reads, checks the
shell and keyboard process IDs and waits for another watchdog reload
from PID 1. Keep the private capture out of Git.

Check the serial report before rebooting. Return to B with a normal
restart. Verify automatic unlock, Phosh, Wi-Fi and the saved boot ranges.
For host-only regression tests, use the matching Linux worktree.

```bash
python3 -IB tests/phosh-freezer-host.py "$linux"
python3 -IB tests/wlan-ufs-freezer.py "$linux"
python3 -IB tests/phosh-freezer-runner.py
python3 -IB tests/phosh-freezer-unit.py
```

### Pixel 8 result

On December 29, the first preflight found the driver unbound and
stopped before the freeze. After the explicit probe on the same boot,
userspace and freezable kernel threads each froze in 2 ms. All four
data queues and the device management queue resumed. Linux counted
zero SCSI, management, task management or UIC commands while observing
the open queues. The two watchdog samples were 6,062 ms apart and
showed 59 then 52 seconds remaining. PID 1 reloaded it to 59 seconds.

The original locked shell and keyboard processes stayed active.
The runner verified the original file and a fresh write after thaw.
USB SSH echoed 1 MiB both before and after the test. The normal
restart restored automatic unlock and Wi-Fi on B. All 36 boot ranges
matched. This run did not enter system sleep or measure power savings.

The workstation's default DHCP rule left the newly enumerated USB
interface without the required address on the trial and first return.
After applying the temporary [host rule](handheld.md#host-addressing)
on the Pixel's port, a second normal B boot brought SSH back unaided.
The 1 MiB USB echo, Wi-Fi DNS and HTTPS, and all 36 ranges passed again.

### SCSI bus rehearsal

Use this follow-up on a separate USB boot. The first freezer test
quiesces the data queues and invokes the powered UFS callbacks directly.
This profile also dispatches the SCSI bus suspend and resume callbacks
for every logical unit. It keeps system sleep and CPU hotplug disabled.

| Logical units | Check |
| --- | --- |
| Four data disks | The `sd` driver must set and clear its suspended flag. The kernel requires write-through caching and no managed start/stop. |
| Boot and RPMB | Require unbound queues with the early storage claim closed. No client is attached and no request is sent. |
| UFS device | Run the retained device callbacks through the SCSI bus and nest the powered host callbacks inside them. |

The kernel takes active runtime references and drains the queues with
deadlines before entering the SCSI layer. The same task owns each
quiesced queue. This keeps the SCSI layer from waiting on a request held
by a frozen task. If any stage fails, resume the successful devices in
reverse order and release the remaining queues. After resume, observe
the open queues for six seconds with tasks still frozen. Require zero
additional commands across the callbacks and that observation window.

Use the same private inputs, serial recording, temporary boot and recovery
procedure as above. Select the SCSI profile explicitly at each step. The
old runner and replay mode reject a SCSI test image.

```bash
set -euo pipefail
umask 077
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshScsiKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-scsi "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-scsi --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-scsi.img"
```

After verifying the identity of the temporary boot, run the test once.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --scsi' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --scsi "$capture"
```

A passing report requires the seven-device record, the powered host and
device records, all four command counters at zero during the test and a
continuous watchdog countdown. Check the direct readback and desktop
results separately. Return to B and verify its normal boot checks.

#### Two boots on December 29

Two separate boots of the same USB image exercised the
[SCSI callbacks](https://git.4ray.co/jean/linux-shiba/commit/7cb5d9b57402f6b3d866afde532370cb50484065)
on the writable encrypted root. Wi-Fi stayed off. All seven logical
units suspended and resumed on each boot. The controller counted
zero additional commands on both runs.

| Boot | Userspace freeze | Kernel thread freeze | Watchdog sample interval | Seconds left before / after / next reload |
| --- | ---: | ---: | ---: | ---: |
| First | 2 ms | 1 ms | 6,289 ms | 56 / 50 / 59 |
| Repeat | 4 ms | 4 ms | 6,255 ms | 56 / 49 / 59 |

Both runs preserved the locked Phosh shell and wvkbd processes.
Direct reads verified the file written before the freeze and a fresh
write after thaw. USB SSH echoed 1 MiB before and after each run.
Both normal restarts unlocked B automatically and restored Phosh,
wvkbd and Wi-Fi. DNS and HTTPS over Wi-Fi passed. All 36 boot ranges
and both slot records matched the baseline. These trials kept UFS
powered and did not enter system sleep or measure energy use.

### Device preparation on the encrypted root

This temporary USB kernel runs Linux's device PM preparation and
completion phases between the task freeze and the SCSI rehearsal.
The PM core walks the live device list. On completion it visits
prepared devices in reverse order, also after a partial failure.
Some devices have no callback for one or both phases. Count the
devices and the actual callback invocations separately.

The trial requires the UFS host to enter the prepared state, take
its reference to the device management unit and release it on
completion. The command counters cover the entire walk, the SCSI
rehearsal and the six seconds with queues open. Wi-Fi stays off and
the encrypted root stays mounted. Keep the watchdog and serial capture
running. The two-second deadline checks progress between devices.
A stuck callback can still require a restart.

Use the same private inputs, paired workstation, USB boot and recovery
checks as above. The build verifies the original configuration before
adding the preparation option. It enables the PM core, generic domain
sleep support, firmware cache and VT console sleep support. System
suspend, hibernation and CPU hotplug remain disabled. Side keys still
provide input without arming wake IRQs.

```bash
set -euo pipefail
umask 077
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshPrepareKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-prepare "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-prepare --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-prepare.img"
```

After booting the verified image over USB, check the kernel identity
and fresh boot ID. Run the test once with both USB-Cereal leads attached.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --prepare' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --prepare "$capture"
```

Require equal prepared and completed device counts, at least one
callback in each phase and the full SCSI, desktop and watchdog checks.
Restart normally and verify slot B, automatic unlock, both networks
and the saved boot ranges. Keep the image and capture private.

#### Device preparation results on December 29

Both boots used the same image with the
[Linux preparation changes](https://git.4ray.co/jean/linux-shiba/commit/f8bf873c308ae8e82ae1f0f38103049209e196b4).
Each completed every entry it prepared. The number of registered
entries differed by one between boots. The recorder captures counts
only, so it cannot identify which entry differed.

| Boot | Prepared / completed | Prepare / complete callbacks | Userspace / kernel freeze | Watchdog sample interval |
| --- | ---: | ---: | ---: | ---: |
| First | 710 / 710 | 12 / 2 | 2 / 2 ms | 6,250 ms |
| Repeat | 709 / 709 | 12 / 2 | 5 / 1 ms | 6,192 ms |

The UFS reference went from clear to held and back to clear each
time. Both runs resumed all seven SCSI units with zero additional
commands. Direct reads verified data written before and after thaw.
PID 1 reloaded the watchdog. Phosh stayed locked with its original
shell and keyboard processes. USB SSH echoed 1 MiB before and after
each run. Both normal B restarts restored automatic unlock, the desktop,
USB and Wi-Fi. DNS and HTTPS passed over Wi-Fi. All 36 boot ranges
and both slot records matched the baseline.

These checks cover preparation and powered storage recovery.
The PM core did not run the system-wide device suspend phase.

### Synchronous device suspend and resume

This separate USB boot runs the normal device suspend and resume
callbacks on the encrypted root. The trial freezes tasks, prepares
the devices, drains the seven SCSI queues and releases the individual
device locks before handing control to the PM core. It uses
`pm_async=off` so the task that owns the queues runs both passes.
Even on a partial failure, the PM core must resume the devices that
suspended and complete every prepared entry.

Use the same private inputs and recovery checks as for preparation.
Keep both USB-Cereal leads attached. The trial requires a configured
high-speed USB gadget, an active UFS link, an idle Wi-Fi host and
the running CL0 watchdog. A two-second budget covers the device
walk, with checks between devices and after completion. A callback
that hangs may still require a restart.

```bash
set -euo pipefail
umask 077
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshDevpmKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-devpm "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-devpm --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-devpm.img"
```

Boot the verified image over USB. Check the kernel identity and
fresh boot ID before running the test once.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --devpm' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --devpm "$capture"
```

The PM core counts suspended entries separately from callbacks.
It requires a matched pair of driver reports for UFS, DWC3, Goodix
and CL0. The six-second observation starts after the queues reopen,
while tasks are still frozen. Check the direct reads, locked desktop,
USB transfer and watchdog reload after thaw. Restart normally, then
verify slot B, automatic unlock, both networks and the saved boot
ranges. Keep the image and serial log private.

The kernel leaves UFS and USB powered. It skips the late and noirq
phases and never enters system sleep. The Goodix resume check covers
communication with the controller. Confirm input separately with a
physical tap and release. Do this after the runner finishes, while
the phone is still on the test kernel. Check that the lock screen
appears and the lock duration from `saver GetActiveTime` continues
to increase. Use the `saver` function above. Waking the screen can
make `GetActive` return false while Phosh still requires the password.

#### Synchronous device results on December 29

Two boots of the same USB image with the
[Linux device PM changes](https://git.4ray.co/jean/linux-shiba/commit/b48eef2c56778e1a9fb125e06b01ee61b087e9a9)
each prepared and completed 710 entries. The PM core accounted for
710 entries in both the suspend and resume passes. Of those, 278
used direct completion and none were syscore entries. A callback
count includes bus and platform dispatch, so it cannot tell us how
many devices powered down.

| Boot | Suspend / resume callbacks | Userspace / kernel freeze | CL0 at suspend / resume | Watchdog sample interval |
| --- | ---: | ---: | ---: | ---: |
| First | 393 / 393 | 5 / 1 ms | 59 / 59 s | 6,377 ms |
| Repeat | 393 / 393 | 3 / 3 ms | 55 / 55 s | 6,295 ms |

Both runs resumed all seven logical units and recorded zero UFS
commands during the freeze. Direct reads verified both writes.
PID 1 reloaded the watchdog, Phosh and wvkbd kept their processes,
and 1 MiB passed over USB SSH in both directions before and after
each cycle.

The first physical tap window expired. On the repeat, the Goodix
input device reported a new contact and `BTN_TOUCH` press, then
the contact ended and the button was released. The operator saw
the lock screen. An extra check for a blank screen after the tap
failed because the tap woke the display. The measured lock duration
increased from 151 to 172 seconds and covered the freeze.

Each normal restart into B restored automatic unlock, Phosh, wvkbd,
USB and Wi-Fi. DNS and HTTPS passed over Wi-Fi and a 1 MiB USB echo
matched. Both slot records and all 36 boot ranges stayed unchanged.
These runs did not measure sleep current.

### Late suspend and early resume

This USB image adds the late suspend and early resume passes to the
synchronous test. Wi-Fi stays off, the encrypted root stays mounted
and the USB cable stays connected. No interrupt masking, system sleep
or physical interaction is required. Use the same inputs and recovery
checks as above.

The PM core disables runtime PM for each entry that skipped direct
completion. Check each device's nesting depth before the disable,
after it and after the matching enable. The test admits only the
13 Samsung pin controllers as late and early callbacks. They verify
their identity, alias and bank layout, then return without touching
clocks or pad registers. Early resume must visit them in reverse order.
If a late callback fails, Linux already starts early resume. Calling
it again would hide errors before the normal resume pass.

In this profile the PM core treats a device link marked
`DL_FLAG_SYNC_STATE_ONLY` the same way when propagating direct
completion as when ordering suspend. The link coordinates driver
initialization and imposes no suspend order. A supplier may already
have entered direct completion before the consumer suspends. Clearing
the supplier's flag then would lose the matching runtime PM enable
on resume. The test still clears the flag for parents and ordinary
suppliers, and verifies the disable depth for direct completions too.

Inspect bindings with [sysfs metadata](pinctrl.md) only. Run the host
tests against the matching Linux tree before building the image.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-pinctrl.py "$linux"
python3 -IB tests/wlan-ufs-freezer.py "$linux"
python3 -IB tests/phosh-freezer-runner.py
python3 -IB tests/phosh-freezer-unit.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshLateKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-late "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-late --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-late.img"
```

After the temporary USB boot, verify the fresh boot ID, kernel
identity, locked desktop and connected high-speed USB gadget.
Run the test once, without touching the phone.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --late' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --late "$capture"
```

The sum of late entries and direct completions must equal the prepared
count. Every direct completion must have a matching restore. The
`sync_preserved` field counts links to suppliers already in direct
completion at the time of the check. Multiple links can reference the
same supplier. Check both driver reports and storage recovery before
restarting normally into B. Verify automatic unlock, USB, Wi-Fi, both
slot records and all saved ranges. Keep the image and logs private.

#### Late suspend results on December 29

The first trial returned busy after thaw. A diagnostic boot showed
278 direct completions during normal suspend, but only 277 skips at
late suspend. All 433 late entries resumed and both UFS checks passed.
The host model reproduced the lost flag when the consumer of a
sync-only link suspended after its supplier.

Two boots of the same USB image with the
[Linux late PM changes](https://git.4ray.co/jean/linux-shiba/commit/23fee65d18d67df77eeba05eb61951609d6051b0)
passed. Each counted three sync-only links to suppliers already in
direct completion, 393 normal callbacks each way, and 13 pin-controller
callbacks each way. The totals differ by one registered device between
boots. Each boot accounted for all its own entries.

| Boot | Prepared / completed | Direct / restored | Late / early | Watchdog sample interval |
| --- | ---: | ---: | ---: | ---: |
| First | 710 / 710 | 285 / 285 | 425 / 425 | 6,396 ms |
| Repeat | 709 / 709 | 284 / 284 | 425 / 425 | 6,345 ms |

The seven SCSI units resumed with no UFS commands during the frozen
interval. Direct reads, USB transfers and watchdog reloads passed.
The lock timer advanced across each test and Phosh and wvkbd kept
their processes. Both normal B restarts restored automatic unlock,
the desktop, USB and Wi-Fi. DNS and HTTPS worked over Wi-Fi.
Both slot records and all 36 boot ranges matched the baseline.

These were unattended tests. They covered communication with Goodix
on resume and did not include a physical touch. The noirq phase,
wake sources and sleep current remain untested on this profile.

### Suspending device interrupts

This USB-only trial adds the PM core's noirq suspend and resume passes
between late suspend and early resume. Linux suspends eligible device
interrupts, walks the devices and immediately reverses the transition.
The CPUs keep running. `CONFIG_SUSPEND` remains off, so the noirq
selector cannot dispatch driver callbacks. UFS and USB stay powered
and Wi-Fi stays off.

Start on a fresh connection. Leave both USB-Cereal leads and the
handset connector in place for the entire test. Before suspending
interrupts, Linux drains the USB-C alert thread while its I²C
controller can still deliver completion interrupts. The test refuses
a port that has already handled a cable event. It also checks for
registered device wake IRQs and rejects wake-enabled lines among
the IRQs it would suspend.

Use the private build inputs, late suspend host checks, USB boot and
recovery procedure above. Run the two additional host tests before
using the image.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-noirq.py "$linux"
python3 -IB tests/phosh-touch.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshNoirqKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-noirq "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-noirq --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-noirq.img"
```

On the paired USB boot, verify the kernel identity and run once.
Wait for the watchdog reload before checking the private serial log.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --noirq' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --noirq "$capture"
```

Require a matching device count on return. The noirq count excludes
syscore entries, which the late pass includes. The IRQ counts cover
the lines the kernel marks suspended, including lines already disabled.
They describe Linux IRQ state. They do not measure electrical signals.
Check the disable depth of the USB gadget, storage and USB-C alert IRQs
before, during and after the noirq pass. A failed entry already runs
noirq resume inside the PM core. Let the remaining resume passes finish
and return to B before another attempt.

For a physical check after a successful run, leave Phosh locked. Run
the following command and wait for `Ready for one tap`. Tap once near
the center and lift. Leave the phone locked until the reader exits.

```bash
"${phone[@]}" 'timeout -k 3 430 bash -s' < tools/shiba-phosh-touch.sh
```

The reader checks the Goodix IRQ count, contact and button transitions,
and elapsed lock time. It releases the input device after the first
tap or on failure. It prints no positions or input records.

#### Device interrupt results on December 29

Two boots of the same USB image with the
[Linux IRQ changes](https://git.4ray.co/jean/linux-shiba/commit/adb8bb27223cbef78567090985a3ec6d2170c414)
each prepared and completed 710 entries. There were 285 direct
completions and 425 noirq entries. All 425 returned. Neither pass
called a driver noirq callback.

| Boot | Eligible IRQs / suspended / restored | Userspace / kernel freeze | Watchdog sample interval |
| --- | ---: | ---: | ---: |
| First | 14 / 14 / 14 | 5 / 1 ms | 6,469 ms |
| Repeat | 14 / 14 / 14 | 4 / 4 ms | 6,459 ms |

The watchdog interval spans the full test, including a delay after
device resume. It gives no measure of the time spent with interrupts
suspended. CL0 had 59 seconds left at both device callbacks on both
boots. PID 1 reloaded it after each thaw.

All seven SCSI units resumed. No UFS commands ran during the freeze.
Direct reads verified the data written before and after the test.
USB and storage interrupt counts advanced across each trial and the
host kept the same USB device number and network interface index.
A 1 MiB round trip over USB SSH matched before and after each cycle.
The USB-C alert thread handled no events.

The locked shell and keyboard kept their processes. A tap after
the first cycle produced a Goodix interrupt, contact and release.
The operator saw the lock screen and the lock timer kept advancing.
The repeat ran unattended. Both ordinary returns to B verified
automatic unlock, Phosh, USB, Wi-Fi DNS and HTTPS. Both slot records
and all 36 saved boot ranges matched the baseline. System sleep,
wake events during the noirq pass and sleep current remain untested
on this profile.

### Driver callbacks with interrupts suspended

Use this wired USB image to run the driver callbacks that the preceding
test skips. It reverses the transition immediately. Keep both USB-Cereal
leads connected, start with Wi-Fi off and leave the phone locked.
The test keeps the storage and USB controllers powered. It never enters
firmware sleep or enables system suspend.

Before masking interrupts, the kernel checks which drivers would run.
It requires the Exynos PMU, the Zuma I²C controller and its USI parent,
the USI controller for the touchscreen and four transparent buses.
It rejects other callbacks, including wrappers supplied by a subsystem
or power domain. The PMU records when suspend is in progress. The Zuma
I²C driver leaves its inherited clocks alone. Both USI controllers
restore their protocol on resume.

The four buses bind to the `simple-pm-bus` platform driver. On a
transparent bus both callbacks return immediately. Check that the first
compatible string describes a transparent bus and that the driver has no
private data. Repeat the data check at dispatch. A managed bus could
otherwise change clocks while storage or USB was still in use.

Use the same private inputs and recovery image as for the interrupt test.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-callbacks.py "$linux"
python3 -IB tests/phosh-freezer-unit.py
python3 -IB tests/phosh-freezer-runner.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshCallbacksKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-callbacks "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-callbacks --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-callbacks.img"
```

After the temporary USB boot, verify the kernel identity and run once.
Keep the serial capture from the start of boot through the watchdog
reload so the replay can compare the USI registers at boot and resume.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --callbacks' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --callbacks "$capture"
```

Require six suspend calls and eight resume calls. The four buses, the PMU
and I²C must run once in each direction. Each USI instance must run once
on resume. Check that the USB port controller still responds over I²C
and that the USB connection survived before rebooting to B.

#### Callback results on December 31

The initial image stopped before masking interrupts when the UFS
handoff bus exposed a callback. It resumed all 709 devices. The revised
image checked all four transparent buses before entering the noirq phase.

Two fresh USB boots of the revised image each ran six suspend and
eight resume callbacks. Both USI controllers reported the same control
and option values at boot and resume. The serial capture and kernel
log agreed on both boots.

| Boot | Prepared / completed | Direct completions | Noirq entries / restored | IRQs masked / restored |
| --- | ---: | ---: | ---: | ---: |
| First | 708 / 708 | 283 | 425 / 425 | 14 / 14 |
| Repeat | 710 / 710 | 285 | 425 / 425 | 14 / 14 |

All seven SCSI units resumed each time. No UFS commands ran during
either freeze. The direct reads, post-thaw writes and watchdog reloads
passed. The USB port controller returned the same readings over I²C
before and after each cycle. USB stayed enumerated and each 1 MiB
round trip matched.

Phosh and the keyboard kept their original processes. A physical tap
after the first cycle produced a Goodix interrupt, contact and release.
The lock screen was visible and the lock timer continued advancing.
The repeat ran unattended. On both returns to B the disk unlocked
automatically, Wi-Fi passed DNS and HTTPS, and the slot records and 36
boot ranges matched. Both cycles reversed immediately. The
[timed callback test](#timer-wake-with-driver-callbacks) adds an idle
interval while the devices remain suspended.

### Timer delivery with device interrupts suspended

Use this temporary USB profile after the immediate noirq test passes.
It checks whether a kernel timer can run and release a waiting task
before Linux restores device interrupts. The CPU timer keeps running.
System sleep, driver noirq callbacks and Wi-Fi stay disabled.

Use the same private inputs, host tests and fresh USB connection as for
the [interrupt test](#suspending-device-interrupts). Leave both USB-Cereal
leads attached. Build and check the timer image separately.

```bash
set -euo pipefail
umask 077
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshIrqTimerKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-irq-timer "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-irq-timer --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-irq-timer.img"
```

After verifying the temporary boot, run once over the paired USB link.
Wait for the watchdog reload before checking the serial capture.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --irq-timer' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --irq-timer "$capture"
```

The PM core requires more than 750 ms left on its two-second deadline
before arming the timer. The test adds one tick to the 200 ms request
to account for a partly elapsed tick. The callback records boot time
and signals a completion. The waiter has a separate 500 ms timeout.
It synchronously drains the timer even on timeout, checks the suspended
IRQ count again, then lets Linux restore device interrupts.

Both times in the report start just before arming the timer.
`fired_us` measures callback delivery and `completed_us` includes
the waiter's return and timer cleanup. Require
`200000 <= fired_us <= completed_us < 500000`. The two suspended
IRQ counts must match the counts before entry and after resume.
Follow the same storage, USB, Phosh and slot B recovery checks as above.

#### Timer results on December 29

Two USB boots with the
[Linux timer changes](https://git.4ray.co/jean/linux-shiba/commit/af2ce284ff32e7e8ca6c6ef87b68cc9b5df1a51f)
delivered the callback and resumed the waiting task on the encrypted
Phosh root. Linux counted 14 device IRQs before suspension, at both
checks around the wait and after resume.

| Boot | Callback | Wait and cleanup | Prepared / completed | Direct / restored | Noirq / restored |
| --- | ---: | ---: | ---: | ---: | ---: |
| First | 204.105 ms | 204.113 ms | 709 / 709 | 284 / 284 | 425 / 425 |
| Repeat | 204.690 ms | 204.708 ms | 708 / 708 | 283 / 283 | 425 / 425 |

Both runs resumed seven SCSI units and recorded zero UFS commands
during the freeze. Direct reads verified the data written before and
after the test. The host kept its USB device number and interface index.
The 1 MiB USB SSH echoes matched. PID 1 reloaded the watchdog.
The Phosh lock timer advanced and the shell and keyboard kept their
processes. Both runs were unattended.

Both normal returns to B restored automatic unlock, Phosh, USB and
Wi-Fi. DNS and HTTPS passed over Wi-Fi. Both slot records and all
36 saved boot ranges matched.

This verifies timer delivery with device IRQs suspended. The test
uses a completion to release the waiting task. It leaves the kernel's
suspend-to-idle wait loop, driver noirq callbacks and sleep current
for separate tests.

### Timer wake from the suspend-to-idle loop

This USB profile calls Linux's `s2idle_begin()` and `s2idle_loop()`
after the IRQ timer control passes. It builds the existing loop and
`s2idle_wake()` from `kernel/power/suspend.c` with `CONFIG_SUSPEND`
off. The driver noirq callbacks stay disabled and the image checks
reject `pm_suspend` and `suspend_devices_and_enter`. The test leaves
UFS and USB powered with the encrypted Phosh root mounted. Wi-Fi
remains off.

Use the same private inputs, host checks, fresh USB connection and
recovery procedure as for the timer control. Keep the adapter and
both USB-Cereal leads connected. The idle-loop model exercises the
real loop and both callbacks with simulated timer delivery.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-idle-loop.py "$linux"
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshIdleLoopKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-idle-loop "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-idle-loop --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-idle-loop.img"
```

Verify the temporary boot and run once over the paired USB link. Wait
for the watchdog reload before checking the serial capture.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --idle-loop' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --idle-loop "$capture"
```

The primary timer requests a wake at 200 ms. Its callback records
whether Linux was in `S2IDLE_STATE_ENTER`, then calls
`pm_system_wakeup()`. A 420 ms backup also requests a wake and
counts as a failed run if it fires. Both timers use the same CPU
timer infrastructure. The independent CL0 watchdog remains active
in case the kernel stops servicing timers.

Linux drains both timers before restoring device interrupts. The
test balances its own wake requests, rejects any remaining wake
request or wake IRQ and requires the idle state to return to
`S2IDLE_STATE_NONE`. The serial report must show `entered=1`,
`fallback=0`, `200000 <= fired_us <= returned_us < 420000` and
the same suspended IRQ count as the preceding control. Both times
start just before arming the timers. The return time includes cleanup
of both timers.

This test checks the Linux idle state machine and its wake path.
The periodic tick remains enabled, all CPUs stay online and the
kernel uses ordinary CPU idle. These timings cannot establish
per-core idle residency or battery savings.

#### Idle loop results on December 29

Two fresh USB boots of the same image with the
[Linux idle-loop changes](https://git.4ray.co/jean/linux-shiba/commit/d19ad0cce74e9680d85707ec7a5a80956a985d8d)
passed on the installed encrypted Phosh root. In both runs the primary
callback observed `S2IDLE_STATE_ENTER`, the loop returned to
`S2IDLE_STATE_NONE` and the backup timer never fired.

| Boot | Control callback | Idle callback | Idle return including cleanup | Suspended IRQs | Restored IRQs |
| --- | ---: | ---: | ---: | ---: | ---: |
| First | 204.806 ms | 211.930 ms | 211.962 ms | 14 | 14 |
| Repeat | 207.399 ms | 207.974 ms | 208.006 ms | 14 | 14 |

The control and idle waits each use their own start time. Both boots
completed all 710 prepared entries, including 285 direct completions,
and restored all 425 noirq entries. The kernel resumed all seven SCSI
units and recorded zero UFS commands while frozen. Both direct reads
and the post-thaw write passed. The watchdog reloaded after thaw.

Phosh stayed locked with the same shell and keyboard processes. The
host kept the same USB device number and network interface index, and
the 1 MiB SSH transfers matched on both sides of each test.

Both normal restarts from slot B restored automatic unlock, Phosh,
wvkbd and Wi-Fi. DNS and HTTPS passed over Wi-Fi. Both slot records
and all 36 saved boot ranges matched after each return.

### Timer wake with driver callbacks

This wired test combines the preceding timer wake with the
[eight platform devices](#driver-callbacks-with-interrupts-suspended).
Use a fresh USB boot and keep the cable connected. Leave Phosh
locked. Wi-Fi stays off, and storage and USB stay powered.

Before each wait, Linux checks that all six expected suspend calls
succeeded, no resume method has run and no driver reported an error.
First a 200 ms timer wakes the waiting task. Then a second 200 ms
timer wakes the suspend-to-idle loop. An incomplete callback set or
a failed timer control stops the test and starts device resume.
The profile excludes Power wake and leaves system suspend disabled.

Use the same private inputs and recovery image as for the idle-loop test.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-callbacks.py "$linux"
python3 -IB tests/phosh-idle-loop.py "$linux"
python3 -IB tests/phosh-freezer-unit.py
python3 -IB tests/phosh-freezer-runner.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshCallbacksIdleKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-callbacks-idle "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-callbacks-idle --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-callbacks-idle.img"
```

Verify the temporary kernel and run the test once. Capture serial
output from boot through the watchdog reload.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'bash -s -- --callbacks-idle' < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --callbacks-idle "$capture"
```

Require the same suspended IRQ count across both waits. The primary
timer must observe idle entry, and the loop must return before the
420 ms fallback. Check that all eight resume methods succeeded and
both USI controllers retained their original register values.

#### Timed callback results on December 31

Two fresh USB boots of the same image entered the suspend-to-idle
loop. The primary timer woke the loop both times. Neither backup
timer fired. The control and idle intervals have separate start times.

| Boot | Control timer | Idle timer | Idle return including cleanup | IRQs masked / restored |
| --- | ---: | ---: | ---: | ---: |
| First | 206.381 ms | 207.961 ms | 207.997 ms | 14 / 14 |
| Repeat | 206.008 ms | 207.969 ms | 207.981 ms | 14 / 14 |

Both runs completed all 710 prepared devices, including 285 direct
completions. All 425 noirq entries returned, with six suspend and
eight resume calls. Both USI controllers retained their settings.
All seven SCSI units resumed. No UFS commands ran while frozen. The
direct reads, post-thaw writes and watchdog reloads passed.

The shell and keyboard kept their original processes and Phosh
stayed locked. The USB device and host network interface stayed
enumerated. The 1 MiB transfers matched before and after each run,
and the port controller returned unchanged readings over I²C.
Both tests ran unattended with Wi-Fi off. Both normal restarts from
B restored automatic unlock, Phosh, wvkbd and Wi-Fi. DNS and HTTPS
passed over Wi-Fi. Both slot records and all 36 boot ranges matched.
The tests measured Linux timer and wake behavior. Battery current and
firmware sleep remain untested on this profile.

### Power wake from the suspend-to-idle loop

This temporary USB profile lets Linux arm the Power key during the
device IRQ test. The live GPIO controller routes the interrupt through
`gpa4` line 0. The Linux IRQ core tracks the wake request and handles
the first edge. The kernel checks the controller, pin, trigger type
and sole gpio-keys action before accepting the line. It leaves the
firmware wake masks alone.

Keep the previous [idle-loop prerequisites](#timer-wake-from-the-suspend-to-idle-loop)
including the verified return image, private files, powered storage,
fresh USB link and disabled Wi-Fi. Use Linux sources containing this
profile for the host tests.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-power-irq.py "$linux"
python3 -IB tests/phosh-idle-loop.py --power-wake "$linux"
python3 -IB tests/wlan-ufs-freezer.py "$linux"
python3 -IB tests/phosh-freezer-unit.py
python3 -IB tests/phosh-freezer-runner.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshPowerWakeKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-power-wake "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-power-wake --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-power-wake.img"
```

Run once per verified USB boot. Keep both USB-Cereal leads connected
and Phosh locked. First let the seven-second fallback timer run without
touching the phone. Return to slot B and check the installed system
before repeating with Power on a fresh boot of the same test image.

Before starting either test, lock Phosh using the screen or the
`saver Lock` command above. Check that `saver GetActiveTime` reports
a positive duration. Leave the session locked throughout.

For a user-paced start, wait up to ten minutes for a Volume Up press
and release before launching the physical test. During this wait the
system stays awake, and the display can blank normally. Stop if the
reader exits with an error.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=Power-start timeout 600 perl - --volume-up-only' \
  < tools/shiba-side-keys.pl
```

After the Volume Up release, start the Power reader in parallel with
the physical test. It checks the press and release in evdev. Use the
kernel trace to identify what woke the system.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=Power-evdev timeout 100 perl - --power-only' \
  < tools/shiba-side-keys.pl
```

Use this command on both boots.

```bash
"${phone[@]}" 'sh -s -- --stable' < tools/shiba-handheld-check.sh
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=Power-test bash -s -- --power-wake' \
  < tools/shiba-phosh-freezer.sh
```

The runner uses the compositor's display power setting to light the
screen. It checks that the lock timer continues to advance and waits
for the watchdog counter to rise. Requesting the lock again can blank
the screen prematurely. On the physical run,
wait for the screen to go dark, count three seconds, then press Power
for half a second and release it once.
The two 200 ms controls run before the Power wait. Allow time for
the six-second storage observation after resume and for PID 1 to
reload the watchdog. Verify each complete serial capture separately.

```bash
python3 -IB tests/phosh-freezer.py --power-timeout "$timer_capture"
python3 -IB tests/phosh-freezer.py --power-wake "$power_capture"
```

Power has its own wake reference. The other 13 device interrupts must
remain suspended through all three waits. Check the reported Power IRQ
against the live `gpio-keys: KEY_POWER` line on each boot. A physical
wake requires that IRQ to arrive in `S2IDLE_STATE_ENTER`, with no
timer wake and a return between 250 ms and seven seconds. The timer
control requires the fallback alone to wake the entered loop in
seven to 7.5 seconds. A simultaneous key and timeout fails both checks.

Only the measured Power wait is excluded from the two-second device
deadline. The kernel rejects waits of 7.5 seconds or longer, drains
the timer and checks for leftover wake requests. The 60-second
watchdog continues running. The serial checker requires the entire
freezer interval to fit within 15 seconds. The normal storage kernel
keeps the original button and sleep policy.

#### Power wake results on December 30

The same USB image with the
[Linux Power wake changes](https://git.4ray.co/jean/linux-shiba/commit/60eaddfb1b2b18df8c1eb84f3db4c74d5e4b7961)
ran two timer controls and one physical wake on separate boots.
The Power IRQ was 94 on all three. Each callback or interrupt observed
the idle loop in `S2IDLE_STATE_ENTER`. The wait times include timer
cleanup. The watchdog interval also covers the two 200 ms controls,
device PM and the six-second storage check.

| Wake source | Power wait | Power IRQ count change | Watchdog interval |
| --- | ---: | ---: | ---: |
| Fallback | 7.048 s | 0 | 13.914 s |
| Fallback after a missed press | 7.220 s | 0 | 14.105 s |
| Physical Power | 4.105 s | 2 | 10.968 s |

Power woke the loop before the fallback timer fired. Evdev delivered a
press and release. The operator saw the lock screen return. The Phosh
lock duration kept advancing, and the same shell and keyboard processes
survived. Each run restored the other 13 interrupts and all 425 noirq
entries. All seven SCSI units resumed, the frozen UFS command count
stayed at zero and the data checks passed. The USB device number and
interface index stayed the same.

Two other attempts are excluded. In the first, PID 1 reloaded the
watchdog during thaw, before the final countdown sample. The runner
now waits for a counter increase before triggering the freeze. On
another attempt, a lock request blanked the display early. The press
arrived before the freezer started. The physical run moved the lock
request ahead of the Volume Up signal and tracked the lock duration.

Each normal restart from slot B restored automatic unlock, Phosh,
wvkbd and Wi-Fi. The USB echo and Wi-Fi DNS and HTTPS checks passed.
Both slot records and all 36 saved boot ranges matched after every
return. The test measured wake behavior with the periodic tick enabled.
Sleep current and CPU idle residency remain unmeasured.

### Three suspend-to-idle cycles on one Phosh boot

Use this USB test to check whether Linux can repeat the
[Power wake test](#power-wake-from-the-suspend-to-idle-loop) without
restarting the driver or the desktop. Leave the buttons alone so the
seven-second timer wakes Linux each time. Keep the same prerequisites
and recovery image. The radio stays off. UFS and USB stay powered.

```bash
set -euo pipefail
umask 077
python3 -IB tests/phosh-freezer-host.py "$linux"
python3 -IB tests/phosh-freezer-unit.py
python3 -IB tests/phosh-freezer-runner.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshIdleCyclesKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-idle-cycles "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-idle-cycles --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-idle-cycles.img"
```

Start serial capture before the temporary boot. Check the running
image, USB link and encrypted root as above, then lock Phosh. Allow
several minutes for the three cycles, including the wait for a new
PID 1 watchdog reload before each freeze. Run the script once.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=Idle-cycles bash -s -- --idle-cycles' \
  < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --idle-cycles "$capture"
```

The kernel accepts `freeze-1`, `freeze-2` and `freeze-3` in that order.
An error during a freeze consumes the remaining attempts for this
boot, even if the driver is rebound. The runner also stops if a
recovery check fails. It checks the original shell and keyboard
processes, lock duration, Power interrupt count, USB state, storage
and watchdog. Each cycle writes fresh test data to the encrypted root
and verifies it with direct reads before and after the freeze.

Check all three reports in `cycles`. The SCSI count must advance
between freezes while all four UFS command counts stay unchanged
inside each freeze. Verify the same USB interface and device number,
then restart normally from B and repeat the storage and network
checks. Replay the complete serial capture after the restart.

#### Repeated wake results on December 30

Two boots of the same USB image with the
[three-cycle kernel change](https://git.4ray.co/jean/linux-shiba/commit/419b4da179a1e365eb07351bd983a927ef651c15)
completed all six cycles on the encrypted root. The primary idle timer
returned in about 208 ms each time. Power was armed on IRQ 94 and
its counter stayed unchanged. The longer waits ended on the fallback
timer. The watchdog interval includes both short controls, the longer
wait, device callbacks and the six-second storage check.

| USB boot | Cycle | Fallback wait | Watchdog interval |
| --- | ---: | ---: | ---: |
| First | 1 | 7.092 s | 13.975 s |
| First | 2 | 7.132 s | 14.023 s |
| First | 3 | 7.260 s | 14.129 s |
| Repeat | 1 | 7.008 s | 13.880 s |
| Repeat | 2 | 7.136 s | 14.011 s |
| Repeat | 3 | 7.144 s | 14.005 s |

Each cycle ran 393 suspend and 393 resume callbacks, restored 425
noirq entries and re-enabled the other 13 device interrupts. The test
kept driver noirq callbacks disabled. All seven SCSI units resumed
and UFS issued zero commands during the frozen interval. Each watchdog
countdown went from 59 to 45 seconds before PID 1 reloaded it.

On each boot, Phosh stayed locked and the same shell and wvkbd
processes survived all three cycles. USB stayed enumerated and the
storage checks passed. Both normal restarts from B restored automatic
unlock and Wi-Fi. DNS and HTTPS over Wi-Fi worked, and both slot
records and all 36 boot ranges matched. This test used the periodic
tick and did not measure battery drain or exercise Wi-Fi during suspend.

### Enumerating Wi-Fi PCIe after the third wake

Use this temporary USB profile to test the Wi-Fi PCIe host on the
encrypted Phosh root. Follow the [three-cycle procedure](#three-suspend-to-idle-cycles-on-one-phosh-boot)
with the same paired phone and verified recovery image. The test
masks Wi-Fi startup, blocks the BCM4398 client from claiming the
endpoint and needs no network credentials or firmware transfer.

```bash
set -euo pipefail
umask 077
python3 -IB tests/wlan-transport.py "$linux"
python3 -IB tests/wlan-client.py "$linux"
python3 -IB tests/phosh-freezer-host.py "$linux"
python3 -IB tests/phosh-freezer-unit.py
python3 -IB tests/phosh-freezer-runner.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshThawPcieKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-thaw-pcie "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-thaw-pcie --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-thaw-pcie.img"
```

Record serial from before boot. Verify the running image, check the
USB connection and lock Phosh. Leave the buttons alone throughout.
Only the host binding that completed the third thaw can start the
link. A failed freeze, rebind or consumed start leaves it unavailable.
The runner checks for a new watchdog reload and verifies the desktop
and storage again before requesting that single start.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=Thaw-PCIe bash -s -- --thaw-pcie' \
  < tools/shiba-phosh-freezer.sh
python3 -IB tests/phosh-freezer.py --thaw-pcie "$capture"
```

The expected PCI devices are the Samsung bridge and Broadcom
endpoint. Both must be unbound with memory access enabled and bus
mastering disabled. The MSI receiver must be masked with no mapped
vector. On stop, the kernel checks the restored interrupt controller,
released resources and isolated PHY with PMU bit 10 retained.
The runner checks for an empty PCI bus, no MSI handler, no new kernel
taint and successful direct reads and writes. Return to B and verify
USB, storage, Phosh and normal Wi-Fi as in the three-cycle test.

#### PCIe results on December 30

Two boots of the same USB image with the
[Linux host change](https://git.4ray.co/jean/linux-shiba/commit/95e75639eedd68e8b738ac20d7c2b3bb1f1fda16)
each completed three timer wakes before the first PCIe start.
Power stayed armed on IRQ 94 without a press. Each wake restored
13 device interrupts and 425 noirq entries. All seven SCSI units
resumed, and no UFS commands occurred while frozen.

| USB boot | Cycle | Fallback wait | Watchdog interval |
| --- | ---: | ---: | ---: |
| First | 1 | 7.140 s | 14.017 s |
| First | 2 | 7.112 s | 13.985 s |
| First | 3 | 7.196 s | 14.081 s |
| Repeat | 1 | 7.068 s | 13.947 s |
| Repeat | 2 | 7.160 s | 14.046 s |
| Repeat | 3 | 7.088 s | 13.971 s |

On both boots the Samsung bridge (`144d:a5a5`) and BCM4398
(`14e4:4444`, revision 3) reported PCI command `0x0002`. The
chip ID was `0x60034398`. The receiver on hardware IRQ 471 stayed
masked with zero mapped vectors. After teardown Linux reported an
empty PCI bus and no receiver handler. The storage checks passed,
USB stayed enumerated and Phosh stayed locked with the same shell
and wvkbd processes.

Both normal restarts from slot B restored automatic unlock, Phosh
and Wi-Fi. DNS and HTTPS over Wi-Fi passed and all 36 boot ranges
matched. The temporary kernel verified cold enumeration after wake.
It did not load radio firmware, associate with a network or suspend
a connected station.

### Starting Wi-Fi after three Phosh wakes

This USB test gives the BCM4398 driver one chance to start after
three timer wakes. The radio stays off throughout the idle cycles.
Use the [PCIe test](#enumerating-wi-fi-pcie-after-the-third-wake)
setup, including the paired recovery image and serial recording.
Also prepare the [workstation profile and private inputs](wlan-profile.md)
and a local iperf3 server on the Wi-Fi subnet. The commands below
assume a US test location. Keep the private inputs outside Git and
the Nix store.

For the host regression test, set `BCM4398_SOURCE` to the unpacked
public driver archive pinned in `pkgs/bcm4398/source.nix`. The test
uses synthetic firmware sizes and compiles both versions of the
driver's file checks with a model of the kernel firmware cache.

```bash
set -euo pipefail
umask 077
python3 -IB tests/wlan-activation.py
python3 -IB tests/phosh-wifi-firmware.py "$BCM4398_SOURCE"
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshThawWifiKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-thaw-wifi "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-thaw-wifi --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-thaw-wifi.img"
```

After the temporary boot, verify the running kernel and masked Wi-Fi
boot service. Lock Phosh and keep the cable connected. The runner
checks the watchdog, storage and locked desktop before creating a
private directory in `/run`. Only `thaw-start` consumes it. That
command uses the existing host binding and stages the firmware in RAM.
The workstation supplies the saved profile separately at `online`.
The installed profile stays unchanged.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=Thaw-WiFi bash -s -- --thaw-wifi' \
  < tools/shiba-phosh-freezer.sh

thaw_station() {
  python3 -IB tools/shiba-wifi.py run "$@" --kernel "$kernel" --tools "$tools"
}
thaw_station thaw-start --country US --firmware "$private/firmware" --regdb "$regdb"
thaw_station online
printf '%s\n' "$peer" | thaw_station traffic
thaw_station reconnect
printf '%s\n' "$peer" | thaw_station traffic
thaw_station stop
thaw_station thaw-stop
python3 -IB tests/phosh-freezer.py --thaw-wifi "$capture"
```

Check both traffic reports separately from the serial replay. Serial
checks firmware startup and country verification before link teardown.
A clean stop requires MSI activity, DMA shutdown and release of the
PCIe resources. A failed DMA drain leaves the host quarantined. Use a
normal reboot to recover before trying another cycle.

#### Why the first probe failed

The first test reached PCI enumeration after all three wakes. Linux
then reported `Resources present before probing` and rejected the
driver with `-EBUSY`. With `CONFIG_FW_CACHE=y`, a direct firmware
request can register a managed filename on the requesting device.
Releasing the file leaves that name in place. Validating the five
files against the unbound endpoint therefore left resources on it
before the driver core reached the probe.

The [host change](https://git.4ray.co/jean/linux-shiba/commit/8a73938d33091c465976c03b839c95f459c25d90)
permits one client after the third wake. The companion BCM4398
patch passes `NULL` as the device only when checking file availability
and size before probe. Runtime loads still use the bound endpoint.
The retry kept the same kernel configuration, firmware cache and
driver-core resource check.

#### Pixel 8 results

Two boots of the corrected image each completed three timed idle
cycles with the radio off. The timer returned in 7.012–7.188 seconds.
All 13 masked interrupts were restored each time. No UFS commands
ran while frozen. The same locked Phosh session and wvkbd processes
survived each set of wakes and the subsequent radio test.

Each transfer lasted four seconds per direction with iperf3 bound
to `wlan0`. Rates are in Mbit/s from the Pixel's perspective.

| Boot and connection | Send | Receive |
| --- | ---: | ---: |
| Installed B before testing | 528.4 | 916.5 |
| First USB boot after wake | 449.0 | 437.7 |
| First USB boot after reconnect | 440.6 | 438.7 |
| Repeat USB boot after wake | 453.1 | 442.4 |
| Repeat USB boot after reconnect | 410.2 | 409.9 |
| Installed B after testing | 528.2 | 913.7 |

The four post-wake checks passed DNS and HTTPS over Wi-Fi. Interface
error and drop counters stayed at zero. Receive throughput was lower
than in both installed controls. These short samples cannot
isolate the effect of the idle cycles from other differences between
boots or radio conditions.

Both trials stopped the station, drained DMA and released the MSI
receiver and PCIe host. A subsequent 256 KiB write, fsync and direct
readback matched on both boots. USB stayed enumerated. This tests
a cold radio start after wake. Suspending with a connected station
and measuring power consumption remain separate tests.

Both returns to slot B restored automatic unlock, Phosh and Wi-Fi.
The installed profile, slot flags and all 36 boot ranges matched
the pre-test checks.

### Restarting a connected station around Phosh idle

The Wi-Fi resume trial starts the station before the first sleep.
It disconnects, stops the driver and powers down the link, runs three
timer cycles with the radio off, then trains the same PCIe host again.
The workstation coordinates the steps over USB with Phosh locked.
Use the [post-wake Wi-Fi setup](#starting-wi-fi-after-three-phosh-wakes),
including the saved workstation profile, local iperf3 peer, USB checks,
serial capture and recovery image. Keep the Pixel connected throughout.

```bash
set -euo pipefail
umask 077
python3 -IB tests/wlan-awake.py
python3 -IB tests/wlan-client.py "$linux"
python3 -IB tests/phosh-freezer-host.py "$linux"
python3 -IB tests/phosh-freezer-runner.py
python3 -IB tests/phosh-freezer-unit.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshWifiResumeKernel")
rd=$(nix build --impure --no-link --print-out-paths --expr "$profile.stableRootRamdisk")
python3 -IB tests/handheld-image.py --phosh-wifi-resume "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-wifi-resume --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-wifi-resume.img"
```

Boot the temporary image over USB. Verify the kernel and USB peer,
the masked station boot service, the empty PCI bus and the locked
Phosh session. The following commands assume a US test location.
Supply `peer` as the local iperf3 server's IPv4 address. Stop on the
first failed check and return to the installed system before retrying.

```bash
resume_station() {
  python3 -IB tools/shiba-wifi.py run "$@" --kernel "$kernel" --tools "$tools"
}
start_radio() {
  resume_station awake-start --round "$1" --country US \
    --firmware "$private/firmware" --regdb "$regdb"
  resume_station online
}
check_radio() {
  "${phone[@]}" 'resolvectl query --interface=wlan0 github.com >/dev/null &&
    curl --interface wlan0 --connect-timeout 8 --max-time 15 -fsSI https://github.com >/dev/null'
  printf '%s\n' "$peer" | resume_station traffic
}
stop_radio() {
  resume_station stop
  resume_station awake-stop --round "$1"
}

start_radio 1
check_radio
stop_radio 1
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=WiFi-resume bash -s -- --wifi-resume' \
  < tools/shiba-phosh-freezer.sh
start_radio 2
check_radio
resume_station reconnect
check_radio
stop_radio 2
python3 -IB tests/phosh-freezer.py --wifi-resume "$capture"
```

The restartable driver reports packet ownership, DMA map and unmap
counts, driver release, interrupt teardown and host stop. Read
`ram_idle` only after stopping the host. It must report 1 before
the first freeze and after each thaw, then 2 after the final stop.
A failure leaves no path to a third radio start. The kernel blocks
restarts while the freezer has dropped the host mutex. The workstation
also waits for the final watchdog feed and storage checks before
sending firmware for the second start.

#### Connected station results

Two USB boots of the [restartable kernel](https://git.4ray.co/jean/linux-shiba/commit/49a10f6dc9ebf27d68d6f7f224b52c10198ddde1)
each completed three timer wakes. Linux returned in 7.016–7.244 seconds
and restored all 13 masked interrupts each time. No UFS commands ran
while frozen. Phosh stayed locked and the same Phosh and wvkbd
processes survived both radio starts on each boot.

Each row covers four seconds per direction over Wi-Fi. Rates are
in Mbit/s from the Pixel's perspective. DNS and HTTPS also passed
on each connection.

| USB boot | Connection | Send | Receive |
| --- | --- | ---: | ---: |
| First | Before sleep | 410.7 | 438.1 |
| First | After restart | 368.0 | 421.5 |
| First | After forced reconnect | 441.0 | 322.4 |
| Repeat | Before sleep | 397.0 | 412.8 |
| Repeat | After restart | 432.2 | 420.4 |
| Repeat | After forced reconnect | 378.8 | 439.2 |

No interface error or drop counter increased during a transfer.
Between the last two transfers on each boot, the transmit drop
counter rose by two packets on the first boot and one on the repeat.
On the repeat, samples immediately before and after the forced
reconnect placed the increase inside that interval.

All four radio stops balanced DMA maps and unmaps and released the
interrupt receiver and host. USB stayed enumerated. Both boots
passed a 256 KiB write, fsync and direct readback after the last
stop. The station disconnected before the first idle cycle and
rejoined after the third. This test does not measure battery drain
or preserve an association during sleep.

Both returns to installed B restored automatic unlock, Phosh and
Wi-Fi. All 36 boot ranges matched. The same traffic check on B
measured 659.0 Mbit/s send and 866.9 receive after the first run,
then 806.6 send and 886.9 receive after the repeat. The USB boots
already had lower throughput before the first sleep, so the gap
between builds cannot be attributed to suspend alone.

### Letting the Pixel restart Wi-Fi after Phosh idle

Use the [same temporary USB image and shell functions](#restarting-a-connected-station-around-phosh-idle).
Start with a fresh boot for each run. Keep Phosh locked and leave
both USB-Cereal leads attached. Check the boot, storage, USB and
desktop as above. On the workstation run the following timer control.

```bash
start_radio 1
check_radio
resume_station phosh-cycle --country US --firmware "$private/firmware" --regdb "$regdb"
check_radio
resume_station reconnect
check_radio
stop_radio 2
python3 -IB tests/phosh-freezer.py --wifi-resume "$capture"
```

The workstation starts one transient service on the Pixel. The
service reads and validates the firmware and test profile from stdin
before disconnecting. It holds the provisioning and station locks
through radio shutdown, three idle cycles and rejoin. The second start
requires the final storage and watchdog checks to pass. The worker
checks for a new interface index, a new station service invocation,
association and IPv4. The workstation waits for completion over USB.
There is no command to send at wake. The installed Wi-Fi service
remains masked on this temporary kernel and its credential stays
bound to the installed kernel.

For a physical wake, repeat on another fresh boot. Replace only the
`phosh-cycle` command with the following. Have someone watching the
phone and use Volume Up to start when ready.

```bash
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=WiFi-test timeout 600 perl - --volume-up-only' \
  < tools/shiba-side-keys.pl
"${phone[@]}" 'systemd-inhibit --what=handle-power-key --mode=block --who=shiba-keys --why=WiFi-test timeout 96 perl - --power-only' \
  < tools/shiba-side-keys.pl &
reader=$!
resume_station phosh-power-cycle --country US --firmware "$private/firmware" --regdb "$regdb"
wait "$reader"
```

After releasing Volume Up, wait for the lit lock screen to go dark.
Three seconds into the first dark interval, press Power for half a
second and release. Leave the next two wakes to the timer. Verify
the evdev press and release. After the final radio stop, replace
the timer replay command with the physical check.

```bash
python3 -IB tests/phosh-freezer.py --wifi-resume-power "$capture"
```

The first wake must come from the Power IRQ while Linux is waiting
in suspend-to-idle. A late press after the seven-second fallback fails
this check. If a step fails, return to the installed system before
another attempt.

#### On-device restart results

The two runs used identical USB images and worker files. The timer
control woke in 7.052, 7.020 and 7.144 seconds. On the second boot
Power woke the first wait in 4.849 seconds. The kernel recorded the
Power IRQ in the idle loop with no fallback. The IRQ count rose by
two, evdev delivered the press and release and the lock screen
returned. The next two waits used the timer at 7.200 and 7.096 seconds.

Both times the Pixel restarted the radio and rejoined with a new
interface index and station service invocation. The installed profile
was unchanged. Each row shows four seconds of iperf3 per direction
from the Pixel in Mbit/s. DNS and HTTPS passed on each connection.

| First wake | Connection | Send | Receive |
| --- | --- | ---: | ---: |
| Timer | Before sleep | 415.7 | 421.5 |
| Timer | After restart | 415.7 | 414.8 |
| Timer | After forced reconnect | 404.5 | 438.0 |
| Power | Before sleep | 418.2 | 426.8 |
| Power | After restart | 440.5 | 434.4 |
| Power | After forced reconnect | 430.0 | 431.5 |

Each forced reconnect added one transmit drop. No transfer increased
the interface error or drop counters. All six wakes restored the 13
masked device interrupts. No UFS commands ran while frozen. The four
radio stops released the PCIe host and balanced DMA maps and unmaps.
Phosh stayed locked, the shell and keyboard kept their process IDs,
and USB and direct storage readback passed on both boots.

This is a powered test with a workstation providing inputs before
sleep. Wi-Fi remains off for all three cycles. The user can wake the
first cycle with Power, but the service waits for the remaining timer
cycles and watchdog checks before it rejoins. System suspend remains
disabled on the installed slot.

### Rejoining Wi-Fi after each Phosh wake

This USB trial tests three consecutive disconnect, sleep and rejoin
cycles on a single boot. Use the [station restart setup](#restarting-a-connected-station-around-phosh-idle)
and its shell functions. Build the following profile in place of the
two-start kernel. The test needs a local iperf3 peer, a private
workstation profile, USB networking and a continuous serial recording.

```bash
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshWifiCyclesKernel")
python3 -IB tests/handheld-image.py --phosh-wifi-cycles "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-wifi-cycles --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-wifi-cycles.img"
```

After booting the temporary image, verify the USB peer, masked boot
service, empty PCI bus and locked Phosh session as above. Keep both
USB-Cereal leads attached. Start with a timer control.

```bash
start_radio 1
check_radio
for i in 1 2 3; do
  resume_station phosh-rejoin --round "$i" --country US \
    --firmware "$private/firmware" --regdb "$regdb"
  check_radio
done
resume_station reconnect
check_radio
stop_radio 4
python3 -IB tests/phosh-freezer.py --wifi-cycles "$capture"
```

Each request runs a transient service on the phone. The service
stops the current station, checks the PCIe teardown, runs one idle
cycle and brings up a fresh interface. The kernel checks the stop
count before releasing the host mutex and again after reacquiring it.
A successful thaw permits one restart. Stop on a failure and return
to the installed kernel. The fourth radio stop exhausts this boot's
budget.

For the Power test, boot the same image again and use the Volume Up
and Power readers from the [on-device restart test](#letting-the-pixel-restart-wi-fi-after-phosh-idle).
Run `phosh-power-rejoin --round 1` with the same country and file
arguments in place of the first timer request. Check the Power reader
and traffic before running rounds 2 and 3 with `phosh-rejoin`. Finish
with the reconnect and fourth stop, then replay the new capture with
`--wifi-cycles-power`.

The worker reports milliseconds from the return of the freezer
sysfs write. `checks_ms` covers the remaining checks before radio
startup, `radio_ms` covers bringing up the radio and `join_ms`
includes association and IPv4. The kernel runs storage checks before
returning from the write. These timings exclude that work and the
time in the idle loop.

#### Per-wake results on the Pixel 8

Both boots used identical USB images, services and scripts. The table
shows elapsed seconds and four seconds of iperf3 in each direction
from the phone in Mbit/s. The service polls for readiness at one-second
intervals. The checks include direct storage readback, desktop checks
and waiting for the watchdog to reload.

| Boot | Wake | Idle wait | Checks | Radio | Join and IPv4 | Checks through IPv4 | Send | Receive |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Timer 1 | 7.048 | 1.85 | 2.94 | 11.51 | 16.30 | 419.7 | 429.0 |
| 1 | Timer 2 | 7.220 | 1.84 | 2.99 | 11.50 | 16.33 | 420.2 | 423.5 |
| 1 | Timer 3 | 7.208 | 1.83 | 2.95 | 12.57 | 17.35 | 381.7 | 414.1 |
| 2 | Power | 3.275 | 12.01 | 2.91 | 12.46 | 27.38 | 419.0 | 437.4 |
| 2 | Timer 2 | 7.128 | 1.76 | 2.94 | 11.48 | 16.18 | 396.2 | 434.3 |
| 2 | Timer 3 | 7.224 | 1.81 | 2.96 | 11.53 | 16.30 | 344.5 | 427.4 |

Power woke the idle loop before the fallback timer. The input reader
recorded a press and release, and the lock screen returned. The extra
time on that wake occurred mostly before radio startup. The checks
cover several operations, so the measurement cannot isolate which
one took longer.

Every wake restored all 13 masked device interrupts and brought up
a new interface and station service. All eight radio shutdowns
released the PCIe host and balanced the DMA map and unmap counts.
Storage issued no commands while frozen. Direct storage readback,
USB transfers and the installed profile checks passed. The Phosh
session stayed locked and the shell and keyboard kept their process IDs.

DNS, HTTPS and traffic passed before sleep, after each wake and after
a final forced reconnect on each boot. That forced reconnect added two
transmit drops on boot 1 and one on boot 2. None of the ten traffic
measurements increased errors or drops.

The radio loses its association on every stop. This powered test
keeps USB and storage available, skips driver noirq callbacks and
requires a workstation request before each sleep. It measures neither
battery use nor deep sleep. The installed slot still disables suspend.

### Running three Wi-Fi sleep cycles without SSH

Use the [per-wake USB image](#rejoining-wi-fi-after-each-phosh-wake)
and the same shell functions on a fresh boot. This variant hands the
three cycles to a single temporary systemd service on the phone. After
the initial USB setup, SSH can disconnect until the last rejoin. Keep
USB-Cereal attached for power, serial observation and recovery. The
installed station service stays masked for the trial.

Start with Phosh locked. Check the initial link, then arm the timer run.

```bash
start_radio 1
check_radio
resume_station phosh-standby --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

Wait for `armed` to be true and `power` to be false. The worker gives
the SSH command eight seconds to exit before proceeding. The phone
handles Wi-Fi shutdown, the idle wait, rejoin and network checks for
each round. It checks both station identity and interface index,
queries DNS and makes an HTTPS request on wlan0. A failed check stops
the run. A second launch on the same boot is refused.

Watch the private serial capture for three radio restarts after thaw.
Allow time for the last association, lease and connectivity checks,
then verify that `shiba-standby.service` is inactive. Read the report
before stopping the final radio.

```bash
"${phone[@]}" 'systemctl show -p ActiveState --value shiba-standby.service'
resume_station standby-result >"$capture.standby.json"
check_radio
resume_station reconnect
check_radio
stop_radio 4
python3 -IB tests/phosh-freezer.py --wifi-cycles \
  --standby-report "$capture.standby.json" "$capture"
```

For the physical test use `phosh-power-standby` on another fresh USB
boot. Once the response says `armed` and `power` are true, press and
release Volume Up within ten minutes. Wait for the lit lock screen
to go dark, count three seconds, then press Power for half a second
and release it. The worker checks both key sequences locally. Leave
the next two wakes to the timer. Replace `--wifi-cycles` with
`--wifi-cycles-power` for replay and keep `--standby-report`.
Return to the installed kernel after either trial, including on failure.

The relay supplies one copy of the private firmware and test profile
through a FIFO in a root-only tmpfs directory. The service closes the
FIFO before reporting readiness and holds both station locks across
all three cycles. It uses the same temporary firmware staging as the
single-round test. The public scripts, mode and aggregate results
remain in RAM until reboot. No new credential is provisioned.

The first six fields in each result are consecutive intervals in
milliseconds starting at the freezer sysfs return. Add these six to
obtain the time to network readiness. Station checks poll at one-second
intervals, so association and IPv4 times are estimates.

| Field | Measurement |
| --- | --- |
| `verify_ms` | Display, storage and session checks |
| `reload_ms` | Time blocked in the runner before handing control back to the service |
| `guard_ms` | Final checks and any further wait before starting the radio |
| `radio_ms` | PCIe restart and radio activation |
| `associate_ms` | Station launch through observed association |
| `ipv4_ms` | Remaining time to observe the address and routing |
| `feed_ms` | Elapsed since sysfs return when the watchdog reload was observed |
| `headroom_s` | Watchdog seconds remaining just before radio startup |

The last two fields are separate observations. A watchdog reload
can overlap the other work. Use the worker, runner and report reader
from the same revision. The reader refuses older six-field results.

#### Checking the watchdog during Wi-Fi recovery

The detached service requests `--observe-reload` on numbered wake
tests only. The runner first verifies the storage, display, session
and wake source. When a reload is still pending, early radio startup
requires at least 42 seconds left on the 60-second watchdog. The
worker samples the counter again before starting the radio. If the
margin has shrunk it waits for proof first. While proof is pending
the radio command has 12 seconds to finish before TERM, followed by
an eight-second cleanup allowance.

The observer reads the active watchdog every quarter second. It
requires the remaining time to exceed the reading taken on return
from the freezer. The 36-second window starts after the initial
verification and includes any time spent starting Wi-Fi. The worker
requires at least 35 seconds remaining before station launch. It
waits for the observed reload before network probes, another sleep or
a success report. PID 1 retains sole responsibility for feeding the
watchdog. The single-round commands still wait for the reload in
the shell before radio startup.

Replay without a standby report still requires a fresh PID 1 feed
before every PCIe restart. With the report, replay checks the launch
margin and the first observation of a higher counter against the
serial trace for each wake. The trace must contain a PID 1 feed
before that observation. The comparison allows 50 ms for scheduling
and the 10 ms resolution of the phone's uptime readings. When another
cycle follows, replay also checks that the reported time to IPv4 fits
between the post-thaw sample and the next pre-freeze sample.

#### Watching the watchdog during Wi-Fi startup

Three USB boots ran the same image and worker with SSH disconnected.
Power woke the first cycle after 5.211 seconds on boot 2 and 2.985
seconds on boot 3. Both returned to the lock screen before the next
two timer tests. All seven timer wakes took 7.05 to 7.26 seconds.

Times below are in seconds. Start, IPv4 ready and feed observed are
relative to the return from the freezer sysfs write. They exclude the
idle wait and the kernel's six-second storage check. The watchdog
column gives the seconds left when the worker requested radio startup.

| Boot | Wake | Watchdog | Start | Radio duration | Association duration | IPv4 duration | IPv4 ready | Feed observed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Timer 1 | 59 | 1.85 | 2.94 | 6.28 | 5.23 | 16.30 | 1.47 |
| 1 | Timer 2 | 59 | 1.82 | 2.98 | 6.30 | 5.27 | 16.37 | 1.46 |
| 1 | Timer 3 | 59 | 1.79 | 2.91 | 6.28 | 5.21 | 16.19 | 1.43 |
| 2 | Power | 45 | 1.85 | 2.98 | 6.24 | 5.25 | 16.32 | 3.39 |
| 2 | Timer 2 | 59 | 1.81 | 2.95 | 6.25 | 5.25 | 16.26 | 1.43 |
| 2 | Timer 3 | 59 | 1.84 | 2.99 | 6.23 | 5.28 | 16.34 | 1.46 |
| 3 | Power | 48 | 1.86 | 2.93 | 6.26 | 5.23 | 16.28 | 5.70 |
| 3 | Timer 2 | 59 | 1.85 | 2.99 | 6.27 | 5.24 | 16.35 | 1.49 |
| 3 | Timer 3 | 59 | 1.79 | 2.97 | 6.28 | 5.22 | 16.26 | 1.45 |

On the two Power wakes, Wi-Fi startup overlapped the feed check by
1.54 and 3.84 seconds. Serial recorded PID 1 feeding the watchdog
3.17 and 5.59 seconds after the first post-thaw sample. The worker
observed the higher counter during radio startup on boot 2 and during
association on boot 3. Swapping the two reports failed replay.
The phase of PID 1's timer varies, so these tests do not establish
a fixed improvement over the earlier blocking worker.

The phone verified DNS and HTTPS on every wake. After the third
wake, iperf3 measured 390–426 Mbit/s sending and 409–437 Mbit/s
receiving across the three boots. Each forced reconnect added one
transmit drop. The transfers themselves added no errors or drops.
All nine wakes restored 13 masked interrupts and issued zero UFS
commands while frozen. Direct storage readback and USB transfers
passed. Phosh stayed locked with the same shell and keyboard processes.

#### Earlier results with SSH closed and a blocking reload check

The paired workstation armed each run once, closed SSH and monitored
the serial output. Both USB boots used identical images and scripts.
Each row shows seconds from the same clock. The totals start after
the kernel has returned control to the worker. They exclude sleep
time and the kernel's own storage checks.

| Boot | Wake | Verify | Wait for reload | Final checks | Radio | Association | IPv4 | Total |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Timer 1 | 1.48 | 0.00 | 0.34 | 2.95 | 6.28 | 5.25 | 16.30 |
| 1 | Timer 2 | 1.46 | 0.00 | 0.36 | 2.94 | 6.27 | 5.27 | 16.30 |
| 1 | Timer 3 | 1.46 | 0.00 | 0.35 | 2.94 | 6.28 | 5.26 | 16.29 |
| 2 | Power | 1.51 | 19.19 | 0.38 | 2.93 | 6.21 | 5.25 | 35.47 |
| 2 | Timer 2 | 1.44 | 0.00 | 0.35 | 2.95 | 6.30 | 5.27 | 16.31 |
| 2 | Timer 3 | 1.46 | 0.00 | 0.40 | 2.92 | 6.24 | 5.25 | 16.27 |

On boot 2, Power woke the first idle wait after 2.982 seconds. The
fallback did not fire. The lock screen returned and the worker
recorded both button presses and releases. The extra delay before
Wi-Fi startup came from waiting for PID 1 to feed the watchdog.
This is a test requirement. The radio took 2.93 seconds to start.

The Pixel verified DNS and HTTPS after each wake. After the third
rejoin the workstation measured 409.6/447.1 Mbit/s on boot 1 and
402.0/442.1 Mbit/s on boot 2, sending and receiving respectively.
Each forced reconnect added one transmit drop. No iperf3 measurement
added errors or drops. Both captures showed all 13 masked interrupts
restored on each wake, zero storage commands while frozen and four
complete radio shutdowns. Phosh stayed locked and wvkbd kept running.
This test still requires initial USB setup and leaves suspend disabled
on the installed system.

### Rejoining Wi-Fi after driver noirq callbacks

This temporary USB kernel combines the [driver callback checks](#timer-wake-with-driver-callbacks)
with the [three-cycle Wi-Fi test](#running-three-wi-fi-sleep-cycles-without-ssh).
The Pixel stops Wi-Fi and releases the PCIe host before each freeze.
USB and storage stay powered. Keep the phone connected. Use a fresh
USB boot for each run. Leave the buttons alone for the timer control.

Use the [station restart setup](#restarting-a-connected-station-around-phosh-idle)
with the local traffic peer, private inputs and recovery image. Build
the callback variant and check it against its own kernel configuration.

```bash
python3 -IB tests/phosh-callbacks.py "$linux"
python3 -IB tests/phosh-freezer-unit.py
python3 -IB tests/phosh-freezer-runner.py
python3 -IB tests/wlan-standby.py
python3 -IB tests/wlan-freezer-relay.py
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshWifiCallbacksKernel")
python3 -IB tests/handheld-image.py --phosh-wifi-callbacks "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-wifi-callbacks --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-wifi-callbacks.img"
```

Start the private serial capture before booting over USB. Verify
the temporary kernel, masked Wi-Fi startup service, locked desktop
and idle radio. For a handset in the US, start the timer test with
the same helper functions.

```bash
start_radio 1
check_radio
resume_station phosh-wifi-callbacks --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

Require `armed` to be true and `power` to be false. The worker runs on
the Pixel. Each cycle checks all six suspend callbacks before the
interrupt timer, the 200 ms suspend-to-idle interval and the longer
Power wake interval. The primary timer must wake the short interval.
In the timer control, the seven-second fallback must wake the longer
interval on all three cycles. The Power interrupt stays armed,
leaving 13 device interrupts to mask and restore.

Wait for three restarts in the serial capture and for the standby
service to finish. Check the result before the final radio shutdown.

```bash
resume_station standby-result >"$capture.standby.json"
check_radio
resume_station reconnect
check_radio
stop_radio 4
python3 -IB tests/phosh-freezer.py --wifi-callbacks \
  --standby-report "$capture.standby.json" "$capture"
```

Check all eight resume callbacks, both USI reports and interrupt
restoration in every cycle. Require four complete radio shutdowns
and a fresh network connection after each wake. Return to the
installed system and verify normal startup and Wi-Fi there as well.

#### Waking the first cycle with Power

Boot the same image again and repeat the startup checks. After
`start_radio 1` and `check_radio`, use this command in place of the
timer control.

```bash
resume_station phosh-wifi-callbacks-power --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

Once both `armed` and `power` are true, press and release Volume Up
within ten minutes. Wait for the lit lock screen to go dark, count
three seconds, hold Power for half a second and release it. Leave
the next two cycles to the timer. Follow the same result, traffic,
reconnect and shutdown steps. For the serial report use
`--wifi-callbacks-power` in place of `--wifi-callbacks` and keep
`--standby-report`.

Only the first cycle accepts `freeze-1-power`. It requires a Power
wake at least 250 ms into the longer wait and before seven seconds.
The fallback timer still brings Linux back if the press is missed.
On any wake source mismatch the kernel resumes the devices and
refuses to restart the radio. Return to the installed kernel even
if a check fails.

#### Wi-Fi rejoin with driver callbacks on December 31

Two fresh USB boots of the same image each completed three timer
wakes. Wi-Fi rejoined and passed DNS and HTTPS after every wake.
The idle column measures the longer wait with Power armed. The IPv4
column starts when the kernel returns control to userspace and
includes the storage and watchdog checks.

| Boot | Wake | Idle (s) | Radio startup (s) | Association (s) | Thaw to IPv4 (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 1 | 7.200 | 2.87 | 6.25 | 16.16 |
| 1 | 2 | 7.084 | 2.94 | 6.22 | 16.28 |
| 1 | 3 | 7.236 | 3.00 | 6.30 | 16.40 |
| 2 | 1 | 7.068 | 2.95 | 6.33 | 16.38 |
| 2 | 2 | 7.204 | 2.96 | 6.28 | 16.38 |
| 2 | 3 | 7.176 | 2.97 | 6.28 | 16.35 |

Each cycle completed 708 devices, restored all 425 noirq entries and
13 masked interrupts, and ran six suspend and eight resume callbacks.
Both USI controllers retained their settings. No UFS commands ran
while frozen. Phosh stayed locked. The shell and keyboard kept their
process IDs. Serial and kernel log reports matched on both boots.

After the third wake, the Pixel sent and received 423.4/440.3 Mbit/s
on the first boot and 417.3/411.4 Mbit/s on the second. A separate
forced reconnect added one transmit drop on the first boot and two
on the second. All six traffic measurements, including those after
the forced reconnects, left error and drop counters unchanged.

The radio shut down cleanly four times on each boot, with balanced
DMA counts and MSI restored. The test does not keep Wi-Fi associated
during sleep or measure battery current. General suspend stays
disabled on the installed kernel.

#### Power wake with driver callbacks and Wi-Fi

On December 31 the updated image passed the three-timer control,
then a Power wake and two timer wakes on a fresh USB boot. Volume Up
started the second run. The Power button woke the idle loop after
3.804 seconds and the lock screen returned. Linux counted one press
and release for each button. Both subsequent cycles waited for the
fallback timer.

| Boot | Cycle | Wake source | Idle (s) | Thaw to IPv4 (s) |
| --- | ---: | --- | ---: | ---: |
| Control | 1 | Timer | 7.116 | 16.28 |
| Control | 2 | Timer | 7.024 | 16.26 |
| Control | 3 | Timer | 7.228 | 16.47 |
| Power test | 1 | Power | 3.804 | 16.35 |
| Power test | 2 | Timer | 7.192 | 16.36 |
| Power test | 3 | Timer | 7.224 | 16.41 |

All six cycles passed DNS and HTTPS. Each ran six suspend and eight
resume callbacks, restored 425 noirq entries and unmasked all 13
device interrupts. Storage issued no commands while frozen. Phosh
stayed locked and both the shell and keyboard kept their process IDs.
The serial and kernel logs produced identical reports.

Keep the worker report for replay. After Power woke the Pixel, radio
startup began 1.88 seconds after thaw with 47 seconds left on the
watchdog. The worker observed the first reload at 4.92 seconds.
The report supplies the timing needed to verify that overlap against
the kernel samples. Replaying this capture alone fails the stricter
check that expects a reload before startup.

After the third wake the Pixel sent and received 403.7/437.0 Mbit/s
on the control boot and 419.1/417.8 Mbit/s on the Power test boot.
Each forced reconnect added one transmit drop. The following traffic
tests reached 414.7/409.7 and 406.8/403.4 Mbit/s respectively. Neither
the transfers before reconnect nor those after it added drops or
errors.

### Running thirty consecutive timer wakes

Use the [station restart setup](#restarting-a-connected-station-around-phosh-idle)
and the [detached procedure](#running-three-wi-fi-sleep-cycles-without-ssh)
with the separate endurance image. This test keeps USB and storage
powered. Use a continuous private UART capture, keep both leads attached
and leave the buttons alone. Allow at least half an hour. Leave the
installed boot image and station profile in place.

```bash
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshWifiEnduranceKernel")
python3 -IB tests/handheld-image.py --phosh-wifi-endurance "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-wifi-endurance --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-wifi-endurance.img"
```

Boot this image temporarily over USB. Verify the running kernel,
masked boot service, USB link and locked Phosh session before starting.
The Pixel bootloader appends `log_buf_len=1024K`. On the initial test
boot this overrode the image's 4 MiB request. The relay stopped before
activating Wi-Fi. The endurance kernel now sets `CONFIG_LOG_BUF_SHIFT=22`
to retain the whole sequence. Both the relay and serial replay check
that Linux actually allocated 4 MiB of log data.

The kernel accepts `freeze-1` through `freeze-30` in order. It checks
the matching radio stop before freezing and after thaw. A failed
freeze requires a fresh boot before retrying.

```bash
start_radio 1
check_radio
resume_station phosh-endurance --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

Expect `armed` to be true and `power` to be false. Disconnect SSH.
The worker starts eight seconds later. Each cycle includes a seven-second
timer wake, a storage check, Wi-Fi rejoin, DNS and HTTPS. The next
cycle requires a new interface and station service, a fresh watchdog
feed and successful checks. The service has a two-hour runtime limit.

Watch serial for 30 thaws and 31 activations including the initial
one. Wait for the final network checks and the service to exit before
reading the result. On any failure save the private log and return
to the installed system. Use a fresh boot for another attempt.

```bash
resume_station standby-result >"$capture.standby.json"
check_radio
resume_station reconnect
check_radio
stop_radio 31
python3 -IB tests/phosh-freezer.py --wifi-endurance \
  --standby-report "$capture.standby.json" "$capture"
```

Check the locked desktop, USB link and storage again, then reboot
normally. Replay the complete capture with the same report and verify
that the installed kernel and its station service came back.

#### Thirty wakes on a single USB boot

The Pixel completed all 30 timer wakes with SSH disconnected. Every
wake brought up a new Wi-Fi interface and station service, joined the
network, obtained IPv4 and passed DNS and HTTPS checks. Phosh stayed
locked with the same shell and wvkbd processes.

The table gives seconds across the 30 wakes. The timer interval
measures the kernel wait. The other intervals start when the freezer
write returns, after the kernel's six-second storage check. The worker
polls network readiness once per second.

| Interval | Minimum | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Timer wait | 7.02 | 7.13 | 7.26 | 7.26 |
| Watchdog feed observed | 1.45 | 1.48 | 1.51 | 1.52 |
| IPv4 ready | 16.28 | 16.58 | 16.80 | 17.43 |

Every radio start after thaw had 59 seconds left on the watchdog.
All 30 cycles restored the 13 masked interrupts. UFS issued no
commands while frozen, and direct storage readback passed. Serial
replay verified 31 radio shutdowns with balanced DMA mappings and
the MSI receiver restored each time.

| iperf3 check | Pixel sending (Mbit/s) | Pixel receiving (Mbit/s) |
| --- | ---: | ---: |
| Before the first freeze | 407.7 | 421.9 |
| After wake 30 | 404.7 | 431.1 |
| After forced reconnect | 417.9 | 431.8 |

The forced reconnect added one transmit drop. The transfers added
no errors or drops. A normal restart restored the installed kernel
on B, automatic unlock, Phosh and the Wi-Fi service. Replaying the
complete capture through reboot reproduced the same results. All 36
boot ranges matched the readings taken before the trial.

USB and storage stayed powered throughout the run. This test skips
driver noirq callbacks and does not measure battery drain. System
suspend remains disabled on B.

### Testing Wi-Fi recovery with USB unplugged

Use this separate temporary image on a charged Pixel with the
[station test setup](#restarting-a-connected-station-around-phosh-idle).
The installed kernel and the wired trials keep their existing USB
requirements. This test keeps the USB controller and storage powered
but requires the handset cable to be out for all three timer wakes.
Keep the phone off wireless power. The image checks for absence of
VBUS and does not include the fuel gauge.

```bash
kernel=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshWifiUnpluggedKernel")
python3 -IB tests/handheld-image.py --phosh-wifi-unplugged "$kernel" "$rd/initrd" \
  "$audit" "$SHIBA_LAYOUT" "$SHIBA_PUBLIC_KEY"
python3 -B tools/shiba-handheld.py --phosh-wifi-unplugged --defer-wifi \
  --kernel "$kernel" --ramdisk "$rd/initrd" --v4-audit "$audit" \
  --layout "$SHIBA_LAYOUT" --public-key "$SHIBA_PUBLIC_KEY" \
  --output "$private/phosh-wifi-unplugged.img"
```

Boot over USB with both USB-Cereal leads attached. Verify the kernel,
locked session, masked Wi-Fi boot unit and initial high-speed USB link.
The first unplug hands the Type-C port to Linux. Start from a fresh
boot with an armed controller and no previous detach.

```bash
start_radio 1
check_radio
resume_station phosh-unplugged --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

Wait for `armed` and `unplugged` to be true and `power` to be false.
This means the service is waiting, with a ten-minute limit. Remove
USB-Cereal from the handset and keep the host leads connected.
Leave the buttons and screen alone. Allow five minutes from unplug
before reconnecting to the same port in the same orientation.

To test the timeout instead, keep the cable attached throughout.
The worker holds the two station locks while waiting, so a concurrent
station command can fail even while DNS and HTTPS work over Wi-Fi.
After ten minutes expect an inactive service, stage `wait-unplug`,
zero completed cycles, `failed` true and no result or USB snapshot.
Confirm the original station and interface stayed up. Check traffic,
run `resume_station reconnect`, check traffic again and use
`stop_radio 1` before a normal restart. Use a fresh boot for the
unplugged test.

The worker waits for TCPM to take over and checks eight seconds of
stable readings before the first Wi-Fi stop. It requires open CC
pins, no cable power, no Type-C partner, an open data switch, an
unattached gadget and no USB network carrier. It checks for further
port events across the run. The kernel verifies that DWC3 is halted
with no pending events and that the sink policy is idle on both sides
of the interrupt test. A new cable event invalidates the measurement.

The MAX77759 reports `CC_STATUS=0x10` at the initial detach. After
TCPM takes over, the Pixel can report `0x30` with the same open pins.
Bit 5 indicates connection detection. The managed checks accept
both values only with `POWER_STATUS=0x08`. The live checks also
require the fixed sink setting `ROLE_CONTROL=0x0a`. The initial
handoff still requires `0x10`.

After reconnecting, check for a new USB device number and network
interface index. Verify the same SSH host key, boot ID and locked
desktop, a managing sink without errors and a successful USB echo.
Inspect the service before requesting results. Keep all files private.

```bash
"${phone[@]}" 'systemctl show -p ActiveState --value shiba-standby.service
  cat /run/shiba-standby/progress.json /run/shiba-standby/unplugged.json'
```

Expect an inactive service with stage `complete`, three completed
cycles and `failed` false. The relay requires that final progress
record before accepting the timing rows. The USB snapshot records
the last sample during settling. On a failed run the snapshot may
be absent. Save the diagnostics and reboot normally before attempting
another test.

UART stops recording while the adapter is out. Use the unfiltered
kernel ring from the same boot for replay. The compiled 4 MiB minimum
keeps the initial handoff and the final radio shutdown together.

```bash
umask 077
resume_station standby-result >"$capture.standby.json"
check_radio
resume_station reconnect
check_radio
stop_radio 4
"${phone[@]}" 'dmesg --kernel --notime --color=never' >"$capture.dmesg"
python3 -IB tests/phosh-freezer.py --wifi-unplugged \
  --standby-report "$capture.standby.json" "$capture.dmesg"
```

Verify storage readback, the same locked shell and keyboard, and
that PCIe has shut down. Restart normally and verify the installed
kernel, Wi-Fi service, USB and boot ranges.

#### USB timeout control on the Pixel

On December 31 the cable stayed attached for the full ten-minute
deadline. The worker exited in `wait-unplug` with zero completed
cycles and released both locks. The relay rejected the missing
report. The original Wi-Fi interface and service stayed up. DNS
and HTTPS worked during the wait. The station transferred 413.9 Mbps
out and 418.3 Mbps in after the timeout, then 425.0 and 417.7 Mbps after
a forced reconnect. Two receive drops accumulated between transfer
checks and one transmit drop during reassociation. Counters stayed
flat during each transfer. Phosh remained locked, direct storage
readback passed and the radio shut down cleanly. A normal reboot
restored the installed Wi-Fi service and all 36 boot ranges matched.

#### Three timer wakes on battery

The first unplug stopped at the first settling sample. TCPM had
taken over and the controller reported `0x30`. The old check expected
the initial `0x10` to persist. No radio stop or freeze occurred.
After separating the initial and managed checks, the Pixel reported
`0x30` again and passed all three cycles without cable power on
December 31. The handset service rejoined the network on a fresh
interface and verified IPv4, DNS and HTTPS after each wake.

| Wake | Timer return | Time from thaw to IPv4 |
| --- | ---: | ---: |
| 1 | 7.14 s | 16.36 s |
| 2 | 7.18 s | 16.35 s |
| 3 | 7.19 s | 16.46 s |

The kernel log showed a halted USB controller and an idle Type-C
sink around each interrupt test. All 13 masked IRQs were restored
each time, with zero UFS commands during the frozen intervals. The
same locked Phosh shell and keyboard survived. Reconnecting the
adapter restored high-speed USB on the same boot without a Type-C
error. The station transferred 382.8 Mbps out and 419.3 Mbps in,
then 412.8 and 406.8 Mbps after forced reassociation. One transmit
drop occurred during reassociation. No drop or error counters
increased during the transfers.

The test covers timer wake and network recovery with the cable
removed. The controllers kept power, driver noirq callbacks were
skipped and the test did not measure battery drain.

#### Driver callbacks with USB unplugged

Use this separate three-wake image to run the same battery test with
the [driver noirq callbacks](#driver-callbacks-with-interrupts-suspended).
Follow the [unplugged procedure](#testing-wi-fi-recovery-with-usb-unplugged)
above, using these names for the build, phone and log reader.

| Step | Setting |
| --- | --- |
| Kernel build expression | `$profile.stablePhoshWifiCallbacksUnpluggedKernel` |
| Image test and packer option | `--phosh-wifi-callbacks-unplugged` |
| Private output filename | `phosh-wifi-callbacks-unplugged.img` |
| Station action after the wired traffic check | `resume_station phosh-wifi-callbacks-unplugged --country US --firmware "$private/firmware" --regdb "$regdb"` |
| Log verification after radio shutdown | `python3 -IB tests/phosh-freezer.py --wifi-callbacks-unplugged --standby-report "$capture.standby.json" "$capture.dmesg"` |

Keep `--defer-wifi` on the packer. Wait for the worker to report
`armed` and `unplugged` before removing the cable. Leave the buttons
alone. The Power IRQ stays armed, but a button wake fails the timer
control. Use the separate procedure below to request a Power wake.

Each cycle must run six suspend and eight resume callbacks. The two
USI controllers must report their preserved settings while Linux is
holding the Type-C interrupt. The kernel stores these records in its
4 MiB log while serial is disconnected. Save the full kernel log on
the same boot after the fourth radio shutdown.

On December 31 the Pixel stayed unplugged for 415 seconds. That
interval included radio shutdowns, freezes, network checks and time
waiting for the cable. The table shows the longer timer wait in each
cycle and the time to IPv4 after the freezer returned to userspace.

| Wake | Timer return | Thaw to IPv4 |
| --- | ---: | ---: |
| 1 | 7.188 s | 16.29 s |
| 2 | 7.168 s | 16.38 s |
| 3 | 7.168 s | 16.41 s |

All three wakes passed DNS and HTTPS. Every cycle completed 710
devices, restored all 428 noirq entries and unmasked 13 interrupts.
The kernel recorded the six suspend and eight resume callbacks,
including both USI reports inside each Type-C interrupt hold.
UFS issued no commands while frozen. Phosh stayed locked with the
same shell and keyboard processes.

USB reconnected on the same boot with no Type-C errors. After the
third wake the Pixel sent and received 415.6/434.0 Mbit/s, then
445.0/442.0 Mbit/s after a forced Wi-Fi reconnect. The reconnect
added one transmit drop. The transfers added no drops or errors.
USB and storage remained powered. This run measured wake and network
recovery only. Battery current remains unmeasured for this profile.

#### Power wake with USB unplugged

Use a fresh USB boot of the same callback image. The relay checks
that the kernel supports `freeze-1-power` before accepting this action.
Older images with the same boot flags can still run the timer control.
Start the station and check traffic with USB attached as above.

```bash
resume_station phosh-wifi-callbacks-unplugged-power --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

1. Wait for `armed`, `unplugged` and `power` to be true. Remove the
   adapter from the phone within ten minutes. Keep it off wireless
   power and leave both host leads connected.
2. Allow at least 15 seconds for the USB port to settle. Press and
   release Volume Up once to start. The phone allows ten minutes
   for this press and checks for cable changes before stopping Wi-Fi.
3. Watch for the lit lock screen to go dark. Count three seconds
   from screen-off, hold Power for half a second and release it.
   Leave the other two cycles to the timer. A missed press wakes
   Linux on the seven-second fallback and ends the test.
4. Allow at least three minutes after the lock screen returns before
   reconnecting. Check the progress and USB reports, verify traffic
   and reconnect Wi-Fi, then stop the fourth radio as above.

Save the kernel log on the same boot. Verify it with the timing
report from `resume_station standby-result`.

```bash
python3 -IB tests/phosh-freezer.py --wifi-callbacks-unplugged-power \
  --standby-report "$capture.standby.json" "$capture.dmesg"
```

Replay requires the first wake to come from Power and the next two
from the timer. Check that Volume Up and Power each recorded exactly
one press and release. Verify the locked desktop, USB and storage
before restarting normally.

On December 31 the Pixel spent 330 seconds unplugged, including
setup and network checks. The lock screen returned after the Power
press. The kernel recorded one press and release of each button.
The first idle wait ended on Power before the seven-second fallback.
The next two waits ended on the timer.

| Wake source | Time in the longer idle wait | Thaw to IPv4 |
| --- | ---: | ---: |
| Power | 4.728 s | 16.30 s |
| Timer | 7.120 s | 16.48 s |
| Timer | 7.244 s | 16.27 s |

All three wakes passed DNS and HTTPS. Each cycle ran six suspend and
eight resume callbacks, restored 428 noirq entries and unmasked all
13 interrupts. UFS issued no commands while frozen. Direct storage
readback passed. Phosh stayed locked with the same shell and wvkbd
processes. USB returned on the same boot with no Type-C errors.

After the third wake the Pixel sent and received 440.0/415.1 Mbit/s.
After a forced Wi-Fi reconnect it sustained 439.2/413.1 Mbit/s.
The transmit drop counter rose by one between the two checks. Neither
transfer added any errors or drops. USB and storage stayed powered.
This test did not measure battery current.

#### Current samples around a ten-second idle wait

Use a fresh temporary boot of `stablePhoshWifiMeterKernel`. This
profile registers the [read-only MAX77759 gauge](handheld.md#read-only-battery-gauge)
and accepts only timer wakes. It leaves the installed kernel alone.
It moves three seconds from the final open-queue storage check into
the idle wait. The six-second storage check remains available on the
ordinary unplugged profile. Both keep the same watchdog thresholds.

Follow the [unplugged procedure](#testing-wi-fi-recovery-with-usb-unplugged)
with `--phosh-wifi-meter` for the image test and packer. Keep
`--defer-wifi` and use a separate private output path. Before starting
Wi-Fi, check the four gauge samples with the cable still attached.

```bash
"${phone[@]}" 'sh -s -- --registered' < tools/shiba-gauge.sh > "$capture.gauge"
python3 -IB tests/handheld-gauge-report.py --registered --report "$capture.gauge"
start_radio 1
check_radio
resume_station phosh-wifi-meter --country US \
  --firmware "$private/firmware" --regdb "$regdb"
```

Wait for the worker to arm, disconnect for five minutes and leave the
buttons alone. After reattaching, check the USB link, boot identity
and progress as above. Keep the network samples with the timing report.

```bash
"${phone[@]}" 'cat /run/shiba-standby/network.json' > "$capture.network.json"
resume_station standby-result > "$capture.standby.json"
```

Check traffic in both directions, force a reconnect, repeat the traffic
check and stop radio 4. Save the kernel log before rebooting.

```bash
"${phone[@]}" 'dmesg --kernel --notime --color=never' > "$capture.dmesg"
python3 -IB tests/phosh-freezer.py --wifi-meter \
  --standby-report "$capture.standby.json" "$capture.dmesg" > "$capture.json"
```

The kernel reads current, hardware-averaged current and voltage before
device preparation, just after device completion and three seconds
later while userspace is still frozen. The gauge shares HSI2C11 with
the USB port controller. All readings occur outside the interval when
the driver holds the Type-C interrupt. Each `elapsed_us` covers the
three register reads. The worker samples the same properties after
each successful DNS and HTTPS check.

These are point samples. The gauge can still reflect the previous load
just after resume. Its averaging window runs independently of Linux.
Neither current field measures the average over the ten-second wait.

The December 31 run stayed unplugged for 340 seconds. The gauge
reported a 5 mΩ shunt and task period `0x1680`. One charge-counter
step was 1 mAh, equivalent to 360 mA over ten seconds. The table
uses the magnitude of the signed `current_now` discharge readings.
The third reading followed device resume by three seconds, before
userspace thawed. The final reading followed DNS and HTTPS over Wi-Fi.

| Cycle | Idle wait | Before PM | On resume | Three seconds later | After network checks | Thaw to IPv4 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 10.148 s | 557.5 mA | 483.1 mA | 437.5 mA | 605.3 mA | 16.42 s |
| 2 | 10.136 s | 522.8 mA | 455.3 mA | 427.5 mA | 679.4 mA | 16.30 s |
| 3 | 10.236 s | 523.4 mA | 472.5 mA | 453.4 mA | 650.0 mA | 16.43 s |

Each group of three in-kernel reads took 1.20–1.32 ms. The watchdog
counted down continuously and had 45 seconds left after each thaw.
Every cycle restored all 430 noirq entries and 13 masked interrupts.
UFS issued no commands while frozen. The same locked Phosh session
and keyboard survived. The phone regained USB on the same boot and
passed a direct storage readback.

The Pixel sent and received 399.1/393.7 Mbit/s after the third wake
and 408.2/401.8 Mbit/s after a forced reconnect. The transmit drop
counter rose by one between checks. Neither transfer increased any
error or drop counter. USB and storage remained powered throughout.

#### Checking the watchdog before thaw

The longer test requests 18 seconds in the idle loop. At 250 Hz the
timer wheel can round this wait up by 2.048 seconds. The kernel and
runner accept a timer wake from 18 seconds to just under 20.5 seconds.
Both 200 ms controls and the three-second UFS observation still run.

PID 1 can refresh the 60-second CL0 watchdog before the shell gets its
first reading after thaw. To keep an uninterrupted measurement, the
kernel reads CL0 once after checking the frozen UFS counters and before
restarting tasks. It requires at least 56 seconds left at device
suspend, at least 34 at device resume and 31–41 at the last frozen
read. The kernel leaves the watchdog timeout and feeding policy alone.
The worker checks the live count again and waits for a fresh PID 1
reload before it starts the radio. Replay checks the raw counter and
timestamps on both sides of the reload.

Use a fresh `stablePhoshWifiMeterLongKernel` USB boot. Follow the
[ten-second procedure](#current-samples-around-a-ten-second-idle-wait)
with `--phosh-wifi-meter-long` for both image commands. Keep
`--defer-wifi`, a separate capture path and the same five-minute
unplugged window. Use the following commands for the worker launch
and the final replay respectively.

```bash
resume_station phosh-wifi-meter-long --country US \
  --firmware "$private/firmware" --regdb "$regdb"

# After reattaching USB, collecting results and stopping radio 4
python3 -IB tests/phosh-freezer.py --wifi-meter-long \
  --standby-report "$capture.standby.json" "$capture.dmesg" > "$capture.json"
```

The December 31 test stayed unplugged for 409 seconds. In all three
rounds PID 1 refreshed CL0 before the first userspace sample, which
read 59 seconds each time. The raw counter tracked the elapsed time
from the last sample before freezing through the final frozen read.
The worker saw 58 seconds remaining before each Wi-Fi start.

| Cycle | Idle wait | Watchdog observation | Left before thaw | On resume | Three seconds later | After network checks | Thaw to IPv4 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 19.404 s | 23.233 s | 36 s | 478.8 mA | 428.4 mA | 635.9 mA | 16.40 s |
| 2 | 19.748 s | 23.557 s | 36 s | 433.8 mA | 431.3 mA | 614.7 mA | 16.32 s |
| 3 | 18.156 s | 21.977 s | 37 s | 444.1 mA | 431.3 mA | 652.8 mA | 16.42 s |

These discharge samples use the same gauge and timing as the short
test. The three-second readings fell within the earlier 427–453 mA
range. The gauge still cannot resolve small differences in mean idle
current over one wait. At 18 seconds a 1 mAh step represents 200 mA.

Each round restored 430 noirq entries and 13 interrupts. UFS saw
zero commands while frozen. The same locked Phosh session and
keyboard survived. After USB returned on the same boot, the Pixel
sent and received 380.9/442.1 Mbit/s, then 352.0/414.3 Mbit/s after
a forced Wi-Fi reconnect. The transmit drop counter increased by
one between the checks. Neither transfer increased the error or
drop counters. A final direct storage write and readback passed.

#### Comparing tickless and periodic idle

Build `stablePhoshWifiTicksKernel` once. Give the same kernel and
ramdisk to both image builds. Use fresh private paths for each run.
Follow the [long meter procedure](#checking-the-watchdog-before-thaw)
twice with these substitutions.

| Image test and packer | Kernel argument | Worker action | Replay option |
| --- | --- | --- | --- |
| `--phosh-wifi-tickless` | `nohz=on` | `phosh-wifi-ticks` | `--wifi-tickless` |
| `--phosh-wifi-periodic` | `nohz=off` | `phosh-wifi-ticks` | `--wifi-periodic` |

The packer appends the kernel argument. Keep `--defer-wifi`. Each
run needs its own USB boot, three timer wakes on battery and the
usual network, reconnect and storage checks. Compare the two images
before booting. Only the boot header command line should differ.

Both runs use a 250 Hz kernel with all nine CPUs online. The driver
reads the interrupt counts for the architected timer selected at boot.
The two snapshots bracket just the long wait, including timer setup
and cleanup. They exclude the short controls, gauge reads, open-queue
storage observation and Wi-Fi recovery. The kernel reports the active
tick mode and the nine differences in CPU order. These count timer
interrupts, including one-shot events. A CPU can wake for other reasons.
Calculate the total interrupt rate by dividing the sum of all nine
counts by the measured wait in seconds.

On December 31 the first tickless attempt stopped before freeze.
The PID 1 reload took 28.4 seconds. The log ended after a display
query without recording the cause. Both completed runs lit the locked
display after waiting for the reload and kept the same checks on the
lock, devices and watchdog. The Pixel ran on battery for 309 seconds
with tickless idle and 352 seconds with periodic ticks.

| Mode | Cycle | Idle wait | Timer IRQs | IRQs/s | On resume | Three seconds later | Thaw to IPv4 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tickless | 1 | 20.012 s | 320 | 15.99 | 446.9 mA | 429.1 mA | 16.32 s |
| Tickless | 2 | 18.356 s | 231 | 12.58 | 464.7 mA | 421.6 mA | 16.38 s |
| Tickless | 3 | 19.088 s | 268 | 14.04 | 451.9 mA | 428.4 mA | 16.37 s |
| Periodic | 1 | 18.748 s | 42,183 | 2,250.01 | 431.6 mA | 428.4 mA | 16.32 s |
| Periodic | 2 | 18.472 s | 41,562 | 2,250.00 | 447.8 mA | 418.4 mA | 16.30 s |
| Periodic | 3 | 19.836 s | 44,631 | 2,250.00 | 429.4 mA | 425.9 mA | 16.34 s |

Across the three waits in each mode the rate fell from 128,376
interrupts in 57.056 seconds to 819 in 57.456 seconds, a 99.37%
reduction. The gauge sampled discharge immediately after device resume
and again three seconds later, with userspace frozen. The ranges overlap at three
seconds. With 1 mAh steps in the charge counter, the average current
during these short waits remains unknown.

All six wakes restored 430 noirq entries, 13 interrupts and seven
SCSI buses. CL0 had 34–36 seconds left before thaw. UFS saw zero
commands while frozen. Phosh stayed locked with the same keyboard
process. DNS and HTTPS passed on every wake. USB reconnected on the
same boot in each run, and both direct storage write and readback
checks passed.

| Mode | Wi-Fi send/receive after wake 3 | After forced reconnect |
| --- | ---: | ---: |
| Tickless | 418.4/436.0 Mbit/s | 439.7/411.6 Mbit/s |
| Periodic | 417.8/416.0 Mbit/s | 435.3/415.6 Mbit/s |

Each run recorded one transmit drop between checks. Error and drop
counters stayed unchanged during the transfers. These temporary USB
boots leave the installed kernel and its suspend policy unchanged.

#### Power domain status around the idle wait

Use `stablePhoshWifiDomainsKernel` with the
[tickless procedure](#comparing-tickless-and-periodic-idle). Pass
`--phosh-wifi-domains` to the image test and packer, retaining
`--defer-wifi` on the packer. The worker action is
`phosh-wifi-domains` and replay requires `--wifi-domains`. This
profile requires `nohz=on` and three timer wakes on battery.

The driver uses the existing Zuma PMU mapping on Shiba. Each sample
reads bit 0 at the eight fixed status offsets below, then checks
the same bits in reverse order. If a bit differs, the test rejects
the sample. The observer leaves the PMU access tables unchanged and
doesn't write registers, open a new mapping or schedule a wakeup.

| Mask bit | Domain | PMU offset |
| ---: | --- | ---: |
| 0 | G3D | `0x1a84` |
| 1 | Embedded G3D | `0x1c84` |
| 2 | DPUB | `0x1d04` |
| 3 | DPUF0 | `0x1d84` |
| 4 | DPUF1 | `0x1e04` |
| 5 | AoC | `0x2284` |
| 6 | HSI0 | `0x2a84` |
| 7 | HSI1 | `0x2b04` |

Each cycle's `dpm_domains` array contains five masks in time order.
The first precedes device suspend. The second follows the short
controls with device interrupts masked. The third comes from the
long timer after the CPU has taken the interrupt and before Linux
requests wakeup. The fourth follows the wait with interrupts still
masked. The last follows device resume. Linux prints all five together
after restoring the console.

A set bit means the domain reported power at that checkpoint. Even
identical masks leave open the possibility of transitions between
samples. They give no measure of clock activity or rail power.

On December 31 the Pixel stayed unplugged for 515 seconds. All three
cycles reported `ff,ff,ff,ff,ff`. Each of the eight status bits was
set at every checkpoint, including the timer callback. This profile
keeps storage and USB powered and releases Wi-Fi before each freeze.
The GPU and display bits were set even after Phosh reported the
display off (`PowerSaveMode=3`).
The observer only reads the low bit, so this run alone cannot
distinguish a domain that stays on from a status bit stuck high.

| Cycle | Idle wait | Timer IRQs | CL0 left before thaw | Thaw to IPv4 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 18.540 s | 241 | 36 s | 16.45 s |
| 2 | 19.048 s | 222 | 35 s | 16.37 s |
| 3 | 19.044 s | 276 | 35 s | 16.29 s |

Each wake restored all 430 noirq entries and 13 device interrupts,
with zero UFS commands during the freeze. Phosh stayed locked with
the same keyboard process. DNS and HTTPS passed on each wake. USB
returned on the same boot and the direct storage check passed.
Wi-Fi sent and received 405.5/406.3 Mbit/s after wake three and
413.0/409.6 Mbit/s after a forced reconnect. One transmit drop
accumulated between the checks. The counters held steady during
both transfers.

#### Power on the GPU core and L2 rails

For a temporary USB boot, use `stablePhoshWifiGpuMeterKernel` with the
[domain procedure](#power-domain-status-around-the-idle-wait). Use
`--phosh-wifi-gpu-meter` for the image test and packer, `--defer-wifi`
when packing, `phosh-wifi-gpu-meter` for the worker and
`--wifi-gpu-meter` for replay. Run `python3 -IB tests/phosh-gpu-meter.py`
with the patched Linux tree as its argument to exercise the driver
against a simulated meter, including transfer and PM failures.

This profile temporarily enables the S2MPG15 power meter. The driver
accepts two exact idle configurations. It checks all 20 configuration
bytes at probe and again before each measurement. Keep other meter
clients off this boot. A latch consumes the accumulation on **every**
channel.

| Initial state | CTRL1/2 | Mode and sensor enables | Muxes in channel order |
| --- | --- | --- | --- |
| Inherited | `30 3a` | `00 00 ff 0f bb 09` | `01 02 04 05 08 09 22 06 35 5c 5d 0c` |
| Unrouted | `0c 3b` | `ff 0f ff 0f 00 00` | All twelve zero |

The inherited setup needs only the internal meter enable bit and the
self-clearing latch request. For the unrouted state, the driver first
sets 125 Hz internal sampling and selects power accumulation on channels
1, 4 and 5. It connects those inputs and enables their sensors in the
meter bank. It checks the new settings before enabling acquisition.
Neither path accesses the regulator bank or requests a GPU power change.

On completion or failure, the driver checks that acquisition is off
before undoing the attempted settings in reverse order. It reads back
each change, including after a lost reply, then compares the whole
configuration with the original. If two attempts fail, it logs the
failure and blocks further measurements. A transport failure can leave
the meter state uncertain. Check the serial log before another boot.

With tasks frozen, Linux enables the meter, allows 64 ms for startup
and discards the initial accumulation. The second latch follows device
completion, after storage queues reopen. Both ACPM exchanges occur
outside the device PM callbacks. The interval includes preparation,
the two short controls, the long idle wait and resume. The driver
checks the duration (17–23 seconds), sample count (125 Hz within 5%)
and a positive AoC reading before accepting the GPU sums. Both the
phone and the replay tool reject a meter interval shorter than the
combined durations of the three waits.

| Channel | Supply | Replay field | Power scale in IQ30 mW |
| ---: | --- | --- | ---: |
| 1 | BUCK2S | `g3d` | 14749200 |
| 4 | BUCK8S | `g3d_l2` | 7374600 |
| 5 | BUCK9S | `aoc` | 7374600 |

Each cycle's `dpm_gpu_meter` object gives `elapsed_us`, `count`, and the
41-bit `sum` and `average_mw` for each rail. Replay multiplies the sum
by the factory driver's scale and divides by `count × 2³⁰`. Only the
first two rows contribute to the measured GPU subtotal. The global
and memory supplies are outside this measurement. Any comparison
with whole-phone battery power must also account for the different
sampling intervals and regulator losses.

On December 31, two read-only observations on the same boot found
the unrouted state at kernel probe and again after Phosh started.
An earlier test image that required inherited routes had stopped
before any meter writes. The revised image recognized the unrouted
state and completed three measurements during 314 seconds on battery.
Each result required a successful readback of the idle configuration
after the second latch.

| Cycle | Meter interval | Long wait | Samples | G3D | G3D L2 | AoC control |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 19.643 s | 18.992 s | 2462 | 9.435 mW | 1.780 mW | 31.227 mW |
| 2 | 18.979 s | 18.328 s | 2379 | 9.425 mW | 1.750 mW | 31.192 mW |
| 3 | 19.547 s | 18.888 s | 2451 | 9.335 mW | 1.684 mW | 30.897 mW |

The 58.168 seconds of metered intervals gave duration-weighted means
of 9.398 mW on G3D and 1.738 mW on G3D L2, or 11.14 mW combined.
The AoC control averaged 31.10 mW. All five domain masks were `ff`
in every cycle. At the 4.25–4.26 V sampled on resume, the two GPU
rails correspond to about 2.6 mA before conversion losses. This
calculation cannot predict the effect of powering down the GPU
on other domains or estimate whole-phone sleep current.

Each cycle completed PM for 712 devices, restored all 430 noirq
entries and 13 device interrupts, and submitted zero UFS commands
while frozen. Wi-Fi regained IPv4 in 16.43, 16.43 and 16.33 seconds
after thaw. Phosh stayed locked with the same keyboard process.
USB returned on the same boot. Wi-Fi sent and received 452.1/438.0
Mbit/s after wake three and 379.3/436.7 Mbit/s after a forced
reconnect. The transmit drop counter increased by one between the
transfers. All four error and drop counters held steady during each
transfer. The final direct storage readback passed.

#### Power on the memory interface, interconnect and little CPU rails

Use `stablePhoshWifiMainMeterKernel` for a temporary USB boot with
the [domain procedure](#power-domain-status-around-the-idle-wait).
Select `--phosh-wifi-main-meter` for the image test and packer,
`--defer-wifi` when packing, `phosh-wifi-main-meter` for the worker
and `--wifi-main-meter` for replay. The main and GPU meter profiles
are mutually exclusive. Run `python3 -IB tests/phosh-gpu-meter.py`
with the shared driver tree to simulate both PMICs.

On this profile the existing `sec-pmic-acpm` driver connects the
meter after the S2MPG14 regulator probe succeeds. The meter uses
ACPM channel 2, Speedy channel 0 and bank `0x0a`. Its operations
leave the regulator access tables unchanged. If the meter probe
fails, the regulators remain available and the experiment stops
before device PM. Keep all other meter clients off this boot.
Each latch consumes the accumulations on all twelve channels.

| Initial state | CTRL1/2 | Mode and sensor enables | Muxes in channel order |
| --- | --- | --- | --- |
| Inherited | `10 3a` | `00 00 ff 0f ff 01` | `01 02 03 04 05 06 07 08 36 09 5d 5e` |
| Unrouted | `0c 3b` | `ff 0f ff 0f 00 00` | All twelve zero |

The driver checks these 20 bytes at probe and before each cycle.
With inherited routes it enables the meter and requests latches.
With no routes it first configures 125 Hz power accumulation for
just the four inputs below. The two BUCKEN bytes select sensors.
The driver turns acquisition off before restoring any routes and
requires a full readback of the original configuration before
publishing a result. The [GPU test](#power-on-the-gpu-core-and-l2-rails)
describes the shared timing and cleanup checks.

| Channel | Supply | Replay field | Power scale in IQ30 mW |
| ---: | --- | --- | ---: |
| 0 | BUCK1M | `mif` | 7374600 |
| 3 | BUCK4M | `cpucl0` | 14749200 |
| 4 | BUCK5M | `vdd_int` | 22123801 |
| 9 | BUCK9M | `cpucl0_m` | 7374600 |

Replay reports `dpm_main_meter` with `elapsed_us`, `count`, and
each channel's 41-bit `sum` and `average_mw`. Both MIF and VDD_INT
must have nonzero accumulations. Each mean is the sum multiplied
by its scale and divided by `count × 2³⁰`. The MIF channel measures
the memory interface supply. Other memory supplies fall outside
this measurement.

On December 31 the Pixel started with all twelve routes disconnected.
It completed three tickless cycles during 375 seconds on battery.
The driver verified the original idle settings after every cycle.

| Cycle | Meter interval | Long wait | Samples | MIF | CPUCL0 | VDD_INT | CPUCL0_M |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 20.347 s | 19.696 s | 2539 | 40.825 mW | 85.965 mW | 121.394 mW | 15.601 mW |
| 2 | 18.898 s | 18.252 s | 2358 | 40.255 mW | 84.181 mW | 120.050 mW | 15.471 mW |
| 3 | 19.615 s | 18.964 s | 2449 | 40.154 mW | 83.581 mW | 119.936 mW | 15.248 mW |

The meter covered 58.860 seconds, including 56.912 seconds in the
three long waits. The nine CPUs saw 561 timer interrupts during those
waits. All eight sampled domains reported power at all five checkpoints
in each cycle. Duration-weighted mean power was 120.48 mW on VDD_INT,
84.60 mW on CPUCL0, 15.44 mW on CPUCL0_M and 40.42 mW on MIF.
The four rails averaged 260.93 mW combined.

At the 4.25–4.26 V sampled on resume, a 29 mA battery budget allows
about 123 mW for the entire phone. These four rails alone correspond
to about 61 mA before conversion losses. The measurement includes
device entry and resume, excludes the Wi-Fi restart and covers only
part of the unplugged interval. It cannot give a steady-state sleep
current or establish what a change to one domain would save. This
test uses the kernel idle loop with the storage controller powered.
It does not enter firmware deep sleep.

The trial kernel has `CONFIG_PM_DEVFREQ=y` with the ACPM clock,
CPU frequency and CPU idle drivers disabled. After returning to the
installed kernel, `/sys/class/devfreq` had no devices. The supplied
tree includes both MIF and INT frequency nodes. Their presence
does not establish the rates in effect during a wait. The Zuma
[ACPM channel policy](acpm-channel-policy.md) still admits only
the PMIC queue. This experiment sends no frequency requests.

All three cycles completed PM for 712 devices, restored 430 noirq
entries and 13 interrupts, and issued zero UFS commands while frozen.
The lock screen and keyboard processes survived. Wi-Fi regained IPv4
in 16.45, 16.41 and 16.36 seconds after thaw. USB returned on the
same boot with zero controller errors. Wi-Fi sent and received
446.1/428.4 Mbit/s after the third wake and 427.2/436.1 Mbit/s
after a forced reconnect. The transmit drop counter rose by one
between transfers. All four error and drop counters stayed flat
during each transfer. The final direct storage readback passed.

#### Memory and interconnect clocks across idle

Use `stablePhoshWifiRatesKernel` for a temporary USB boot. Choose
`--phosh-wifi-rates` for the image test and packer and keep
`--defer-wifi` on the packer. Follow the [power domain
procedure](#power-domain-status-around-the-idle-wait) with the same
`phosh-wifi-domains` worker and `--wifi-domains` replay. The clock
profile adds no PMIC rail meter. It uses the existing TOP and ACPM
SRAM mappings, leaves the PMIC-only channel policy in place and
sends no clock requests.

Collect the root-only `shiba_rate_samples` attribute under
`/sys/bus/platform/devices/26040000.clock-controller/` before
arming the test and again after USB returns. Keep both captures
private. On the host, supply the files as follows.

```bash
python3 -IB tests/phosh-rates.py --awake "$before"
python3 -IB tests/phosh-rates.py --cycles "$after"
```

The first line describes the live clocks. The second capture also
contains three sets of five samples in domain checkpoint order.
`before` precedes device suspend, `entry` precedes the long wait,
`timer` runs after taking the timer interrupt, `exit` follows the wait
and `after` follows device resume. A failed observation never prevents
the timer wake.

If paired reads disagree or a mux or divider is busy, the reader
records that checkpoint's phase and two masks in place of the rates.
In `changed`, bits 0–3 cover SHARED0–3 CON3, bits 4–7 cover CON8,
bits 8–15 cover the four mux/divider pairs in order and bits 16 and
17 cover the MIF rate and timestamp. In `busy`, bits 0–7 cover the
same mux/divider pairs. The remaining checkpoints stay readable for
diagnosis. The decoder rejects a capture containing any such record.
An out-of-order checkpoint, overflow or loss of a mapping after
recording starts invalidates the entire history.

The first histogram in the [FVP directory](acpm-inventory.md) reports
the memory interface (MIF) rate in kHz. The reader checks fixed
directory fields and accepts a rate only if it appears in both the
live table and the 13 known bins. It never follows a firmware-supplied
pointer. This layout is specific to the tested firmware. Recheck it
before testing another release. If MIF and its raw timestamp are
zero throughout, pass `--noc-only` to decode just the interconnect.

The four interconnect paths use [the 24.576 MHz
reference](clocks.md), SHARED PLL settings and TOP mux and divider
fields. By default the decoder rejects an unstable source on any
selected path. If an enabled PLL has its stable bit clear, add
`--partial` to both commands to mark affected rates as `null` and
identify the source in `unstable_sources`. At least one stable path
must remain in each sample. Busy muxes or dividers, unsupported
parents, disabled PLLs and fractional settings still fail the check.
The resulting rates describe the configuration at each sample.
Gates, downstream muxes and transitions between samples remain
unobserved. These readings cannot identify an INT operating point or
establish continuous residency.

The first run completed three wakes but lost its clock history to an
undifferentiated I/O error. Its watchdog replay also rejected four
comparisons in the first two cycles. The largest difference against
boot time was 7.03 ms. Across the three frozen intervals, countdown
deltas agreed with kernel log source timestamps within 0.65 ms.
That suggests a difference between time bases. The cause of the
lost history remains unknown. The repeat used the per-checkpoint
error masks and kept the original three-tick watchdog limit.

On the repeat all 15 paired samples passed. The three long waits
lasted 18.348, 18.732 and 19.136 seconds. These samples cover the
waits and their boundaries within a 781-second USB disconnection.
The timer readings come from interrupt context after the CPU wakes.

| Source | Reading | Checkpoints with a qualified rate |
| --- | ---: | ---: |
| MIF, firmware histogram | 421 MHz | 15 of 15 |
| NOCL1A | 355.328 MHz | 15 of 15 |
| NOCL1B | 464.896 MHz | 1 of 15, after the first resume |
| NOCL2AA | 266.496 MHz | 15 of 15 |
| NOCL2AB | 266.496 MHz | 15 of 15 |

The MIF timestamp and all four TOP mux/divider pairs stayed the same.
Only SHARED1's stable bit changed. Use `--partial` to reproduce the
table. The other 14 NOCL1B readings remain unknown. Live samples
before and after starting Wi-Fi, on USB return and after stopping the
radio also had SHARED1's stable bit clear. Both reads of the 15 saved
checkpoints matched byte for byte.

MIF was already at the lowest listed rate in every snapshot. A
request to lower MIF therefore has little support from these data.
The [rail measurements](#power-on-the-memory-interface-interconnect-and-little-cpu-rails)
came from another boot. Comparing interconnect configuration and
CPU idle residency with a lower-power reference would help explain
those readings.

Each cycle completed PM for 712 devices, restored 430 noirq entries
and 13 interrupts, and issued zero UFS commands while frozen. All
eight sampled domains reported power throughout the checkpoints.
The watchdog replay passed with 36, 35 and 35 seconds left at the
last frozen check. Phosh and the keyboard survived. Wi-Fi regained
IPv4 in 16.39, 16.39 and 16.42 seconds after thaw. It sent and
received 395.8/406.0 Mbit/s after the last wake and 401.8/413.8 Mbit/s
after a forced reconnect. One transmit drop appeared between the
transfers. Error and drop counters stayed flat during each transfer.
USB returned on the same boot with zero controller errors, and the
final direct storage readback passed.

#### Per-core time in the WFI path

The installed 7.3.11 profile has CPUIdle disabled. arm64 can still
execute `wfi` when the scheduler has no work. A timer interrupt count
gives no duration, and the scheduler can charge some interrupt work
to idle. The USB-only `stablePhoshWifiWfiKernel` measures the time in
the default arm64 wait-for-interrupt path on each of the nine CPUs.

Use `--phosh-wifi-wfi` for the image test and the packer, with
`--defer-wifi` on the packer. Follow the [power domain
procedure](#power-domain-status-around-the-idle-wait) with
`phosh-wifi-domains` and `--wifi-domains` for the station action
and replay. This profile excludes both rail meters and the clock
recorder. It leaves CPU hotplug, CPUIdle and system suspend disabled.

Save a private copy of the root-only `/sys/power/shiba_wfi_samples`
before arming the unplugged test, then another after USB returns.
On the host, run both checks.

```bash
python3 -IB tests/phosh-wfi.py --awake "$before"
python3 -IB tests/phosh-wfi.py --cycles "$after"
```

Each CPU keeps an entry count and a running total in 24.576 MHz
architected counter ticks. The live rows include any wait already
in progress. The three sets of wait rows cover only the long waits
inside the PM test. Each row has its own elapsed time, time in the
WFI path, number of new entries and active flags at the two boundaries.
A core can spend a whole window in one earlier wait with zero new
entries. The snapshots neither reset counters nor send interrupts to
the other CPUs. A sequence counter protects each transition, with a
bounded retry if it overlaps a read.

The interval includes the synchronization barrier and measurement
overhead. The core can return immediately from WFI. The counters
cannot establish a particular hardware sleep state, power gating or
battery savings. No new firmware power request is involved.

The Pixel completed three timer wakes on battery. The waits below
cover 56.66 seconds of a 330-second disconnection. The duration is
the mean of the nine counter intervals. The final column sums time
outside the WFI path across all nine CPUs.

| Wait | Duration | Timer IRQs | New WFI entries | Time in WFI path | CPU time outside |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 18.575938 s | 238 | 260 | 99.9946% | 9.063 ms |
| 2 | 19.087953 s | 240 | 261 | 99.9904% | 16.527 ms |
| 3 | 18.997216 s | 560 | 606 | 99.9855% | 24.871 ms |

All 27 CPU intervals were within 1.32 ms of the corresponding PM
wait duration. Across the three waits, the CPUs spent 99.9901% of
their combined time in the WFI path. The lowest individual reading
was 99.9559% on CPU 1 during the second wait. Both reads of the
saved history matched. A continuously busy core is unlikely to
explain the earlier [rail power readings](#power-on-the-memory-interface-interconnect-and-little-cpu-rails).
The next distinction to check is whether a core actually powers down
while it waits. The rail measurements and this test used separate boots.

All three cycles completed PM for 712 devices, restored 430 noirq
entries and 13 interrupts, and issued zero UFS commands while frozen.
All eight domain status bits were set at each of the 15 checkpoints.
The watchdog replay passed with 36, 35 and 35 seconds remaining at
the last frozen checks. The Phosh session and on-screen keyboard
survived. The direct storage readback passed.

Wi-Fi regained IPv4 in 16.32, 16.41 and 17.44 seconds after thaw.
It sent and received 440.1/411.7 Mbit/s after the third wake and
404.6/424.0 Mbit/s after a forced reconnect. One transmit drop
appeared between transfers. Error and drop counters stayed flat
during each transfer. USB returned on CC2 with role `0x0b`, zero
controller errors and the same boot ID.

## Selecting a session after testing

Use this procedure only on the installed Mobile NixOS root where
stage 1 follows the system profile. Check for a generation override
in the kernel command line first. Leave the USB connection active.
After the live checks, run the following on the Pixel. Keep a record
of the printed console generation for recovery.

```bash
set -eu
profile=/nix/var/nix/profiles/system
readlink "$profile"
test "$(readlink -f "$profile")" = "$(readlink -f /run/booted-system)"
test "$(readlink -f /run/current-system)" = "$system"
test "$(systemctl is-system-running)" = running
systemctl is-active phosh.service
systemctl is-active sshd.service
test "$(systemctl show phosh.service -p NRestarts --value)" = 0
test "$(systemctl show shiba-stage2-restore.timer -p ActiveState --value)" = inactive
if grep -Eq '(^| )(init|mobile-nixos\.generation)=' /proc/cmdline; then exit 1; fi
nix-env --profile "$profile" --set "$system"
test "$(readlink -f "$profile")" = "$system"
systemctl reboot
```

This selects stage 2 on the encrypted disk. The boot partition and
slot flags stay unchanged. After restart, check that the system profile,
`/run/booted-system` and `/run/current-system` resolve to the tested path.
Verify the initial lock screen before entering the screen password.
Check USB SSH and run `shiba-wifi run status` on the workstation.

To return to the console, use the pinned USB connection and list the
system generations with `nix-env -p /nix/var/nix/profiles/system --list-generations`.
Select the recorded console generation with
`nix-env -p /nix/var/nix/profiles/system --switch-generation NUMBER`.
Verify the selected path and reboot. Keep that generation until a
different recovery system has been tested.

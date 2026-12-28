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

```bash
system=$(nix build --impure --no-link --print-out-paths --expr "$profile.stablePhoshSystem")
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

The normal user `handset` has no administrative groups. Its password
starts locked. The Phosh service checks the account before starting
on tty1, so a blank display is expected on first activation. Verify
USB SSH again and check that `passwd -S handset` reports `L` and that
Phosh is inactive. From a workstation terminal run
[`tools/shiba-phosh-password.sh`](../tools/shiba-phosh-password.sh)
to set a separate screen password through the pinned connection. This
runs the Pixel's interactive `passwd`. The password never goes into a
command argument, Nix option or file in the project. To change it later
use `passwd handset` as root on the Pixel.

After enrollment, run `systemctl start phosh.service` on the Pixel.
Check that the first screen is locked. Test unlock, typing, relocking and USB access before
selecting a new default. Rolling back to an older configuration that
omits the account can remove its password. Treat the home directory
as persistent even after such a rollback.

This session uses the normal Phosh startup and PAM configuration.
It includes Instantnoodle's lock screen focus fix and runs the wvkbd
adapter under the session's OSK service. The preview starts its own
adapter directly and skips the initial lock screen.

The installed session keeps networkd, USB SSH and the existing Wi-Fi
service. Automatic suspend is off. Screen authentication and KeyMint
disk unlock are separate. A screen password does not protect against
booting another image on an unlocked bootloader.

With `SHIBA_PUBLIC_KEY` set as for the handheld build, run
`nix eval --impure --file tests/handheld-phosh.nix` from the repository
root to compare the desktop and console settings without activating them.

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

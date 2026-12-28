# Phosh on the Pixel 8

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

[The module](../modules/shiba-phosh.nix) is for a separate stage 2
configuration. Existing console builds do not import it. To evaluate
the development-root configuration, add these settings in the
`configuration` argument of [evaluate-shiba.nix](../nix/evaluate-shiba.nix)
with `profile = "physical-root-touch"` and `stableHandheld = true`.

```nix
{
  imports = [
    ./profiles/handheld-development-root.nix
    ./modules/shiba-phosh.nix
  ];
  mobile.shiba.phosh = {
    enable = true;
    hashedPasswordFile = "/var/lib/shiba-phosh/password.hash";
  };
}
```

The module starts Phosh as the normal user `handset` on tty1. It has
no administrative groups. Provide a private password hash on the
encrypted handset filesystem before activation. The file must be
owned by root with mode 0400 or 0600. Keep it out of the source tree
and the Nix store. With mutable users, rotate the account password
using `passwd` after creation. The service checks the file and account
state at startup. If the check fails, use USB SSH for recovery since
the profile reserves tty1.

This session uses the normal Phosh startup and PAM configuration.
It includes Instantnoodle's lock screen focus fix and runs the wvkbd
adapter under the session's OSK service. The preview starts its own
adapter directly and skips the initial lock screen.
It keeps networkd, USB SSH and the existing Wi-Fi service. Automatic
suspend is off. Before deploying it persistently, test initial locking,
password unlock, touch, keyboard and USB recovery on the handset.
The preview cannot validate those login settings.

With `SHIBA_PUBLIC_KEY` set as for the handheld build, run
`nix eval --impure --file tests/handheld-phosh.nix` from the repository
root to compare the desktop and console settings without activating them.

# Saving one Wi-Fi test profile

On the workstation, run `shiba-wifi save` in a private terminal.
Use `shiba-wifi save --wpa3` for a WPA3-only network. The default
uses WPA2 Personal, including on a mixed network. Enter the network
name and then the passphrase twice. All three entries are hidden.
This test profile takes a network name of 1 to 32 bytes and a Personal
passphrase of 8 to 63 bytes.

The helper needs the private workstation setup for [USB
boot](handheld.md) and a working `systemd-creds --user` implementation.
Install the command from the checkout once if it is missing.

```sh
ln -s "$PWD/tools/shiba-wifi.py" "$HOME/.local/bin/shiba-wifi"
```

The helper verifies encryption and decryption before saving the
encrypted profile under
`~/.local/share/pixel8-shiba-usb/wifi-test-1/station.cred`. The directory
has mode 0700 and the file has mode 0600. No network details go into
the Nix configuration. Anything that can run commands as your user can
use the credential. Prefer a guest network for development, especially
while the Pixel has an unlocked bootloader and automatic disk unlock.

Use `shiba-wifi status` to check for the saved file without decrypting
it. Use `shiba-wifi forget` to delete it before replacing the profile
or when testing ends. Deleting the saved file leaves any existing
session on the Pixel running. A reboot clears the handset's RAM.

Saving the profile makes no change to the Pixel. The station test
requires a boot with a working PCI host and radio driver. Provide
credentials to the station only after verifying the USB endpoint,
the installed SSH host key and the running test kernel. Never paste a
passphrase into a chat, command line, source file or log.

## Tests

Run `python3 -B tests/wlan-profile.py` for input and directory checks.
Add `--systemd` to exercise actual user credential encryption, terminal
echo suppression, duplicate enrollment and removal. Both tests use a
temporary home directory and synthetic network details.

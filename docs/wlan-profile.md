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

## Station on a temporary USB boot

The development station uses the US-only BCM4398 profile. Use it
only in the US. Build the public tools with an AArch64 Linux builder.

```sh
tools=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-station)
regdb=$(nix build --no-link --print-out-paths .#packages.aarch64-linux.shiba-wireless-regdb)
```

Set `kernel` to the exact `wlanClientKernel` store output used for
the [USB trial](wlan-driver.md). Use the [verified factory data](wlan-firmware.md)
to prepare `$private/firmware` on the workstation. Keep that directory
and the saved profile outside the Nix store.

On the first boot, copy just the two public store closures to the
installed NixOS system over its pinned USB connection. The following
example uses the host key recorded during the development root setup.

```sh
pin=$HOME/.local/share/pixel8-shiba-usb/development-root-1/installed-known-hosts
test -r "$pin" || exit 1
nix-store --export $(nix-store -qR "$tools" "$regdb") |
    ssh -F /dev/null -T -b 172.16.88.1 -i "$HOME/.ssh/id_ed25519" \
        -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes \
        -o HostKeyAlgorithms=ssh-ed25519 -o GlobalKnownHostsFile=/dev/null \
        -o UserKnownHostsFile="$pin" root@172.16.88.2 'nix-store --import >/dev/null'
```

The closures can be garbage collected. Copy them again if necessary.
Start on a fresh client boot after checking the idle PCI host, storage
and USB link. Leave the host unbound. Run these commands on the
workstation.

```sh
station() {
    shiba-wifi run "$@" --tools "$tools" --kernel "$kernel"
}
station status
station activate --country US --firmware "$private/firmware" --regdb "$regdb"
station launch
station reconnect
station status
```

### Reuse the private boot pairing

To avoid passing paths on each boot, put the verified private `firmware`
directory under the [WLAN pairing](wlan-boot.md) alongside `boot.img`
and `binding.json`. Use the firmware preparation tool with that directory
as the private parent. Preserve its owner and file modes. Register the
public outputs built above on the workstation once, using unused names.

```sh
pair=$HOME/.local/share/pixel8-shiba-usb/wlan-client-1
nix-store --realise "$kernel" --add-root "$pair/kernel" --indirect
nix-store --realise "$tools"  --add-root "$pair/tools"  --indirect
nix-store --realise "$regdb"  --add-root "$pair/regdb"  --indirect
```

After a client boot, use the short form. Supply all paths together if
you need an explicit override. Only one station command can run at a time.

```sh
shiba-wifi run activate --country US
shiba-wifi run launch
shiba-wifi run status
shiba-wifi run reconnect
shiba-wifi run stop
shiba-wifi run deactivate
```

Use `stop` to release the network and `launch` to join again with the
radio still available. Use `deactivate` once at the end of testing.
Repeat the USB boot to activate again. The workstation links keep
the public builds alive until you remove the links. They do not pin
the closures on the handset.

### How the station works

Activation is a one-shot operation. It binds the PCI host, checks
the endpoint and MSI receiver, then transfers the five private files
to a temporary root-only directory on the phone. It verifies each
transfer, loads the signed regulatory database and starts DHD with
the explicit country code. It restores the original firmware search
path and removes the temporary files before returning. Only the
US setting and the listed firmware variant have a test profile.

The relay verifies the USB connection, installed host key, kernel
configuration, kernel notes and station executable before sending the
profile over SSH. Only `launch` decrypts the saved credential. The
station checks the PCI device, waits for a self-managed US regulatory
domain and runs a transient service with a 30-minute limit. The
supplicant and DHCP client log streams are disabled. The service
keeps temporary files in a root-only directory on tmpfs and refuses
to start with swap active. The profile file is removed after startup.
The DHCP client installs an on-link IPv4 address and leaves the DNS
configuration and default route alone.

Some earlier installations open the management SSH port on every
interface. Before bringing up `wlan0`, the station uses the handset's
`iptables` and `ip6tables` to put a drop rule for incoming TCP port 22
on that interface first in each INPUT chain. USB SSH stays available.
The station reuses an existing first rule and refuses to start if it
cannot verify both rules. It checks them again at reconnect and DHCP
lease changes. They stay in place after stop and deactivation until
reboot. Stop the station before reloading or replacing the firewall.

With an iperf3 server reachable on the same IPv4 subnet, supply its
address on standard input. The station binds both traffic directions
to Wi-Fi and reports only counters. Stop the session before releasing
the PCI host.

```sh
printf '%s\n' "$peer" | station traffic
station stop
station deactivate
```

After the 30-minute timeout, run `station stop` even if status reports
inactive. It clears the session marker. To reuse the radio on the same
boot, run `station launch` again before deactivation. After deactivation
or a reboot, start from a fresh client boot and repeat the activation
checks. The saved profile stays on the workstation.

## Tests

Run `python3 -B tests/wlan-profile.py` for input and directory checks.
Add `--systemd` to exercise actual user credential encryption, terminal
echo suppression, duplicate enrollment and removal. Both tests use a
temporary home directory and synthetic network details.

Run the station, relay and activation checks with synthetic data.

```sh
python3 -IB tests/wlan-station.py
python3 -IB tests/wlan-relay.py
python3 -IB tests/wlan-activation.py
```

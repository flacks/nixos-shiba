# Wi-Fi on the paired Pixel 8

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
or when testing ends. Deleting the workstation copy leaves any live
session and any [provisioned handset profile](#remove-or-replace-a-handset-profile)
in place.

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

Set `kernel` to the exact client kernel store output used for the
[USB trial](wlan-driver.md). The 7.3.11 handheld builds use
`stableWlanClientKernel` or, for [Phosh with side buttons](phosh.md#power-and-volume-buttons-with-wi-fi),
`stableWlanKeysKernel`. Existing profiles provisioned before the queued
disconnect change still require `stableWlanOriginalKernel`. The service
checks the kernel notes before reading the credential. Retain the matching
image and pairing until the replacement has been provisioned and tested.
Use `--defer-wifi` for temporary boots of a different kernel.
The rc7 build uses `wlanClientKernel`.
Use the [verified factory data](wlan-firmware.md)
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

### Compare local performance across boots

Run `shiba-wifi run baseline` on the workstation when the Pixel is
otherwise idle. Use the same kernel and paired station tools on each
boot. Keep the cable attached and run the traffic test separately.
The command checks the installed USB boot, kernel notes and station
executable, then runs the [worker](../tools/shiba-wlan-baseline.py)
from stdin using the station's Python interpreter. It needs no network
profile or access point. It leaves the radio and IRQ routing alone.

The nine JSON values are median **process CPU times in nanoseconds**.
Each measurement runs three times, rotating the order of CPUs 0, 4
and 8. The worker changes only its own CPU affinity and restores it
on exit. It requires those CPUs in its initial mask and at least
300,000 KiB of available memory.

| Field suffix | Timed work |
| --- | --- |
| `loop_ns` | 1,500,000 iterations of a Python integer loop |
| `small_ns` | Copy a 16 KiB buffer 16,384 times |
| `large_ns` | Copy a 16 MiB buffer 16 times |

For example, divide 268,435,456 by `cpu4_large_ns` to get the effective
copy rate in decimal GB/s on CPU 4. This counts each byte copied once.
CPU time excludes time spent descheduled. These rates include the
effects of the CPU, caches, memory and copy routine. They cannot tell
you a clock frequency or the bandwidth of a specific hardware bus.
See the [paired boot measurements](wlan-driver.md#boot-path-and-local-performance).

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
profile over SSH. The workstation decrypts the saved credential only
for `launch`, `online` or an explicit `provision` request. The station
checks the PCI device, waits for a self-managed US regulatory domain
and runs a transient service. Only `launch` has a 30-minute limit.
The supplicant and DHCP client log streams are disabled. The service
keeps temporary files in a root-only directory on tmpfs and refuses
to start with swap active. The profile file is removed after startup.
In the default `launch` mode DHCP installs an on-link IPv4 address
and leaves DNS and the default route alone.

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
checks. The workstation retains its encrypted profile.

## Internet access

For one session, use `shiba-wifi run online` in place of
`shiba-wifi run launch` after activation. This starts a station without
the 30-minute limit. Use `shiba-wifi run stop` before changing modes.
Online mode requires a DHCP lease with an on-link IPv4 router and
DNS servers. Start with no IPv4 default route and an unmanaged Wi-Fi
interface with no preconfigured DNS. The USB management subnet
remains reserved.

The station installs a DHCP default route with metric 2048 and passes
the DNS servers to systemd-resolved for wlan0. It ignores DHCP search
domains and classless routes. On disconnection, lease loss or stop,
the station removes its address, matching route and DNS settings. A
successful join checks the local configuration. It cannot guarantee
external connectivity through a captive portal.

## Automatic startup after unlock

For the US development handset, this optional step enables Wi-Fi on the
[paired client kernel](wlan-boot.md) without sending the profile from the
workstation each time. Provisioning works on the installed root and
requires no change to a boot partition or the installed generation.
The ordinary development kernel skips this service.

First pair the kernel, tools, public regulatory database and private
firmware as described above. Copy the new station closure to the Pixel
if you have updated it. Use `online` for a first test, then run the
following on the workstation while the same client kernel is running.
This sequence assumes a temporary USB boot with **A selected**. On an
already provisioned [storage boot](handheld.md#wi-fi-storage-trial),
use only the status command to check the running station.

```sh
shiba-wifi run stop
shiba-wifi run provision --country US
shiba-wifi run deactivate
shiba-boot --from-wlan --wlan-client --restart --wait-wifi
shiba-wifi run status
```

The loader checks the installed system and then waits up to 90 seconds
for association, IPv4 routing and link DNS. Omit `--wait-wifi` to check
only NixOS. The station can start with the access point out of range.
USB management does not depend on association.

On the phone, check the boot helper with
`systemctl show shiba-wifi-boot -p Result`. The helper exits after
starting `shiba-station.service`, which manages the live connection.
To test a disconnect and a fresh lease, run `shiba-wifi run reconnect`.

Provisioning stores the five verified firmware files as one framed
stream, the kernel notes digest and a systemd host-encrypted credential
in the root-only directory `/var/lib/shiba-wifi` on the encrypted Pixel
filesystem. The workstation copy remains separate. System credentials
are available to root on this installation. An unlocked bootloader
with automatic disk unlock cannot protect them from someone who can
boot their own kernel. Use a development network.

The public station package provides the boot service. The installer
links it from `/usr/local/lib/systemd/system` and the local
`multi-user.target.wants` directory. A GC root at
`/nix/var/nix/gcroots/shiba-wifi-boot` retains the tools and regulatory
database. Neither firmware nor network details enter the Nix store.
The service verifies the running client kernel before decrypting the
credential. It restores the firmware search path after activation.

### Restart the station on the installed system

With USB management connected and a healthy, provisioned station on
the US network, run this on the workstation.

```sh
shiba-wifi run cycle
```

The command interrupts all Wi-Fi traffic. It always rejoins with the
**Pixel's saved profile**. If you manually started an online station
with a different profile, this can change networks. An inactive or
local-only station fails the preflight checks.

The workstation sends a temporary worker to the phone over USB. The
worker runs as a separate systemd service, so losing SSH after the
stop does not interrupt the restart. It checks the installed tools,
kernel, station owner and handset credential before stopping the
station. It checks for a clean interface, waits five seconds, checks
again and starts a fresh station service. Success requires a new service
instance, association, IPv4 routing and DNS on the same interface.
The PCIe link and Wi-Fi firmware stay up. The phone stays awake.

If the command is interrupted, wait for `shiba-station-cycle.service`
to finish before running `shiba-wifi run status`. The worker refuses
to launch on a partly configured interface. If the service is active
but the access point is absent, it can still rejoin when the network
returns. If the service stayed stopped, inspect the interface over USB
before retrying. A normal restart of the provisioned B image runs the
boot helper again.

### Remove or replace a handset profile

Use the same paired client kernel and tools that provisioned it.
Remove the old installation before replacing the kernel, tools, or
network credentials. Stop and remove it before using the phone
outside the US.

```sh
shiba-wifi run stop
shiba-wifi run unprovision
shiba-wifi run deactivate
```

This removes only the handset installation. It leaves the system's
shared credential key in place. `shiba-wifi forget` deletes only the
workstation credential. To change the network, save a new profile
and provision again on a fresh client boot.

### Move the same network to a new client kernel

The handset checks the digest of the running kernel notes before
decrypting its credential. A configuration hash alone cannot identify
the build. Keep the old workstation pairing, the encrypted workstation
profile, and a verified copy of the **entire** previous boot partition
until the new storage boot has passed. Keep USB management connected.

1. On the old kernel, use the removal sequence above with the old
   pairing. This step interrupts Wi-Fi. Leave the workstation profile
   in place.
2. Test the new image over USB with the installed encrypted root.
   For 7.3.11, pack `stableWlanClientKernel` with
   [`--wlan-client`](wlan-driver.md#linux-7311-on-the-installed-root) alone or
   `stableWlanKeysKernel` with
   [`--wlan-keys --boot-wifi`](phosh.md#pair-the-button-kernel-with-automatic-wi-fi).
   Omit `--defer-wifi` in both cases. Provisioning requires systemd to load
   the boot unit. The deferred image masks it for the entire boot.
3. Use the `station` shell function above with the **new** kernel path.
   Check the public closures on the handset again. The commands below
   assume the same verified firmware and a handset in the US.

   ```sh
   station activate --country US --firmware "$private/firmware" --regdb "$regdb"
   station online
   station reconnect
   # Verify traffic before stopping the station.
   station stop
   station provision --country US --firmware "$private/firmware" --regdb "$regdb"
   station deactivate
   ```

4. Boot the exact new image over USB again. Check autonomous association
   and traffic, then run `station cycle` and repeat the checks. This uses
   the profile stored on the phone. The paired USB loader requires A
   selected. The [confirmed B upgrade](handheld.md#updating-the-installed-wi-fi-kernel-to-7311)
   kept B selected throughout and used a separate temporary boot path.
5. After the storage upgrade, update the [workstation pairing](wlan-boot.md#pair-the-two-images)
   together with its `kernel` store link. Check `shiba-boot --wlan-client --check`
   offline and `shiba-wifi run status` on the live system. Keep the USB
   recovery image independent of the installed kernel.

If reverting, remove the new handset profile before provisioning the
previous kernel again. Restoring the boot partition alone leaves the
new kernel digest on the encrypted root.

### Recovery on the ordinary kernel

If the client cannot start, check the unit result and the failed units
over the pinned USB connection. The loader requires a healthy installed
system. If the only failed unit is `shiba-wifi-boot.service`, inspect
its status before using `systemctl reset-failed shiba-wifi-boot.service`.
Clearing the failure does not retry activation.

With A selected in fastboot, `shiba-boot` loads the ordinary recovery
kernel. It skips the Wi-Fi service. To remove a stale profile
there, first verify the installed system and USB SSH pin. Check that
both Wi-Fi units are inactive and that the GC root points at the
station tools used to provision the profile. On the Pixel as root, run

```sh
/nix/var/nix/gcroots/shiba-wifi-boot/bin/shiba-wifi-boot unprovision
```

The helper checks the unit links, state directory and encrypted root.
A new client kernel needs a fresh `provision` step.

## Tests

Run `python3 -B tests/wlan-profile.py` for input and directory checks.
Add `--systemd` to exercise actual user credential encryption, terminal
echo suppression, duplicate enrollment and removal. Both tests use a
temporary home directory and synthetic network details.

Run the station, relay and activation checks with synthetic data.

```sh
python3 -IB tests/wlan-station.py
python3 -IB tests/wlan-relay.py
python3 -IB tests/wlan-baseline.py
python3 -IB tests/wlan-activation.py
python3 -IB tests/wlan-awake.py
python3 -IB tests/wlan-station-cycle.py
python3 -IB tests/wlan-freezer-cycle.py
python3 -IB tests/wlan-freezer-relay.py
python3 -IB tests/wlan-boot-service.py
```

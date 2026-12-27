# USB boots with the WLAN client kernel

These USB instructions require **slot A selected, successful and bootable**.
Check the [slot flags](handheld.md#checking-slot-flags) first. A restart
into fastboot can cost an unconfirmed B a boot attempt even without a
USB transfer. Leave an unconfirmed B running until the next slot decision.
For a normal restart of the [confirmed Wi-Fi build](handheld.md#wi-fi-storage-trial)
on B, use `systemctl reboot` as root on the phone.

Use the workstation's `shiba-boot` command with the Pixel connected over USB.
These commands load one temporary kernel and boot the installed NixOS root.
They leave both boot slots unchanged. Follow the
[station workflow](wlan-profile.md#reuse-the-private-boot-pairing) to
activate Wi-Fi after boot or
[provision automatic startup](wlan-profile.md#automatic-startup-after-unlock).
A provisioned client needs no workstation Wi-Fi commands to join.
Before switching kernels over USB, run `shiba-wifi run stop` and
`shiba-wifi run deactivate`.

## Choose the current and next kernel

`--from-wlan` describes the kernel running now. `--wlan-client` selects the
image to load next. Each defaults independently to ordinary NixOS. Run the
matching `--ready` check before requesting a restart.

| Current → next | Read-only check | Restart once |
| --- | --- | --- |
| Ordinary → WLAN | `shiba-boot --wlan-client --ready` | `shiba-boot --wlan-client --restart` |
| WLAN → WLAN | `shiba-boot --from-wlan --wlan-client --ready` | `shiba-boot --from-wlan --wlan-client --restart` |
| WLAN → ordinary | `shiba-boot --from-wlan --ready` | `shiba-boot --from-wlan --restart` |
| Ordinary → ordinary | `shiba-boot --ready` | `shiba-boot --restart` |

The loader checks the selected source configuration over pinned USB SSH.
A mismatch stops the request. After fastboot accepts the destination image,
`--restart` waits for a different boot ID, the destination kernel configuration
and the installed system's health checks. Keep USB connected. A timeout
requires checking the handset before another attempt.

For a provisioned destination, add `--wait-wifi` to either restart
command that includes `--wlan-client`. After verifying the new boot,
the loader uses one USB SSH connection to check the station service,
carrier, DHCP address, IPv4 default route and per-link DNS. It checks
every two seconds for up to 90 seconds. If Wi-Fi is unavailable, it
reports that separately and leaves the running system alone. This
check makes no external network request.

Use `shiba-boot --wlan-client --check` for offline image validation. From
bootloader fastboot use `shiba-boot --wlan-client` to load that image, or
`shiba-boot` to return to the ordinary image. These fastboot commands finish
when the bootloader accepts the image. Use `--from-wlan` only with `--ready`
or `--restart`. For a [GrapheneOS return](handheld.md), use
`shiba-boot --from-android` on its own.

## Pair the two images

Keep both directories under `~/.local/share/pixel8-shiba-usb/` private
(mode `0700`). Start with the [ordinary USB pairing](handheld.md#repeat-usb-boots)
in `development-root-1` and add its sibling `wlan-client-1`. Each directory
needs three files owned by the workstation user with mode `0400`.

- `boot.img` is that profile's verified v4 development-root image with
  `reboot=warm`.
- `binding.json` uses the packer report's `image` and `bytes` for that image.
  Set `config_sha256` to the SHA-256 of the corresponding kernel derivation's
  `config`. The two profiles need distinct configuration hashes. Use matching
  `usb_port`, `serial_sha256` and `version-bootloader` values from the same
  verified Pixel pairing.
- `installed-known-hosts` must contain the same independently verified
  installed-system SSH host entry in both directories, byte for byte.

The WLAN options check both bindings and SSH pins. Only the selected
destination image is opened for transfer. Keep the pairing, images,
firmware and network credentials outside public repositories.

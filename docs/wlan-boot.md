# USB boots with the WLAN client kernel

Use the workstation's `shiba-boot` command with the Pixel connected over USB.
These commands load one temporary kernel and boot the installed NixOS root.
They leave both boot slots unchanged. Follow the
[station workflow](wlan-profile.md#reuse-the-private-boot-pairing) to
activate Wi-Fi after boot. Stop the station and deactivate the radio
before switching kernels.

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

#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Run passwd on the installed Pixel. Do not read password data on the host.
set -eu
if [ "$#" -ne 0 ] || [ ! -t 0 ] || [ ! -t 1 ]; then
  echo "Run this command interactively without arguments." >&2
  exit 1
fi
pin="$HOME/.local/share/pixel8-shiba-usb/development-root-1/installed-known-hosts"
test -s "$pin"
exec ssh -F /dev/null -t -b 172.16.88.1 -i "$HOME/.ssh/id_ed25519" \
  -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=5 \
  -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 \
  -o GlobalKnownHostsFile=/dev/null -o UserKnownHostsFile="$pin" root@172.16.88.2 '
    set -eu
    test -t 0
    user=$(systemctl show phosh.service -p User --value)
    case "$user" in ""|-*|*[!a-z0-9_-]*) exit 1 ;; esac
    test "$(id -u "$user")" -ge 1000
    if ! LC_ALL=C passwd -S "$user" | grep -q "^$user L "; then
      echo "Expected the new, locked Phosh account." >&2
      exit 1
    fi
    echo "Set a new screen password for $user. Do not use the disk passphrase."
    passwd "$user"
    LC_ALL=C passwd -S "$user" | grep -q "^$user P "
    echo "Screen password set."
  '

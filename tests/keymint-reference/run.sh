#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Host only. No USB, firmware, credential, device node or privileged operation.
set -euo pipefail
if [ "$#" -ne 2 ]; then
    echo "usage: $0 linux-shiba-tree aosp-system-keymint-git-tree" >&2
    exit 2
fi
umask 077
ulimit -c 0
kernel=$(realpath "$1")
source=$(realpath "$2")
cd "$(dirname "$0")"
revision=aebfc98fa37d83fdfa32ddc998ab2c2cb747a4a0
tmp=$(mktemp -d)
tmp=$(realpath "$tmp")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
# Build the pinned revision independently of the checkout and its working files.
git --no-replace-objects -C "$source" archive -o "$tmp/keymint.tar" "$revision"
tar -xf "$tmp/keymint.tar" -C "$tmp"
cp Cargo.lock "$tmp/"
cp shiba.rs "$tmp/tests/tests/"
cc -std=gnu11 -Wall -Wextra -Werror -O2 -Wl,--wrap=read,--wrap=write \
    -I "$kernel/drivers/trusty" client.c -o "$tmp/client"
export SHIBA_CLIENT="$tmp/client"
export CARGO_TARGET_DIR="$tmp/target"
cd "$tmp"
cargo test --locked -p kmr-tests --test shiba -- --nocapture

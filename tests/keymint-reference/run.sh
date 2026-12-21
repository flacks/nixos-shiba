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
provider=${SHIBA_TRUSTY_KEYMINT:+$(realpath "$SHIBA_TRUSTY_KEYMINT")}
storage=${SHIBA_AOSP_STORAGE:+$(realpath "$SHIBA_AOSP_STORAGE")}
if [ -n "${SHIBA_TRUSTY_STORAGE_HOST:-}" ]; then
    SHIBA_TRUSTY_STORAGE_HOST=$(realpath "$SHIBA_TRUSTY_STORAGE_HOST")
fi
cd "$(dirname "$0")"
revision=aebfc98fa37d83fdfa32ddc998ab2c2cb747a4a0
trusty_revision=38f01a37c7df556c600f2686cf5ff908eb249da6
tmp=$(mktemp -d)
tmp=$(realpath "$tmp")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
# Build the pinned revision independently of the checkout and its working files.
git --no-replace-objects -C "$source" archive -o "$tmp/keymint.tar" "$revision"
tar -xf "$tmp/keymint.tar" -C "$tmp"
cp Cargo.lock "$tmp/"
cp shiba.rs "$tmp/tests/tests/"
# The optional manager uses zeroize, already locked for kmr-common.
# Keep a single test manifest and lock graph for both invocations.
printf '\n[dependencies.zeroize]\nversion = "1"\nfeatures = ["zeroize_derive"]\n' >> "$tmp/tests/Cargo.toml"
if [ -n "$provider" ]; then
    lib="$tmp/tests/src"
    # Build as a library so Trusty's device-only #[cfg(test)] code stays out.
    git --no-replace-objects -C "$provider" show \
        "$trusty_revision:secure_deletion_secret_manager.rs" > "$lib/manager.rs"
    printf '\nuse crate::{storage, trusty_sys};\n' >> "$lib/manager.rs"
    git --no-replace-objects -C "$provider" show "$trusty_revision:consts.rs" |
        sed -n '/^pub mod secure_deletion_secret {/,/^}/p' > "$lib/consts.rs"
    cp fixture.rs "$lib/"
    printf '\ninclude!("fixture.rs");\n' >> "$lib/lib.rs"
    cp provider.rs "$tmp/tests/tests/"
    printf '\nmod provider;\n' >> "$tmp/tests/tests/shiba.rs"
    if [ -n "$storage" ]; then
        export SHIBA_TP_MODELS="$tmp/tp-models"
        python3 -B storage.py "$storage" --kernel "$kernel" --models "$SHIBA_TP_MODELS"
        cp discovery.rs "$tmp/tests/tests/"
        printf '\ninclude!("discovery.rs");\n' >> "$tmp/tests/tests/provider.rs"
    fi
fi
cc -std=gnu11 -Wall -Wextra -Werror -O2 -Wl,--wrap=read,--wrap=write \
    -I "$kernel/drivers/trusty" client.c -o "$tmp/client"
export SHIBA_CLIENT="$tmp/client"
export CARGO_TARGET_DIR="$tmp/target"
cd "$tmp"
cargo test --locked -p kmr-tests --test shiba -- --nocapture

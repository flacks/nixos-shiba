#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Host-side build only. Use an empty output directory outside the git trees.
set -euo pipefail
umask 077
if [[ $# != 4 ]]; then
    echo "usage: $0 linux-source new-build-dir stock-audit.json new-boot.img" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
src=$root/pkgs/kernel-ram-sleep
linux=$(realpath "$1")
audit=$(realpath "$3")
output=$4
[[ $output == /* ]] || output=$PWD/$output
if [[ -e $output || -L $output ]]; then
    echo "Output path already exists" >&2
    exit 1
fi
mkdir -m700 -- "$2"
cd "$2"
mkdir -p out/usr
export ARCH=arm64 KBUILD_BUILD_USER=nix KBUILD_BUILD_HOST=builder
export KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP=1970-01-01 LOCALVERSION=''
export RUSTC=false
cc=${CROSS_COMPILE-}gcc
test "$("$cc" -dumpmachine | cut -d- -f1)" = aarch64
static=()
if [[ -n ${STATIC_LIBDIR-} ]]; then
    static+=("-L$STATIC_LIBDIR")
fi
"${HOSTCC:-cc}" -O2 "$linux/usr/gen_init_cpio.c" -o gen_init_cpio
"$cc" -Wall -Wextra -Werror -Os -s -static "${static[@]}" "$src/init.c" -o init
touch -d @0 init
./gen_init_cpio -t 0 "$src/files" >out/usr/shiba-sleep.cpio
kernel=(make -C "$linux" "O=$PWD/out" "-j${JOBS:-4}")
"${kernel[@]}" KCONFIG_ALLCONFIG="$src/config" allnoconfig
python3 -IB "$root/pkgs/kernel/verify-config.py" "$src/config" out/.config
cp out/.config baseline
"${kernel[@]}" olddefconfig
cmp baseline out/.config
"${kernel[@]}" CFLAGS_shiba-ram-s2idle.o=-Werror CFLAGS_shiba-boot-wdt-handoff.o=-Werror Image
cmp baseline out/.config
python3 -IB "$root/tools/shiba-ram-sleep.py" --build out --init init \
    --audit "$audit" --output "$output" >pack.json
cat pack.json

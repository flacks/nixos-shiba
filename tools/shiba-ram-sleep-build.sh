#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Host-side build only. Use an empty output directory outside the git trees.
set -euo pipefail
umask 077
profile=boot
version=1
side_keys=0
usb_udc=0
usb_loopback=0
usb_rndis=0
usb_tcpm=0
usb_replug=0
usb_managed=0
usb_touch_wake=0
power_wake=0
display=0
spi_host=0
acpm_read=0
acpm_mfd=0
touch_rails=0
touch_provider=0
touch_consumer=0
touch_reset=0
touch_power=0
touch_release=0
touch_identity=0
touch_irq=0
touch_input=0
touch_power_wake=0
kernel_flags=()
options=()
defines=()
case ${1-} in
    --core-watchdog) version=2 ;;
    --pinctrl) version=3 ;;
    # Keys share either the isolated pinctrl or the read-only device sleep profile.
    --side-keys) version=3; side_keys=1; defines+=(-DSHIBA_RAM_SIDE_KEYS=1) ;;
    --power-wake|--power-wake-ufs|--power-wake-display|--spi-host|--acpm-read|--acpm-mfd|--touch-rails|--touch-provider|--touch-consumer|--touch-reset|--touch-power|--touch-release|--touch-identity|--touch-irq|--touch-input|--touch-power-wake|--usb-touch-wake)
        version=3
        if [[ $1 != --power-wake ]]; then version=6; fi
        if [[ $1 == --usb-touch-wake ]]; then
            usb_touch_wake=1
            usb_udc=1
            usb_rndis=1
            usb_tcpm=1
            defines+=(-DSHIBA_RAM_USB_UDC=1 -DSHIBA_RAM_USB_RNDIS=1 -DSHIBA_RAM_USB_TCPM=1
                      -DSHIBA_RAM_USB_TOUCH_WAKE=1)
        fi
        if [[ $1 == --touch-power-wake ]] || (( usb_touch_wake )); then
            touch_power_wake=1
            defines+=(-DSHIBA_RAM_TOUCH_POWER_WAKE=1)
        fi
        if [[ $1 == --touch-input ]] || (( touch_power_wake )); then
            touch_input=1
            defines+=(-DSHIBA_RAM_TOUCH_INPUT=1)
        fi
        if [[ $1 == --touch-irq ]] || (( touch_input )); then
            touch_irq=1
            defines+=(-DSHIBA_RAM_TOUCH_IRQ=1)
        fi
        if [[ $1 == --touch-identity ]] || (( touch_irq )); then
            touch_identity=1
            defines+=(-DSHIBA_RAM_TOUCH_IDENTITY=1)
        fi
        if [[ $1 == --touch-release ]] || (( touch_identity )); then
            touch_release=1
            defines+=(-DSHIBA_RAM_TOUCH_RELEASE=1)
        fi
        if [[ $1 == --touch-power ]] || (( touch_release )); then
            touch_power=1
            defines+=(-DSHIBA_RAM_TOUCH_POWER=1)
        fi
        if [[ $1 == --touch-reset ]] || (( touch_power )); then
            touch_reset=1
            defines+=(-DSHIBA_RAM_TOUCH_RESET=1)
        fi
        if [[ $1 == --touch-consumer ]] || (( touch_reset )); then
            touch_consumer=1
            defines+=(-DSHIBA_RAM_TOUCH_CONSUMER=1)
        fi
        if [[ $1 == --touch-provider ]] || (( touch_consumer )); then
            touch_provider=1
            defines+=(-DSHIBA_RAM_TOUCH_PROVIDER=1)
        fi
        if [[ $1 == --touch-rails ]] || (( touch_provider )); then
            touch_rails=1
            defines+=(-DSHIBA_RAM_TOUCH_RAILS=1)
        fi
        if [[ $1 == --acpm-read ]]; then
            acpm_read=1
        elif [[ $1 == --acpm-mfd ]] || (( touch_rails )); then
            acpm_mfd=1
            defines+=(-DSHIBA_RAM_ACPM_MFD=1)
        fi
        if (( acpm_read || acpm_mfd )); then
            defines+=(-DSHIBA_RAM_ACPM_READ=1)
        fi
        if [[ $1 == --spi-host ]] || (( acpm_read || acpm_mfd )); then
            spi_host=1
            defines+=(-DSHIBA_RAM_SPI_HOST=1)
        fi
        if [[ $1 == --power-wake-display ]] || (( spi_host )); then
            display=1
            defines+=(-DSHIBA_RAM_DISPLAY=1)
        fi
        side_keys=1
        power_wake=1
        defines+=(-DSHIBA_RAM_SIDE_KEYS=1 -DSHIBA_RAM_KEY_WAKE=1)
        ;;
    --ufs) version=4 ;;
    --hibern8) version=5 ;;
    --device-sleep) version=6 ;;
    --usb-udc|--usb-loopback|--usb-rndis|--usb-tcpm|--usb-replug|--usb-managed)
        version=6
        usb_udc=1
        defines+=(-DSHIBA_RAM_USB_UDC=1)
        if [[ $1 == --usb-loopback ]]; then
            usb_loopback=1
            defines+=(-DSHIBA_RAM_USB_LOOPBACK=1)
        elif [[ $1 != --usb-udc ]]; then
            usb_rndis=1
            defines+=(-DSHIBA_RAM_USB_RNDIS=1)
            if [[ $1 != --usb-rndis ]]; then
                usb_tcpm=1
                defines+=(-DSHIBA_RAM_USB_TCPM=1)
            fi
            if [[ $1 == --usb-replug || $1 == --usb-managed ]]; then
                usb_replug=1
                defines+=(-DSHIBA_RAM_USB_REPLUG=1)
            fi
            if [[ $1 == --usb-managed ]]; then
                usb_managed=1
                defines+=(-DSHIBA_RAM_USB_MANAGED=1)
            fi
        fi
        ;;
    --wlan-stop) version=7 ;;
    --wlan-restart) version=8 ;;
    --wlan-resources) version=9 ;;
    --wlan-attach) version=10 ;;
    --wlan-radio-us) version=11 ;;
    --wlan-station-us) version=12 ;;
    --wlan-repeat-us) version=13 ;;
    --wlan-compare-us) version=14 ;;
    --wlan-spare-us) version=15 ;;
    --wlan-interleave-us) version=16 ;;
    --wlan-depart-us) version=17 ;;
    --wlan-joined-us) version=18 ;;
esac
if (( version >= 2 )); then
    profile=core
    options+=("$1")
    defines+=(-DSHIBA_CORE_WATCHDOG=1)
    shift
fi
if (( usb_rndis )); then
    ulimit -c 0
    session=${1:?Missing disposable USB session}
    shift
    [[ $session == /* ]] || session=$PWD/$session
    options+=("$session")
fi
if (( version >= 3 )); then
    defines+=(-DSHIBA_PINCTRL=1 -I.)
fi
if (( version >= 4 )); then
    defines+=(-DSHIBA_UFS=1 -D_GNU_SOURCE)
fi
if (( version >= 5 )); then
    defines+=(-DSHIBA_UFS_HIBERN8=1)
fi
if (( version >= 6 )); then
    defines+=(-DSHIBA_UFS_DEVICE_SLEEP=1)
fi
if (( version >= 7 )); then
    defines+=(-DSHIBA_WLAN_TEST=1)
fi
if (( version >= 8 )); then
    defines+=(-DSHIBA_WLAN_RESTART=1)
fi
if (( version == 9 )); then
    defines+=(-DSHIBA_WLAN_RESOURCES=1)
elif (( version == 10 )); then
    defines+=(-DSHIBA_WLAN_ATTACH=1)
elif (( version >= 11 )); then
    ulimit -c 0
    defines+=(-DSHIBA_WLAN_RADIO=1)
    firmware=${1:?Missing private US firmware directory}
    shift
    station=()
    if (( version >= 12 )); then
        defines+=(-DSHIBA_WLAN_STATION=1)
        if (( version >= 13 )); then
            defines+=(-DSHIBA_WLAN_REPEAT=1)
        fi
        if (( version == 14 || version == 15 )); then
            defines+=(-DSHIBA_WLAN_COMPARE=1)
        fi
        if (( version == 15 )); then
            defines+=(-DSHIBA_WLAN_SPARE=1)
        elif (( version >= 16 )); then
            defines+=(-DSHIBA_WLAN_INTERLEAVE=1)
        fi
        if (( version == 18 )); then
            defines+=(-DSHIBA_WLAN_JOINED=1)
        fi
        session=${1:?Missing disposable station session}
        shift
    fi
fi
if [[ $# != 4 ]]; then
    echo "usage: $0 [--core-watchdog|--pinctrl|--side-keys|--power-wake|--power-wake-ufs|--power-wake-display|--spi-host|--acpm-read|--acpm-mfd|--touch-rails|--touch-provider|--touch-consumer|--touch-reset|--touch-power|--touch-release|--touch-identity|--touch-irq|--touch-input|--touch-power-wake|--ufs|--hibern8|--device-sleep|--usb-udc|--usb-loopback|--usb-rndis session|--usb-tcpm session|--usb-replug session|--usb-managed session|--usb-touch-wake session|--wlan-stop|--wlan-restart|--wlan-resources|--wlan-attach|--wlan-radio-us firmware|--wlan-station-us firmware session|--wlan-repeat-us firmware session|--wlan-compare-us firmware session|--wlan-spare-us firmware session|--wlan-interleave-us firmware session|--wlan-depart-us firmware session|--wlan-joined-us firmware session] linux-source new-build-dir stock-audit.json new-boot.img" >&2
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
if (( version >= 11 || usb_rndis )); then
    python3 -IB "$root/tools/shiba_ram_radio.py" --check "$2" "$output"
fi
mkdir -m700 -- "$2"
cd "$2"
mkdir -p out/usr
cat "$src/config" "$src/watchdog-$profile.config" >seed
if (( usb_udc )); then
    cat "$src/usb-udc.config" >>seed
    if (( usb_touch_wake )); then
        cat "$src/usb-touch-wake.config" >>seed
    else
        cat "$src/no-usb-debug.config" >>seed
    fi
    if (( !usb_tcpm )); then cat "$src/no-usb-tcpm.config" >>seed; fi
    if (( usb_loopback )); then
        cat "$src/usb-loopback.config" >>seed
    elif (( usb_rndis )); then
        cat "$src/usb-rndis.config" >>seed
    else
        cat "$src/no-usb-loopback.config" >>seed
    fi
else
    cat "$src/no-usb.config" >>seed
fi
if (( version >= 10 )); then
    driver_profile=bcm4398-ram-source
    if (( version >= 11 )); then
        driver_profile=bcm4398-ram-radio
        regdb=$(nix build --no-link --no-write-lock-file --print-out-paths \
            "$root#packages.aarch64-linux.shiba-wireless-regdb")
        options+=("$firmware")
        if (( version >= 12 )); then
            driver_profile=bcm4398-ram-station
            tools=$(nix build --no-link --no-write-lock-file --print-out-paths \
                "$root#packages.aarch64-linux.shiba-station")
            station=(--station "$tools" "$session")
            options+=("$session" --station-tools "$tools")
        fi
        options+=(--regdb "$regdb")
    fi
    # Patch a clean snapshot. Never add driver files to the caller's checkout.
    git -C "$linux" diff --quiet HEAD -- || { echo "Commit kernel changes first" >&2; exit 1; }
    driver=$(nix build --no-link --no-write-lock-file --print-out-paths "$root#$driver_profile")
    mkdir linux
    git -C "$linux" archive --format=tar HEAD | tar -xf - -C linux
    patch -d linux --batch --fuzz=0 -p1 < "$root/pkgs/bcm4398/integration.patch"
    target=linux/drivers/net/wireless/broadcom/bcm4398
    test ! -e "$target"
    cp -r "$driver" "$target"
    if (( version == 17 || version == 18 )); then
        # Instrument only the private build copy. Keep the Nix driver and
        # other station profiles unchanged.
        chmod u+w "$target"
        patch -d "$target" --batch --fuzz=0 -p1 < "$root/pkgs/bcm4398/shiba-ram-depart.patch"
        if (( version == 18 )); then
            patch -d "$target" --batch --fuzz=0 -p1 < "$root/pkgs/bcm4398/shiba-ram-joined.patch"
        fi
    fi
    linux=$PWD/linux
    # The vendor Kbuild otherwise prefixes an absolute $(src) twice with O=.
    kernel_flags=("BCMDHD_ROOT=$linux/drivers/net/wireless/broadcom/bcm4398")
    cat "$src/wlan-client.config" >>seed
    if (( version >= 12 )); then
        cat "$src/wlan-station.config" >>seed
        if (( version >= 13 )); then
            cat "$src/wlan-repeat.config" >>seed
        fi
        if (( version == 14 || version == 15 )); then
            echo 'CONFIG_SHIBA_RAM_WLAN_COMPARE=y' >>seed
            echo '# CONFIG_SLUB_DEBUG is not set' >>seed
        fi
        if (( version == 15 )); then
            echo 'CONFIG_SHIBA_RAM_WLAN_SPARE=y' >>seed
        elif (( version >= 16 )); then
            cat "$src/wlan-interleave.config" >>seed
        fi
    else
        cat "$src/wlan-no-ip.config" >>seed
    fi
    if (( version >= 11 )); then
        cat "$src/wlan-radio.config" >>seed
    else
        cat "$src/wlan-attach.config" >>seed
    fi
elif (( !usb_rndis )); then
    cat "$src/no-net.config" >>seed
fi
if (( version >= 7 )); then
    cat "$src/wlan.config" >>seed
    if (( version >= 8 )); then
        echo 'CONFIG_SHIBA_RAM_WLAN_RESTART=y' >>seed
    fi
    if (( version == 9 )); then
        cat "$src/wlan-resources.config" >>seed
    fi
else
    cat "$src/no-pci.config" >>seed
fi
if (( version >= 3 )); then
    python3 -IB "$root/tests/pinctrl-zuma.py" "$linux" --self-test
    python3 -IB "$root/tools/shiba-ram-pins.py" >pin-map.inc
    cat "$src/pinctrl.config" >>seed
    if (( spi_host )); then
        cat "$src/spi-host.config" >>seed
        if (( touch_input )); then
            cat "$src/touch-input.config" >>seed
        else
            cat "$src/no-touch-input.config" >>seed
        fi
        if (( acpm_read )); then cat "$src/acpm.config" >>seed; fi
        if (( acpm_mfd )); then cat "$src/acpm-mfd.config" >>seed; fi
        if (( touch_rails )); then cat "$src/touch-rails.config" >>seed; fi
        if (( touch_provider )); then cat "$src/touch-provider.config" >>seed; fi
        if (( touch_consumer )); then cat "$src/touch-consumer.config" >>seed; fi
        if (( touch_reset )); then cat "$src/touch-reset.config" >>seed; fi
        if (( touch_power )); then cat "$src/touch-power.config" >>seed; fi
        if (( touch_release )); then cat "$src/touch-release.config" >>seed; fi
        if (( touch_identity )); then cat "$src/touch-identity.config" >>seed; fi
        if (( touch_irq )); then cat "$src/touch-irq.config" >>seed; fi
        if (( touch_power_wake )); then cat "$src/touch-power-wake.config" >>seed; fi
    else
        cat "$src/no-spi.config" >>seed
    fi
    if (( display )); then
        cat "$src/display.config" >>seed
    elif (( !usb_tcpm )); then
        cat "$src/no-i2c.config" >>seed
    fi
    if (( usb_tcpm )); then
        cat "$src/usb-tcpm.config" >>seed
        if (( usb_managed )); then
            cat "$src/usb-managed.config" >>seed
        elif (( !usb_touch_wake )) && grep -q '^config SHIBA_RAM_USB_MANAGED$' "$linux/drivers/soc/samsung/Kconfig"; then
            cat "$src/no-usb-managed.config" >>seed
        fi
    fi
    if (( side_keys )); then
        cat "$src/side-keys.config" >>seed
    else
        cat "$src/no-input.config" >>seed
    fi
fi
if (( version >= 4 )); then
    cat "$src/ufs.config" >>seed
    if (( version >= 5 )); then
        echo 'CONFIG_SHIBA_RAM_UFS_HIBERN8=y' >>seed
    fi
    if (( version >= 6 )); then
        echo 'CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP=y' >>seed
    fi
else
    cat "$src/no-block.config" >>seed
fi
profile_id=$version
if (( usb_udc )); then profile_id=36; fi
if (( usb_loopback )); then profile_id=37; fi
if (( usb_rndis )); then profile_id=38; fi
if (( usb_tcpm )); then profile_id=39; fi
if (( usb_replug )); then profile_id=40; fi
if (( usb_managed )); then profile_id=41; fi
if (( side_keys )); then
    profile_id=19
    if (( power_wake )); then
        profile_id=20
        if (( version == 6 )); then profile_id=21; fi
        if (( display )); then profile_id=22; fi
        if (( spi_host )); then profile_id=23; fi
        if (( acpm_read )); then profile_id=24; fi
        if (( acpm_mfd )); then profile_id=25; fi
        if (( touch_rails )); then profile_id=26; fi
        if (( touch_provider )); then profile_id=27; fi
        if (( touch_consumer )); then profile_id=28; fi
        if (( touch_reset )); then profile_id=29; fi
        if (( touch_power )); then profile_id=30; fi
        if (( touch_release )); then profile_id=31; fi
        if (( touch_identity )); then profile_id=32; fi
        if (( touch_irq )); then profile_id=33; fi
        if (( touch_input )); then profile_id=34; fi
        if (( touch_power_wake )); then profile_id=35; fi
        echo CONFIG_SHIBA_RAM_KEY_WAKE=y >>seed
    fi
fi
if (( usb_touch_wake )); then
    profile_id=42
    # The SPI and display fragments share clock and I2C settings with TCPM.
    awk '!seen[$0]++' seed >seed.unique
    mv seed.unique seed
fi
printf 'CONFIG_LOCALVERSION="-shiba-ram-sleep%s"\n' "$profile_id" >>seed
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
"$cc" -Wall -Wextra -Werror -Os -s -static "${static[@]}" "${defines[@]}" "$src/init.c" -o init
touch -d @0 init
if (( version >= 11 )); then
    export TMPDIR=$PWD
    python3 -IB "$root/tools/shiba_ram_radio.py" --stage "$firmware" "$regdb" "${station[@]}"
elif (( usb_rndis )); then
    {
        cat "$src/files"
        python3 -IB "$root/tools/shiba_ram_rndis.py" files "$session"
    } | ./gen_init_cpio -t 0 - >out/usr/shiba-sleep.cpio
else
    ./gen_init_cpio -t 0 "$src/files" >out/usr/shiba-sleep.cpio
fi
kernel=(make -C "$linux" "O=$PWD/out" "-j${JOBS:-4}" "${kernel_flags[@]}")
"${kernel[@]}" KCONFIG_ALLCONFIG="$PWD/seed" allnoconfig
python3 -IB "$root/pkgs/kernel/verify-config.py" seed out/.config
cp out/.config baseline
"${kernel[@]}" olddefconfig
cmp baseline out/.config
"${kernel[@]}" CFLAGS_shiba-ram-s2idle.o=-Werror CFLAGS_shiba-boot-wdt-handoff.o=-Werror \
    CFLAGS_shiba-watchdog-core.o=-Werror CFLAGS_s3c2410_wdt.o=-Werror \
    CFLAGS_pinctrl-samsung.o=-Werror CFLAGS_shiba-ufs-handoff.o=-Werror \
    CFLAGS_ufshcd.o=-Werror CFLAGS_ufs-sysfs.o=-Werror CFLAGS_shiba-wlan-pcie-snapshot.o=-Werror Image
cmp baseline out/.config
python3 -IB "$root/tools/shiba-ram-sleep.py" --build out --init init \
    "${options[@]}" --audit "$audit" --output "$output" >pack.json
if (( version >= 11 )); then
    echo "Private firmware image verified. Keep the image, build tree and pack.json private."
elif (( usb_rndis )); then
    echo "Private USB session image verified. Keep the image, build tree and pack.json private."
else
    cat pack.json
fi

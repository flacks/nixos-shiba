#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# On the paired handset only, after the host verifies the USB trial image.
# Keep the current Phosh session locked. No radio, system sleep or flash.
set -euo pipefail
umask 077
[[ $EUID == 0 && $(uname -r) == 7.3.11-shiba-mobile-root1 ]]
scsi=0
prepare=0
devpm=0
late=0
noirq=0
callbacks=0
irq_timer=0
idle_loop=0
power_wake=0
idle_cycles=0
thaw_pcie=0
thaw_wifi=0
wifi_resume=0
wifi_resume_power=0
wifi_cycle=
wifi_endurance=0
wifi_unplugged=0
meter=0
meter_long=0
ticks=0
tickless=0
domains=0
rail_meter=
observe_reload=0
power_irq=
if (($#)); then
    if [[ $1 == --wifi-unplugged || $1 == --wifi-callbacks-unplugged ||
          $1 == --wifi-callbacks-unplugged-power || $1 == --wifi-meter || $1 == --wifi-meter-long ||
          $1 == --wifi-ticks || $1 == --wifi-domains || $1 == --wifi-gpu-meter || $1 == --wifi-main-meter ]]; then
        [[ $# == 3 && $3 == --observe-reload && $2 =~ ^[123]$ ]]
        if [[ $1 == --wifi-gpu-meter ]]; then rail_meter=gpu; fi
        if [[ $1 == --wifi-main-meter ]]; then rail_meter=main; fi
        if [[ $1 == --wifi-domains || -n $rail_meter ]]; then domains=1; fi
        if [[ $1 == --wifi-ticks ]] || ((domains)); then ticks=1; fi
        if [[ $1 == --wifi-meter-long ]] || ((ticks)); then meter_long=1; fi
        if [[ $1 == --wifi-meter ]] || ((meter_long)); then meter=1; callbacks=1; fi
        wifi_cycle=$2
        wifi_unplugged=1
        observe_reload=1
    elif [[ $1 == --wifi-endurance ]]; then
        [[ $# == 3 && $3 == --observe-reload && $2 =~ ^([1-9]|[12][0-9]|30)$ ]]
        wifi_cycle=$2
        wifi_endurance=1
        observe_reload=1
    elif [[ $1 == --wifi-callbacks-power ]]; then
        [[ $# == 3 && $2 == 1 && $3 == --observe-reload ]]
        wifi_cycle=1
        observe_reload=1
    elif [[ $1 == --wifi-cycles || $1 == --wifi-cycles-power || $1 == --wifi-callbacks ]]; then
        if [[ $# == 3 && $3 == --observe-reload ]]; then
            observe_reload=1
        else
            [[ $# == 2 ]]
        fi
        [[ $2 =~ ^[123]$ ]]
        [[ $1 != --wifi-cycles-power || $2 == 1 ]]
        wifi_cycle=$2
    else
        [[ $# == 1 ]]
    fi
    case $1 in
        --thaw-wifi) thaw_wifi=1 ;&
        --thaw-pcie) thaw_pcie=1 ;&
        --idle-cycles|--wifi-resume|--wifi-resume-power|--wifi-cycles|--wifi-cycles-power|\
        --wifi-endurance|--wifi-unplugged|--wifi-callbacks|--wifi-callbacks-power|\
        --wifi-callbacks-unplugged|--wifi-callbacks-unplugged-power|--wifi-meter|--wifi-meter-long|\
        --wifi-ticks|--wifi-domains|--wifi-gpu-meter|--wifi-main-meter)
            if [[ $1 == --wifi-*-power ]]; then wifi_resume_power=1; fi
            if [[ $1 == --wifi-* ]]; then wifi_resume=1; fi
            idle_cycles=1 ;&
        --power-wake) power_wake=1 ;&
        --idle-loop|--callbacks-idle) idle_loop=1 ;&
        --irq-timer) irq_timer=1 ;&
        --callbacks|--noirq)
            if [[ $1 == --callbacks || $1 == --callbacks-idle || $1 == --wifi-callbacks* ]]; then callbacks=1; fi
            noirq=1 ;&
        --late) late=1 ;&
        --devpm) devpm=1 ;&
        --prepare) prepare=1 ;&
        --scsi) scsi=1 ;;
        *) exit 1 ;;
    esac
fi
first_cycle=${wifi_cycle:-1}
[[ $(tr ' ' '\n' </proc/cmdline | grep '^shiba\.phosh_freezer=') == shiba.phosh_freezer=1 ]]
[[ $(tr ' ' '\n' </proc/cmdline | grep '^shiba\.storage_follow=') == shiba.storage_follow=7 ]]
grep -Fw 'systemd.mask=shiba-wifi-boot.service' /proc/cmdline >/dev/null
config=$(zcat /proc/config.gz)
if ((ticks)); then
    for setting in SHIBA_PHOSH_TICK_TEST NO_HZ_IDLE NO_HZ_COMMON TICK_ONESHOT; do
        [[ $(grep "^CONFIG_$setting=" <<<"$config") == "CONFIG_$setting=y" ]]
    done
    [[ $(grep '^CONFIG_HZ=' <<<"$config") == CONFIG_HZ=250 ]]
    if grep -Eq '^CONFIG_(HZ_PERIODIC|NO_HZ_FULL)=' <<<"$config"; then exit 1; fi
    case $(awk '{
        for (i=1; i<=NF; i++) {
            if ($i=="--") init_args=1
            if ($i ~ /^"*nohz(=|$)/) print init_args ? "invalid" : $i
        }
    }' /proc/cmdline) in
        nohz=on) tickless=1 ;;
        nohz=off) tickless=0 ;;
        *) exit 1 ;;
    esac
elif grep -q '^CONFIG_SHIBA_PHOSH_TICK_TEST=' <<<"$config"; then
    exit 1
fi
if ((domains)); then
    ((tickless))
    [[ $(grep '^CONFIG_SHIBA_PHOSH_DOMAIN_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_DOMAIN_TEST=y ]]
elif grep -q '^CONFIG_SHIBA_PHOSH_DOMAIN_TEST=' <<<"$config"; then
    exit 1
fi
for source in gpu main; do
    setting="CONFIG_SHIBA_PHOSH_${source^^}_METER_TEST"
    if [[ $rail_meter == "$source" ]]; then
        [[ $(grep "^$setting=" <<<"$config") == "$setting=y" ]]
    elif grep -q "^$setting=" <<<"$config"; then
        exit 1
    fi
done
if ((meter_long)); then
    [[ $(grep '^CONFIG_SHIBA_PHOSH_METER_LONG_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_METER_LONG_TEST=y ]]
elif grep -q '^CONFIG_SHIBA_PHOSH_METER_LONG_TEST=' <<<"$config"; then
    exit 1
fi
if ((meter)); then
    for setting in SHIBA_PHOSH_METER_TEST SHIBA_MAX77759_AUTO SHIBA_MAX77759_GAUGE BATTERY_MAX17042; do
        [[ $(grep "^CONFIG_$setting=" <<<"$config") == "CONFIG_$setting=y" ]]
    done
elif grep -q '^CONFIG_SHIBA_PHOSH_METER_TEST=' <<<"$config"; then
    exit 1
fi
if ((scsi)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_scsi(=|$)') == shiba.phosh_scsi=1 ]]
    grep -Fxq 'CONFIG_SHIBA_PHOSH_SCSI_TEST=y' <<<"$config"
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_scsi(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_SCSI_TEST=' <<<"$config"; then
    exit 1
fi
if ((prepare)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_prepare(=|$)') == shiba.phosh_prepare=1 ]]
    grep -Fxq 'CONFIG_SHIBA_PHOSH_PREPARE_TEST=y' <<<"$config"
    grep -Fxq 'CONFIG_PM_SLEEP=y' <<<"$config"
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_prepare(=|$)' >/dev/null ||
     grep -Eq '^CONFIG_(SHIBA_PHOSH_PREPARE_TEST|PM_SLEEP)=' <<<"$config"; then
    exit 1
fi
if ((devpm)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_devpm(=|$)') == shiba.phosh_devpm=1 ]]
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^pm[-_]async(=|$)') == pm_async=off ]]
    grep -Fxq 'CONFIG_SHIBA_PHOSH_DEVPM_TEST=y' <<<"$config"
elif tr ' ' '\n' </proc/cmdline | grep -E '^(shiba\.phosh_devpm|pm[-_]async)(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_DEVPM_TEST=' <<<"$config"; then
    exit 1
fi
if ((late)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_late(=|$)') == shiba.phosh_late=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_LATE_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_LATE_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_late(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_LATE_TEST=' <<<"$config"; then
    exit 1
fi
if ((noirq)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_noirq(=|$)') == shiba.phosh_noirq=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_NOIRQ_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_NOIRQ_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_noirq(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_NOIRQ_TEST=' <<<"$config"; then
    exit 1
fi
if ((callbacks)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_callbacks(=|$)') == shiba.phosh_callbacks=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_callbacks(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_CALLBACKS_TEST=' <<<"$config"; then
    exit 1
fi
if ((irq_timer)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_irq_timer(=|$)') == shiba.phosh_irq_timer=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_irq_timer(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST=' <<<"$config"; then
    exit 1
fi
if ((idle_loop)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_idle_loop(=|$)') == shiba.phosh_idle_loop=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_idle_loop(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST=' <<<"$config"; then
    exit 1
fi
if ((power_wake)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_power_wake(=|$)') == shiba.phosh_power_wake=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_power_wake(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST=' <<<"$config"; then
    exit 1
fi
if ((idle_cycles)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_idle_cycles(=|$)') == shiba.phosh_idle_cycles=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_idle_cycles(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST=' <<<"$config"; then
    exit 1
fi
if ((thaw_pcie)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_thaw_pcie(=|$)') == shiba.phosh_thaw_pcie=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=y ]]
    grep -Fxq 'CONFIG_SHIBA_WLAN_MSI=y' <<<"$config"
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_thaw_pcie(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST=' <<<"$config"; then
    exit 1
fi
if ((thaw_wifi)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_thaw_wifi(=|$)') == shiba.phosh_thaw_wifi=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=y ]]
    [[ ! -e /run/shiba-phosh-thawed && ! -L /run/shiba-phosh-thawed ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_thaw_wifi(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST=' <<<"$config"; then
    exit 1
fi
if ((wifi_resume)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_resume(=|$)') == shiba.phosh_wifi_resume=1 ]]
    for setting in SHIBA_PHOSH_WIFI_RESUME_TEST SHIBA_WLAN_AWAKE_TEST SHIBA_WLAN_MSI; do
        [[ $(grep "^CONFIG_$setting=" <<<"$config") == "CONFIG_$setting=y" ]]
    done
    [[ ! -e /run/shiba-phosh-thawed && ! -L /run/shiba-phosh-thawed ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_resume(=|$)' >/dev/null ||
     grep -Eq '^CONFIG_(SHIBA_PHOSH_WIFI_RESUME_TEST|SHIBA_WLAN_AWAKE_TEST)=' <<<"$config"; then
    exit 1
fi
if [[ -n $wifi_cycle ]]; then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_cycles(=|$)') == shiba.phosh_wifi_cycles=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_cycles(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST=' <<<"$config"; then
    exit 1
fi
if ((wifi_endurance)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_endurance(=|$)') == shiba.phosh_wifi_endurance=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_endurance(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST=' <<<"$config"; then
    exit 1
fi
if ((wifi_unplugged)); then
    [[ $(tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_unplugged(=|$)') == shiba.phosh_wifi_unplugged=1 ]]
    [[ $(grep '^CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=' <<<"$config") == CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=y ]]
elif tr ' ' '\n' </proc/cmdline | grep -E '^shiba\.phosh_wifi_unplugged(=|$)' >/dev/null ||
     grep -q '^CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST=' <<<"$config"; then
    exit 1
fi
if ((wifi_endurance || wifi_unplugged)); then
    # Keep the full wake history even when the bootloader requests 1024K.
    [[ $(grep '^CONFIG_LOG_BUF_SHIFT=' <<<"$config") == CONFIG_LOG_BUF_SHIFT=22 ]]
fi
for setting in FREEZER SHIBA_PHOSH_FREEZER_TEST SHIBA_UFS_FREEZER_TEST SHIBA_WDT_DIAGNOSTICS; do
    grep -Fxq "CONFIG_$setting=y" <<<"$config"
done
if grep -Eq '^CONFIG_(SUSPEND|PM_SLEEP_SMP|HOTPLUG_CPU|HIBERNATION|HIBERNATE_CALLBACKS|SHIBA_WLAN_FREEZER_TEST)=' <<<"$config"; then
    exit 1
fi
port=/sys/bus/platform/devices/13120000.pcie
driver=/sys/bus/platform/drivers/shiba-wlan-host
endpoint=$port/freezer_test
limit=/sys/power/pm_freeze_timeout
wd=/sys/class/watchdog/watchdog0
[[ -w $limit && $(<"$limit") == 20000 ]]
user=$(systemctl show phosh.service -p User --value)
uid=$(id -u -- "$user")
((uid > 0))
session=$(loginctl list-sessions --no-legend | awk -v id="$uid" '$2==id && $4=="seat0" {print $1}')
[[ $session =~ ^[[:alnum:]]+$ ]]
user_cmd=(runuser -u "$user" -- env XDG_RUNTIME_DIR="/run/user/$uid")
screensaver() {
    "${user_cmd[@]}" busctl --address="unix:path=/run/user/$uid/bus" call \
        org.gnome.ScreenSaver /org/gnome/ScreenSaver org.gnome.ScreenSaver "$@"
}
panel_mode() {
    local mode
    mode=$("${user_cmd[@]}" busctl --address="unix:path=/run/user/$uid/bus" get-property \
        org.gnome.Mutter.DisplayConfig /org/gnome/Mutter/DisplayConfig org.gnome.Mutter.DisplayConfig PowerSaveMode)
    [[ $mode == "i $1" ]]
}
panel_set() {
    "${user_cmd[@]}" busctl --address="unix:path=/run/user/$uid/bus" set-property \
        org.gnome.Mutter.DisplayConfig /org/gnome/Mutter/DisplayConfig org.gnome.Mutter.DisplayConfig PowerSaveMode i "$1"
}
light_lock() {
    panel_set 0
    sleep 1
    panel_mode 0
    check_lock
}
lock_time() {
    local result
    result=$(screensaver GetActiveTime) || return 1
    [[ $result =~ ^u\ ([1-9][0-9]*)$ ]] || return 1
    echo "${BASH_REMATCH[1]}"
}
check_lock() {
    local current
    current=$(lock_time) || return 1
    ((current >= locked && current - locked + 2 >= SECONDS - started))
}
power_key() {
    local locks action pin found=0
    locks=$(busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager BlockInhibited)
    [[ $locks =~ [\":]handle-power-key[\":] ]]
    for action in /sys/kernel/irq/*/actions; do
        [[ $(<"$action") == 'gpio-keys: KEY_POWER' ]] || continue
        pin=${action%/*}
        [[ $(<"$pin/chip_name") == gpa4 && $(<"$pin/hwirq") == 0 ]]
        [[ -z $power_irq || $power_irq == "${pin##*/}" ]]
        power_irq=${pin##*/}
        [[ $power_irq =~ ^[1-9][0-9]*$ ]]
        ((++found))
    done
    ((found == 1))
}
power_count() {
    awk -v irq="$power_irq" '/gpio-keys: KEY_POWER$/ {
        seen++
        if ($1 != irq ":") bad=1
        for (i=2; i<=10; i++) {
            if ($i !~ /^[0-9]+$/) bad=1
            total+=$i
        }
    } END {if (bad || seen!=1) exit 1; printf "%.0f\n", total}' /proc/interrupts
}
# Check each numbered wake against the physical IRQ. A press after the
# fallback can increment the IRQ count without having woken the system.
wifi_wakes() {
    if ((callbacks)); then
        callback_report "$1"
        return
    fi
    dmesg --kernel --notime --color=never | awk -v irq="$power_irq" -v expected="$1" \
        -v key="$wifi_resume_power" -v prior="$((first_cycle-1))" -v timer_only="$((wifi_endurance || wifi_unplugged))" '
        /phosh idle cycle=/ {
            if (started != seen || (prior && restarts != started)) bad=1
            started++
            if ($0 != "shiba-wlan-host 13120000.pcie: phosh idle cycle=" started " begin") bad=1
        }
        /shiba-dpm: power_irq=/ {
            seen++
            timer=!(key && seen==1)
            # Only the wired three-cycle profile permits a physical first wake.
            if (!timer_only && prior && seen==1) timer=($5=="fallback=1")
            if (started!=seen || NF!=7 || $1!="PM:" || $2!="shiba-dpm:" ||
                $3!="power_irq=" irq || $4!="entered=1" || $5!="fallback=" timer ||
                $6!~/^returned_us=[1-9][0-9]*$/ || $7!="masked=13") bad=1
            split($6, t, "=")
            if (timer ? (t[2]<7000000 || t[2]>=7500000) : (t[2]<250000 || t[2]>=7000000)) bad=1
        }
        /phosh Wi-Fi restart/ {
            restarts++
            if (restarts!=seen || seen!=started ||
                $0!="shiba-wlan-host 13120000.pcie: phosh Wi-Fi restart after thaw") bad=1
        }
        END {exit bad || started!=expected || seen!=expected || restarts!=prior}'
}
scsi_inventory() {
    local bus=/sys/bus/scsi class=/sys/class/scsi_disk lun dev disk
    local disks=(sda sdb sdc sdd)
    local devices=("$bus"/devices/*) entries=("$class"/*)
    # One host, one target, four disks and three well-known LUNs.
    [[ ${#devices[@]} == 9 && ${#entries[@]} == 4 ]]
    [[ -d $bus/devices/host0 && -d $bus/devices/target0:0:0 ]]
    for lun in 0 1 2 3 49456 49476 49488; do
        dev=$bus/devices/0:0:0:$lun
        [[ $(<"$dev/state") == running && $(<"$dev/power/runtime_status") == active ]]
        case $lun in
            49456|49476) [[ ! -e $dev/driver && ! -L $dev/driver ]] ;;
            49488) [[ $dev/driver -ef $bus/drivers/ufs_device_wlun ]] ;;
            *)
                disk=$class/0:0:0:$lun
                [[ $dev/driver -ef $bus/drivers/sd && $disk/device -ef $dev ]]
                [[ /sys/class/block/${disks[lun]}/device -ef $dev ]]
                [[ $(<"$disk/cache_type") == 'write through' && $(<"$disk/manage_system_start_stop") == 0 ]]
                ;;
        esac
    done
}
unplugged_snapshot=
unplugged_link() {
    local udc=$1 tcpc=$2 sample=$3 speed status
    local path='^switch=0x00 role=0x0a bc_ctrl=0x81 bc_status=0x([0-9a-f]{2})$'
    # With fixed Rd/Rd, only TCPC_CC_STATUS_TOGGLING may vary on open CC pins.
    local open='^cc=0x[13]0 power=0x08 detect=1 present=0$'
    # Preserve the same managing controller, IRQ and event counts from
    # the first preflight through the last check before radio restart.
    [[ -z $unplugged_snapshot || $unplugged_snapshot == "$tcpc $sample" ]]
    unplugged_snapshot="$tcpc $sample"
    speed=$(<"$udc/current_speed")
    [[ $(<"$udc/state") == 'not attached' && ( $speed == UNKNOWN || $speed == high-speed ) ]]
    [[ $(</sys/bus/platform/devices/11210000.usb/power/runtime_status) == active ]]
    [[ $(</sys/class/net/usb0/carrier) == 0 && -d /sys/class/typec/port0 &&
       ! -e /sys/class/typec/port0-partner && ! -L /sys/class/typec/port0-partner ]]
    # Match the detached MAX77759 path and bracket its reads with the
    # physical CC/VBUS levels. Reject a cable event during these checks.
    status=$(<"$tcpc/status")
    [[ $status =~ $open && $(<"$tcpc/data_path") =~ $path ]]
    (( (16#${BASH_REMATCH[1]} & 0x43) == 0 ))
    [[ $(<"$tcpc/status") == "$status" && $(<"$tcpc/link") == "$sample" ]]
}
callback_inventory() {
    local base=/sys/bus/platform item dev count=0
    # Both directions of each binding must match, including the two USI parents.
    for item in "$base"/drivers/{exynos-pmu,exynos5-hsi2c,exynos-usi,simple-pm-bus}/*; do
        [[ -L $item && ${item##*/} != module ]] || continue
        dev=$base/devices/${item##*/}
        [[ $item -ef $dev && $dev/driver -ef ${item%/*} ]]
        case ${item#"$base"/drivers/} in
            exynos-pmu/15460000.system-controller|exynos5-hsi2c/10cb0000.i2c|\
            exynos-usi/10cb00c0.usi|exynos-usi/111d00c0.usi) ;;
            simple-pm-bus/amba|simple-pm-bus/odm|simple-pm-bus/shiba-ufs-handoff|simple-pm-bus/shiba-usb-handoff)
                [[ $(<"$dev/driver_override") == '(null)' && $(<"$dev/power/runtime_status") == unsupported ]] ;;
            *) return 1 ;;
        esac
        ((++count))
    done
    ((count == 8))
}
callback_report() {
    # Each completed earlier Wi-Fi cycle must end in a radio restart.
    # The current cycle stops just before the worker is allowed to restart it.
    dmesg --kernel --notime --color=never | awk -v expected="$1" -v idle="$idle_loop" \
        -v radio="$wifi_resume" -v prior="$((first_cycle-1))" -v power="$power_irq" \
        -v key="$wifi_resume_power" -v unplugged="$wifi_unplugged" -v meter="$meter" \
        -v extended="$meter_long" -v countdown="${2:-0}" -v ticks="$ticks" -v tickless="$tickless" \
        -v domains="$domains" -v rail_meter="$rail_meter" '
        BEGIN {step = initial = radio ? "begin" : (idle ? "timer" : "callbacks")}
        function in_window(start, finish, limit) {
            return start ~ /^[1-9][0-9]*$/ && finish ~ /^[1-9][0-9]*$/ &&
                   start>=200000 && start<=finish && finish<limit
        }
        radio && /phosh idle cycle=/ {
            if (step!="begin" || $0!="shiba-wlan-host 13120000.pcie: phosh idle cycle=" (completed+1) " begin") bad=1
            step=meter ? "before" : "timer"
        }
        /shiba-meter:/ {
            if (!meter || (step!="before" && step!="resume" && step!="tail") ||
                $2!="phase=" step ||
                $0 !~ /^shiba-meter: phase=[a-z]+ current_ua=(0|-?[1-9][0-9]*) avg_ua=(0|-?[1-9][0-9]*) voltage_uv=[1-9][0-9]* elapsed_us=[1-9][0-9]*$/) bad=1
            split($3, cur, "="); split($4, avg, "="); split($5, v, "="); split($6, dt, "=")
            if (cur[2]<-10000000 || cur[2]>10000000 || avg[2]<-10000000 || avg[2]>10000000 ||
                v[2]<3000000 || v[2]>4600000 || dt[2]>100000) bad=1
            step=step=="before" ? "timer" : step=="resume" ? "tail" : extended ? "cl0" : completed<=prior ? "restart" : "done"
        }
        /shiba-cl0: pre-thaw/ {
            if (step!="cl0" || $0 !~ /^s3c2410-wdt 10060000\.watchdog_cl0: shiba-cl0: pre-thaw left=(3[1-9]|4[01])$/) bad=1
            split($5, pre, "=")
            step=completed<=prior ? "restart" : "done"
        }
        /shiba-dpm: timer_ms=/ {
            split($4, f, "="); split($5, t, "="); split($6, irq, "=")
            if (step!="timer" || !in_window(f[2], t[2], 500000) || irq[2] !~ /^[1-9][0-9]*$/ ||
                irq[2]<3 || irq[2]>65535 || (radio && irq[2]!=13) ||
                $0 != "PM: shiba-dpm: timer_ms=200 fired_us=" f[2] " completed_us=" t[2] " still_masked=" irq[2]) bad=1
            waits_us=t[2]
            step="idle"
        }
        /shiba-dpm: idle_ms=/ {
            split($4, f, "="); split($5, t, "=")
            if (step!="idle" || !in_window(f[2], t[2], 420000) ||
                $0 != "PM: shiba-dpm: idle_ms=200 fired_us=" f[2] " returned_us=" t[2] " entered=1 fallback=0 masked=" irq[2]) bad=1
            waits_us+=t[2]
            step=radio ? "power" : "callbacks"
        }
        /shiba-dpm: power_irq=/ {
            split($6, t, "=")
            # On battery the mode specifies the first wake even in rounds 2/3.
            timer = completed || (prior && !unplugged ? $5=="fallback=1" : !key)
            wait_us = extended ? 18000000 : meter ? 10000000 : 7000000
            margin = extended ? 2500000 : 500000
            if (step!="power" || !in_window(timer ? wait_us : 250000, t[2], timer ? wait_us+margin : wait_us) ||
                $0 != "PM: shiba-dpm: power_irq=" power " entered=1 fallback=" timer " returned_us=" t[2] " masked=13") bad=1
            waits_us+=t[2]
            step=ticks ? "ticks" : "callbacks"
            power_line=NR
        }
        /shiba-dpm: tickless=/ {
            if (step!="ticks" || $0 !~ /^PM: shiba-dpm: tickless=[01] arch_timer_irqs=[0-9,]+$/ ||
                $3!="tickless=" tickless) bad=1
            split($4, raw, "=")
            if (split(raw[2], cpu, ",")!=9) bad=1
            total=0
            for (i=1; i<=9; i++) {
                if (cpu[i] !~ /^(0|[1-9][0-9]*)$/) bad=1
                total+=cpu[i]
                # Periodic counts can straddle a tick at either edge.
                error=cpu[i]*1000000 - t[2]*250
                if (tickless ? cpu[i]*1000000>260*t[2] : error < -5000000 || error > 5000000) bad=1
            }
            if (!total || (tickless && total*1000000>=2250*t[2])) bad=1
            if (domains && NR!=power_line+1) bad=1
            step=domains ? "domains" : "callbacks"
        }
        /shiba-dpm: domains/ {
            if (step!="domains" || NR!=power_line+2 ||
                $0 !~ /^PM: shiba-dpm: domains=[0-9a-f]{2}(,[0-9a-f]{2}){4}$/) bad=1
            step="callbacks"
        }
        /shiba-callbacks:/ {
            if (domains && NR!=power_line+3) bad=1
            if (step!="callbacks" || $0 != "PM: shiba-callbacks: pmu=1/1 i2c=1/1 usi=2 buses=4/4") bad=1
            step="counts"
        }
        /shiba-dpm: noirq=/ {
            split($3, n, "=")
            if (step!="counts" || n[2] !~ /^[1-9][0-9]*$/ ||
                $0 != "PM: shiba-dpm: noirq=" n[2] " restored=" n[2] " suspend_noirq=6 resume_noirq=8") bad=1
            completed++
            step=idle ? "irqs" : "done"
        }
        idle && /shiba-dpm: irqs=/ {
            if (step!="irqs" || $0 != "PM: shiba-dpm: irqs=" irq[2] " masked=" irq[2] " unmasked=" irq[2]) bad=1
            step=rail_meter ? "scsi" : meter ? "resume" : completed<=prior ? "restart" : "done"
        }
        rail_meter && /shiba-ufs: scsi bus/ {
            if (step!="scsi" || $0!="shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1") bad=1
            step="rails"
        }
        /shiba-dpm: (gpu|main)_meter/ {
            split($3, raw, "=")
            if (step!="rails" || $0 !~ /^PM: shiba-dpm: (gpu|main)_meter=[0-9,]+$/ ||
                raw[1]!=rail_meter "_meter") bad=1
            fields=rail_meter=="main" ? 6 : 5
            if (split(raw[2], rail, ",")!=fields) bad=1
            for (i=1; i<=fields; i++)
                if (rail[i] !~ /^(0|[1-9][0-9]{0,12})$/ || rail[i]>=2199023255552) bad=1
            # At 125 Hz each sample spans 8000 us. Allow 5% clock error.
            delta=(rail[2]*8000 - rail[1])*20
            if (rail[1]<17000000 || rail[1]>23000000 || rail[1]<waits_us ||
                delta < -rail[1] || delta > rail[1]) bad=1
            # Require AoC for the GPU meter and both MIF and VDD_INT for the main meter.
            if (!rail[5] || (rail_meter=="main" && !rail[3])) bad=1
            rail_line=NR
            step="prepared"
        }
        rail_meter && /shiba-dpm: prepared=/ {
            split($3, devices, "="); split($5, down, "="); split($6, up, "=")
            if (step!="prepared" || NR!=rail_line+1 || devices[2] !~ /^[1-9][0-9]{0,4}$/ ||
                down[2] !~ /^[1-9][0-9]{0,4}$/ || up[2] !~ /^[1-9][0-9]{0,4}$/ ||
                devices[2]>65535 || down[2]>devices[2] || up[2]>devices[2] ||
                $0!="PM: shiba-dpm: prepared=" devices[2] " completed=" devices[2] " prepare_calls=" down[2] " complete_calls=" up[2]) bad=1
            step="resume"
        }
        radio && /phosh Wi-Fi restart/ {
            if (step!="restart" || $0!="shiba-wlan-host 13120000.pcie: phosh Wi-Fi restart after thaw") bad=1
            step="begin"
        }
        END {
            if (bad || completed!=expected || step!=(expected==prior ? initial : "done")) exit 1
            if (countdown) print pre[2]
        }'
}
devpm_link() {
    local udc=/sys/class/udc/11210000.usb
    local controllers=(/sys/class/udc/*)
    [[ $(</sys/power/pm_async) == 0 && ${#controllers[@]} == 1 && ${controllers[0]} == "$udc" ]]
    if ((!wifi_unplugged)); then
        [[ $(<"$udc/state") == configured && $(<"$udc/current_speed") == high-speed ]]
    fi
    if ((noirq)); then
        if ((callbacks)); then callback_inventory; fi
        local links=(/sys/bus/i2c/drivers/shiba-tcpm/*-0025/link)
        local sample irq ready='^armed irq=([1-9][0-9]*) enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0$'
        [[ ${#links[@]} == 1 && -r ${links[0]} ]]
        if ((wifi_unplugged)); then
            local n='([1-9][0-9]{0,9})'
            ready="^managing irq=$n enabled=1 threads=$n cc=$n power=$n errors=0 faulted=0$"
        fi
        sample=$(<"${links[0]}")
        [[ $sample =~ $ready ]]
        irq=${BASH_REMATCH[1]}
        if ((wifi_unplugged)); then
            ((irq <= 2147483647 && BASH_REMATCH[2] <= 4294967295 &&
              BASH_REMATCH[3] <= BASH_REMATCH[2] && BASH_REMATCH[4] <= BASH_REMATCH[2]))
            unplugged_link "$udc" "${links[0]%/*}" "$sample"
        fi
        [[ $(<"/sys/kernel/irq/$irq/actions") == shiba-max77759-alert ]]
        # The kernel checks the disable depths by action name. Require
        # a single unshared IRQ for each of the three monitored devices.
        awk -F, '{
            for (i=1; i<=NF; i++) if ($i ~ /^(dwc3|ufshcd|shiba-max77759-alert)$/) {
                count[$i]++
                if (NF != 1) shared=1
            }
        } END {exit shared || count["dwc3"]!=1 || count["ufshcd"]!=1 || count["shiba-max77759-alert"]!=1}' \
            /sys/kernel/irq/*/actions
    fi
}
guard() {
    [[ $(systemctl is-system-running) == running ]]
    [[ $(systemctl show -p LoadState --value shiba-wifi-boot.service) == masked ]]
    [[ ! -e /sys/class/net/wlan0 && ! -e /run/shiba-station/online ]]
    if ((wifi_resume)); then
        [[ $port/driver -ef $driver && $(<"$port/driver_override") == shiba-wlan-host ]]
        [[ ! -e /sys/bus/pci/drivers/pcieh && ! -e /run/shiba-station/awake-attempt ]]
        [[ ! -e /run/shiba-station/ifindex && $(<"$port/ram_idle") == "$first_cycle" ]]
        awk '/shiba-wlan-msi/ {exit 1}' /proc/interrupts
    fi
    [[ -d /sys/bus/pci/devices ]]
    if compgen -G '/sys/bus/pci/devices/*' >/dev/null; then
        exit 1
    fi
    [[ -r /sys/power/state && -z $(</sys/power/state) ]]
    if ((devpm)); then
        devpm_link
    fi
    [[ $(</sys/bus/platform/devices/13200000.ufs/shiba_storage_ready) == closed ]]
    [[ $(</sys/class/block/sda/ro) == 0 ]]
    for disk in sdb sdc sdd; do
        [[ $(<"/sys/class/block/$disk/ro") == 1 ]]
    done
    [[ $(findmnt -rn -O rw -o SOURCE,FSTYPE /) == '/dev/mapper/mobile-root ext4' ]]
    [[ $(findmnt -rn -o SOURCE,FSTYPE -T /var/tmp) == '/dev/mapper/mobile-root ext4' ]]
    [[ $(<"$wd/state") == active && $(<"$wd/timeout") == 60 && $(<"$wd/nowayout") == 1 ]]
    systemctl is-active --quiet phosh.service
    [[ $(loginctl show-session "$session" -p Type --value) == wayland ]]
    [[ $(loginctl show-session "$session" -p Active --value) == yes ]]
}
desktop() {
    local service info
    for service in mobi.phosh.Shell.service mobi.phosh.OSK.service; do
        info=$("${user_cmd[@]}" systemctl --user show "$service" -p ActiveState -p MainPID -p NRestarts) || return 1
        grep -Fxq ActiveState=active <<<"$info" || return 1
        grep -Eq '^MainPID=[1-9][0-9]*$' <<<"$info" || return 1
        printf '%s\n' "$info"
    done
}
if ((power_wake)); then
    power_key
fi
guard
if ((callbacks && !wifi_resume)); then callback_report 0; fi
if ((scsi)); then
    scsi_inventory
fi
# The radio restart test keeps the binding which proved the first stop.
if ((!wifi_resume)); then
    [[ -d $driver && ! -e $port/driver && ! -L $port/driver ]]
    [[ $(<"$port/driver_override") == '(null)' && $(<"$port/waiting_for_supplier") == 0 ]]
    printf 'shiba-wlan-host\n' >"$port/driver_override"
    printf '13120000.pcie\n' >/sys/bus/platform/drivers_probe
fi
[[ $port/driver -ef $driver && -w $endpoint ]]
if ((power_wake)); then
    # Require an already locked session. Lock can itself blank the
    # display, and GetActive can clear on wake without authentication.
    locked=$(lock_time)
    started=$SECONDS
else
    screensaver Lock
    for ((i=0; i<20; i++)); do
        [[ $(screensaver GetActive) == 'b true' ]] && break
        sleep 0.25
    done
    [[ $(screensaver GetActive) == 'b true' ]]
fi
initial=$(desktop)
if ((idle_cycles)); then
    expected_power=$(power_count)
    if ((wifi_resume)); then
        wifi_wakes "$((first_cycle-1))"
    fi
fi
dir=$(mktemp -d /var/tmp/shiba-freezer.XXXXXXXX)
restore=0
relight=0
pcie_online=0
cleanup() {
    if ((pcie_online)); then
        printf 'stop\n' >"$port/link" || echo 'PCIe cleanup failed' >&2
    fi
    if ((restore)); then
        printf '20000\n' >"$limit"
    fi
    if ((relight)); then
        panel_set 0 || :
    fi
    rm -f -- "$dir/before" "$dir/after"
    rmdir -- "$dir"
}
trap cleanup EXIT
write_probe() {
    dd if=/dev/urandom of="$1" bs=4096 count=64 conv=excl,fsync status=none || return 1
    sha256sum <"$1"
}
direct() {
    dd if="$1" bs=4096 iflag=direct status=none | sha256sum
}
cycle_guard() {
    [[ $port/driver -ef $driver && $(<"$limit") == 20000 ]]
    [[ $(power_count) == "$expected_power" && $(</sys/fs/ext4/dm-0/errors_count) == 0 ]]
}
watchdog_read() {
    if ((observe_reload)); then
        # Check every sample before arithmetic, including the preflight feed.
        IFS= read -r "$1" <"$wd/timeleft"
        [[ ${!1} =~ ^([1-9]|[1-5][0-9]|60)$ && $(<"$wd/state") == active ]]
    else
        read -r "$1" <"$wd/timeleft"
    fi
}
run_cycle() {
    local cycle=$1 before after previous left current digest i
    if ((idle_cycles)); then
        guard
        scsi_inventory
        check_lock
        cycle_guard
        [[ $(desktop) == "$initial" ]]
    fi
    digest=$(write_probe "$dir/before")
    [[ $(direct "$dir/before") == "$digest" ]]
    echo "Locked desktop and initial direct read verified"
    # Leave the watchdog under PID 1's control, including during the test.
    if ((power_wake)); then
        if ((!ticks)); then light_lock; fi
        # Catch a fresh PID 1 reload before spending the timer and UFS
        # observation budgets. Reject a stale high reading.
        watchdog_read previous
        for ((i=0; i<360; i++)); do
            sleep 0.1
            watchdog_read before
            ((before >= 59 && before > previous)) && break
            previous=$before
        done
        ((before >= 59 && before > previous))
        # For the timer comparison, wait out the variable reload delay
        # before lighting the lock screen. It can blank during a long
        # preflight. Recheck both the lock and CL0 before triggering.
        if ((ticks)); then light_lock; fi
    else
        for ((i=0; i<36; i++)); do
            watchdog_read before
            ((before >= 55)) && break
            sleep 1
        done
        ((before >= 55))
    fi
    sync
    if ((devpm)); then
        # The watchdog preflight can take several seconds. Check again now.
        devpm_link
    fi
    if ((callbacks && !wifi_resume)); then callback_report 0; fi
    if ((power_wake)); then
        power_key
        panel_mode 0
        check_lock
        # A visible cue from the locked shell before the console freezes.
        relight=1
        panel_set 3
        for ((i=0; i<10; i++)); do
            panel_mode 3 && break
            sleep 0.05
        done
        panel_mode 3
        devpm_link
    fi
    if [[ -n $wifi_cycle ]]; then
        # Reject stale or newly interleaved activity during watchdog preflight.
        wifi_wakes "$((cycle-1))"
        [[ $(<"$port/ram_idle") == "$cycle" ]]
    fi
    if ((idle_cycles)); then
        cycle_guard
    fi
    watchdog_read before
    ((!power_wake || before >= 57))
    ((before >= 52))
    restore=1
    printf '2000\n' >"$limit"
    [[ $(<"$limit") == 2000 ]]
    if [[ -n $wifi_cycle ]]; then
        if ((callbacks && wifi_resume_power && cycle == 1)); then
            printf 'freeze-1-power\n' >"$endpoint"
        else
            printf 'freeze-%d\n' "$cycle" >"$endpoint"
        fi
        read -r thaw_uptime _ </proc/uptime
        [[ $thaw_uptime =~ ^[0-9]+\.[0-9]{2}$ ]]
    elif ((idle_cycles)); then
        printf 'freeze-%d\n' "$cycle" >"$endpoint"
    else
        printf 'freeze\n' >"$endpoint"
    fi
    watchdog_read after
    printf '20000\n' >"$limit"
    [[ $(<"$limit") == 20000 ]]
    restore=0
    if ((meter_long)); then
        # PID 1 may have reloaded CL0 before the first userspace read.
        # Check that read, then use the last frozen count for handoff.
        ((after > 30))
        after=$(callback_report "$cycle" 1)
    fi
    ((after > 30 && after < before))
    if ((power_wake)); then
        power_key
        light_lock
        relight=0
    fi
    if ((devpm)); then
        devpm_link
    fi
    if ((callbacks && !meter_long)); then callback_report "$cycle"; fi
    if ((scsi)); then
        scsi_inventory
    fi
    [[ $(direct "$dir/before") == "$digest" ]]
    digest=$(write_probe "$dir/after")
    [[ $(direct "$dir/after") == "$digest" ]]
    guard
    [[ $port/driver -ef $driver ]]
    current=$(desktop)
    [[ $initial == "$current" ]]
    if ((power_wake)); then
        check_lock
    else
        [[ $(screensaver GetActive) == 'b true' ]]
    fi
    echo "Same locked shell and keyboard, both direct reads and post-thaw write verified"
    if [[ -n $wifi_cycle ]]; then
        read -r verified_uptime _ </proc/uptime
        [[ $verified_uptime =~ ^[0-9]+\.[0-9]{2}$ ]]
    fi
    # Only the numbered worker can watch for PID 1's next feed during
    # radio restart. With less margin, wait here for a witnessed reload.
    for ((i=0; i<36; i++)); do
        watchdog_read left
        ((left > after || (observe_reload && left >= 42))) && break
        sleep 1
    done
    ((i < 36))
    if [[ -n $wifi_cycle ]]; then
        read -r watchdog_uptime _ </proc/uptime
        [[ $watchdog_uptime =~ ^[0-9]+\.[0-9]{2}$ ]]
    fi
    if ((wifi_resume)); then
        wifi_wakes "$cycle"
        if ((wifi_resume_power && cycle == 1)); then
            # One press and one release. All later checks use this count.
            expected_power=$((expected_power + 2))
        fi
    fi
    if ((idle_cycles)); then
        cycle_guard
        check_lock
    fi
    if ((observe_reload)); then
        printf 'Watchdog seconds before=%d after=%d handoff=%d\n' "$before" "$after" "$left"
    else
        printf 'Watchdog seconds before=%d after=%d reloaded=%d\n' "$before" "$after" "$left"
    fi
    rm -f -- "$dir/before" "$dir/after"
}

pcie_cold_check() {
    local taint probe fn bridge ep
    local -a nodes
    guard
    cycle_guard
    scsi_inventory
    check_lock
    [[ $(desktop) == "$initial" && -w $port/link && -r $port/chip_id ]]
    [[ ! -e /sys/bus/pci/drivers/pcieh && ! -e /sys/bus/pci/drivers/shiba-wlan-dma ]]
    awk '/shiba-wlan-msi/ {exit 1}' /proc/interrupts
    taint=$(</proc/sys/kernel/tainted)
    [[ $taint == 0 || $taint == 4 ]]
    probe=$(write_probe "$dir/before")
    [[ $(direct "$dir/before") == "$probe" ]]

    # The ordinary client stays unregistered. Never stage firmware,
    # allocate endpoint vectors or enable bus mastering in this test.
    printf 'start\n' >"$port/link"
    pcie_online=1
    [[ $(<"$port/chip_id") == 60034398 ]]
    nodes=(/sys/bus/pci/devices/*)
    [[ ${#nodes[@]} == 2 ]]
    bridge=${nodes[0]}
    ep=${nodes[1]}
    [[ $bridge == *:00:00.0 && $ep == "${bridge%:00:00.0}:01:00.0" ]]
    [[ $(<"$bridge/vendor") == 0x144d && $(<"$bridge/device") == 0xa5a5 ]]
    [[ $(<"$ep/vendor") == 0x14e4 && $(<"$ep/device") == 0x4444 ]]
    [[ $(<"$ep/subsystem_device") == 0x4398 && $(<"$ep/revision") == 0x03 ]]
    for fn in "$bridge" "$ep"; do
        [[ ! -L $fn/driver && ! -e $fn/driver ]]
        [[ $(od -An -tx2 -j4 -N2 "$fn/config" | tr -d ' ') == 0002 ]]
    done
    awk '/shiba-wlan-msi/ { n++; if (!/GICv3 +471 +Level/) bad=1 }
         END {exit bad || n!=1}' /proc/interrupts
    [[ ! -e /sys/class/net/wlan0 && ! -e /sys/bus/pci/drivers/pcieh ]]
    pcie_online=0
    printf 'stop\n' >"$port/link"

    guard
    cycle_guard
    scsi_inventory
    check_lock
    [[ $(desktop) == "$initial" && $(</proc/sys/kernel/tainted) == "$taint" ]]
    awk '/shiba-wlan-msi/ {exit 1}' /proc/interrupts
    [[ $(direct "$dir/before") == "$probe" ]]
    probe=$(write_probe "$dir/after")
    [[ $(direct "$dir/after") == "$probe" ]]
    echo "BCM4398 enumerated without bus mastering, PCIe stopped and storage verified"
}

# Keep the same driver binding, lock timestamp and process identities.
# Stop on any failure, including a failed proof of recovery after thaw.
run_cycle "$first_cycle"
if ((idle_cycles)) && [[ -z $wifi_cycle ]]; then
    run_cycle 2
    run_cycle 3
fi
if ((thaw_wifi || wifi_resume)); then
    # The workstation supplies the private inputs separately. Leave
    # enumeration to the radio helper after this runner's watchdog check.
    guard
    scsi_inventory
    cycle_guard
    check_lock
    [[ $(desktop) == "$initial" ]]
    mkdir -m700 /run/shiba-phosh-thawed
    if [[ -n $wifi_cycle ]]; then
        checkpoint=Reload
        if ((observe_reload)); then checkpoint=Handoff; fi
        printf 'Thaw uptime=%s\nVerified uptime=%s\n%s uptime=%s\n' \
            "$thaw_uptime" "$verified_uptime" "$checkpoint" "$watchdog_uptime"
    fi
elif ((thaw_pcie)); then
    pcie_cold_check
fi

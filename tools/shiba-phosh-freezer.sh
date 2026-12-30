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
irq_timer=0
idle_loop=0
if (($#)); then
    [[ $# == 1 ]]
    case $1 in
        --idle-loop) idle_loop=1 ;&
        --irq-timer) irq_timer=1 ;&
        --noirq) noirq=1 ;&
        --late) late=1 ;&
        --devpm) devpm=1 ;&
        --prepare) prepare=1 ;&
        --scsi) scsi=1 ;;
        *) exit 1 ;;
    esac
fi
[[ $(tr ' ' '\n' </proc/cmdline | grep '^shiba\.phosh_freezer=') == shiba.phosh_freezer=1 ]]
[[ $(tr ' ' '\n' </proc/cmdline | grep '^shiba\.storage_follow=') == shiba.storage_follow=7 ]]
grep -Fw 'systemd.mask=shiba-wifi-boot.service' /proc/cmdline >/dev/null
config=$(zcat /proc/config.gz)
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
        org.gnome.ScreenSaver /org/gnome/ScreenSaver org.gnome.ScreenSaver "$1"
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
devpm_link() {
    local udc=/sys/class/udc/11210000.usb
    local controllers=(/sys/class/udc/*)
    [[ $(</sys/power/pm_async) == 0 && ${#controllers[@]} == 1 && ${controllers[0]} == "$udc" &&
       $(<"$udc/state") == configured && $(<"$udc/current_speed") == high-speed ]]
    if ((noirq)); then
        local links=(/sys/bus/i2c/drivers/shiba-tcpm/*-0025/link)
        local ready='^armed irq=([1-9][0-9]*) enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0$'
        [[ ${#links[@]} == 1 && -r ${links[0]} && $(<"${links[0]}") =~ $ready ]]
        [[ $(<"/sys/kernel/irq/${BASH_REMATCH[1]}/actions") == shiba-max77759-alert ]]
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
guard
if ((scsi)); then
    scsi_inventory
fi
# The normal station service also binds the platform driver. With it
# masked we need just the explicit channel 1 probe. Leave link untouched.
[[ -d $driver && ! -e $port/driver && ! -L $port/driver ]]
[[ $(<"$port/driver_override") == '(null)' && $(<"$port/waiting_for_supplier") == 0 ]]
printf 'shiba-wlan-host\n' >"$port/driver_override"
printf '13120000.pcie\n' >/sys/bus/platform/drivers_probe
[[ $port/driver -ef $driver && -w $endpoint ]]
screensaver Lock
for ((i=0; i<20; i++)); do
    [[ $(screensaver GetActive) == 'b true' ]] && break
    sleep 0.25
done
[[ $(screensaver GetActive) == 'b true' ]]
initial=$(desktop)
dir=$(mktemp -d /var/tmp/shiba-freezer.XXXXXXXX)
restore=0
cleanup() {
    if ((restore)); then
        printf '20000\n' >"$limit"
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
digest=$(write_probe "$dir/before")
[[ $(direct "$dir/before") == "$digest" ]]
echo "Locked desktop and initial direct read verified"
# Leave the watchdog under PID 1's control, including during the test.
for ((i=0; i<36; i++)); do
    read -r before <"$wd/timeleft"
    ((before >= 55)) && break
    sleep 1
done
((before >= 55))
sync
if ((devpm)); then
    # The watchdog preflight can take several seconds. Check again now.
    devpm_link
fi
read -r before <"$wd/timeleft"
((before >= 52))
restore=1
printf '2000\n' >"$limit"
[[ $(<"$limit") == 2000 ]]
printf 'freeze\n' >"$endpoint"
read -r after <"$wd/timeleft"
printf '20000\n' >"$limit"
[[ $(<"$limit") == 20000 ]]
restore=0
((after > 30 && after < before))
if ((devpm)); then
    devpm_link
fi
if ((scsi)); then
    scsi_inventory
fi
[[ $(direct "$dir/before") == "$digest" ]]
digest=$(write_probe "$dir/after")
[[ $(direct "$dir/after") == "$digest" ]]
guard
[[ $port/driver -ef $driver ]]
current=$(desktop)
[[ $initial == "$current" && $(screensaver GetActive) == 'b true' ]]
echo "Same locked shell and keyboard, both direct reads and post-thaw write verified"
for ((i=0; i<36; i++)); do
    read -r left <"$wd/timeleft"
    ((left > after)) && break
    sleep 1
done
((left > after))
printf 'Watchdog seconds before=%d after=%d reloaded=%d\n' "$before" "$after" "$left"

# SPDX-License-Identifier: GPL-2.0-only
"""Allow only the temporary task freezer and powered UFS checks."""
from pathlib import Path
import sys


def keys_config(config, scsi=False, prepare=False, devpm=False, late=False, noirq=False,
                irq_timer=False, idle_loop=False, power_wake=False, idle_cycles=False, thaw_pcie=False,
                thaw_wifi=False, wifi_resume=False):
    lines = config.splitlines(keepends=True)
    options = [b"CONFIG_SHIBA_PHOSH_FREEZER_TEST", b"CONFIG_SHIBA_UFS_FREEZER_TEST", b"CONFIG_FREEZER"]
    if scsi:
        options.append(b"CONFIG_SHIBA_PHOSH_SCSI_TEST")
    if prepare:
        if not scsi:
            raise ValueError("Unexpected v4 settings: preparation requires the SCSI test")
        options.extend([b"CONFIG_SHIBA_PHOSH_PREPARE_TEST", b"CONFIG_PM_SLEEP",
                        b"CONFIG_PM_GENERIC_DOMAINS_SLEEP", b"CONFIG_FW_CACHE",
                        b"CONFIG_VT_CONSOLE_SLEEP"])
    if devpm:
        if not prepare:
            raise ValueError("Unexpected v4 settings: device PM requires preparation")
        options.append(b"CONFIG_SHIBA_PHOSH_DEVPM_TEST")
    if late:
        if not devpm:
            raise ValueError("Unexpected v4 settings: late PM requires device PM")
        options.append(b"CONFIG_SHIBA_PHOSH_LATE_TEST")
    if noirq:
        if not late:
            raise ValueError("Unexpected v4 settings: noirq requires late PM")
        options.append(b"CONFIG_SHIBA_PHOSH_NOIRQ_TEST")
    if irq_timer:
        if not noirq:
            raise ValueError("Unexpected v4 settings: IRQ timer requires noirq")
        options.append(b"CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST")
    if idle_loop:
        if not irq_timer:
            raise ValueError("Unexpected v4 settings: idle loop requires IRQ timer")
        options.append(b"CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST")
    if power_wake:
        if not idle_loop:
            raise ValueError("Unexpected v4 settings: Power wake requires idle loop")
        options.append(b"CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST")
    if idle_cycles:
        if not power_wake:
            raise ValueError("Unexpected v4 settings: idle cycles require Power wake")
        options.append(b"CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST")
    if thaw_pcie:
        if not idle_cycles:
            raise ValueError("Unexpected v4 settings: PCIe after thaw requires idle cycles")
        options.append(b"CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST")
    if thaw_wifi:
        if not thaw_pcie:
            raise ValueError("Unexpected v4 settings: Wi-Fi after thaw requires the PCIe test")
        options.append(b"CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST")
    if wifi_resume:
        if not idle_cycles or thaw_pcie:
            raise ValueError("Unexpected v4 settings: Wi-Fi resume requires idle cycles without the PCIe test")
        options.extend([b"CONFIG_SHIBA_WLAN_AWAKE_TEST", b"CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST"])
    for option in options:
        values = [line for line in lines if line.startswith(option + b"=")]
        if values != [option + b"=y\n"]:
            raise ValueError("Unexpected v4 settings: expected built-in " + option.decode())
        lines.remove(values[0])
    return b"".join(lines)


if __name__ == "__main__":
    wifi_resume = sys.argv[1:2] == ["--wifi-resume"]
    thaw_wifi = sys.argv[1:2] == ["--thaw-wifi"]
    thaw_pcie = thaw_wifi or sys.argv[1:2] == ["--thaw-pcie"]
    idle_cycles = wifi_resume or thaw_pcie or sys.argv[1:2] == ["--idle-cycles"]
    power_wake = idle_cycles or sys.argv[1:2] == ["--power-wake"]
    idle_loop = power_wake or sys.argv[1:2] == ["--idle-loop"]
    irq_timer = idle_loop or sys.argv[1:2] == ["--irq-timer"]
    noirq = irq_timer or sys.argv[1:2] == ["--noirq"]
    late = noirq or sys.argv[1:2] == ["--late"]
    devpm = late or sys.argv[1:2] == ["--devpm"]
    prepare = devpm or sys.argv[1:2] == ["--prepare"]
    scsi = prepare or sys.argv[1:2] == ["--scsi"]
    keys, candidate = sys.argv[2 if scsi else 1:]
    baseline = Path(keys).read_bytes().splitlines()
    stripped = keys_config(Path(candidate).read_bytes(), scsi=scsi, prepare=prepare,
                           devpm=devpm, late=late, noirq=noirq, irq_timer=irq_timer,
                           idle_loop=idle_loop, power_wake=power_wake, idle_cycles=idle_cycles,
                           thaw_pcie=thaw_pcie, thaw_wifi=thaw_wifi, wifi_resume=wifi_resume).splitlines()
    if [v for v in stripped if v.startswith(b"CONFIG_")] != [v for v in baseline if v.startswith(b"CONFIG_")]:
        raise ValueError("Unexpected v4 settings: changed the installed side-key client")

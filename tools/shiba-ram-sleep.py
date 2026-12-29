#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pack a disposable Shiba v4 sleep image. No device access."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import runpy
import stat
import struct
import subprocess
import sys
import tempfile


TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
handheld = runpy.run_path(str(TOOLS / "shiba-handheld.py"))


def verify_init(data):
    if (len(data) < 64 or data[:6] != b"\x7fELF\x02\x01"
            or struct.unpack_from("<HH", data, 16) != (2, 183)
            or b"/sys/kernel/shiba_ram_wakes\0" not in data):
        raise ValueError("Expected the ARM64 sleep init executable")
    start, = struct.unpack_from("<Q", data, 32)
    size, count = struct.unpack_from("<HH", data, 54)
    if start < 64 or size != 56 or not count or start + count * size > len(data):
        raise ValueError("Invalid ELF program headers")
    kinds = {struct.unpack_from("<I", data, start + n * size)[0] for n in range(count)}
    # PID 1 itself must never rely on an interpreter or shared libraries.
    if 1 not in kinds or 3 in kinds:  # PT_LOAD, PT_INTERP
        raise ValueError("Expected a standalone init")


DISPLAY_OPTIONS = {"SHIBA_RAM_DISPLAY", "SHIBA_DISPLAY_HANDOFF_PROBE",
                   "SHIBA_DISPLAY_TRIGGER_UNMASK", "SHIBA_STOCK_SIMPLEFB",
                   "SHIBA_DSIM_BRIGHTNESS"}
SPI_HOST_OPTIONS = {"SHIBA_RAM_SPI_HOST", "SHIBA_PERIC1_INHERITED_CLOCKS", "SHIBA_SPI_ADAPTER"}
USB_UDC_OPTIONS = {"SHIBA_USB_HANDOFF", "SHIBA_RAM_USB_UDC"}
USB_TCPM_OPTIONS = {"SHIBA_RAM_USB_TCPM", "SHIBA_USB_RECONNECT", "SHIBA_HSI2C11_ADAPTER",
                    "SHIBA_HSI2C11_TRANSFERS", "SHIBA_PERIC1_INHERITED_CLOCKS"}
USB_TOUCH_OPTIONS = USB_UDC_OPTIONS | USB_TCPM_OPTIONS | {"SHIBA_RAM_USB_RNDIS", "SHIBA_RAM_USB_TOUCH_WAKE"}


def check_usb_udc(enabled, usb_loopback=False, usb_rndis=False, usb_tcpm=False, usb_managed=False,
                  usb_touch_wake=False):
    # ARCH_HAS_HCD and the OHCI byte order describe the architecture. The two
    # gadget constants are present even without any USB functions selected.
    metadata = {"USB_ARCH_HAS_HCD", "USB_OHCI_LITTLE_ENDIAN", "USB_GADGET_VBUS_DRAW",
                "USB_GADGET_STORAGE_NUM_BUFFERS"}
    if usb_tcpm:
        metadata.update({"USB_AUTOSUSPEND_DELAY", "USB_DEFAULT_AUTHORIZATION_MODE"})
    drivers = {name for name in enabled if "USB" in name} - metadata
    expected = USB_UDC_OPTIONS | {"USB_SUPPORT", "USB_COMMON", "USB_GADGET",
                                  "USB_DWC3", "USB_DWC3_GADGET", "USB_DWC3_EXYNOS",
                                  "PHY_EXYNOS5_USBDRD", "PHY_SNPS_EUSB2"}
    forbidden = {"EXTCON", "PCI", "GPIO_CDEV", "GPIO_SYSFS"}
    display = {"DEBUG_FS", "INPUT", "SPI", "DRM"}
    if usb_touch_wake:
        if (not usb_tcpm or usb_managed or display - enabled or "SHIBA_RAM_TOUCH_POWER_WAKE" not in enabled):
            raise ValueError("Expected USB with display and touch Power wake")
        expected.add("SHIBA_RAM_USB_TOUCH_WAKE")
    else:
        forbidden.update(display)
    buses = {name for name in enabled if name.startswith(("I2C", "TYPEC", "SHIBA_HSI2C11"))}
    if usb_managed:
        if not usb_tcpm:
            raise ValueError("Managed USB requires TCPM")
        expected.add("SHIBA_RAM_USB_MANAGED")
    if usb_tcpm:
        # TYPEC_TCPM depends on the USB core. Keep all host controllers out.
        expected.update({"USB", "USB_ROLE_SWITCH", "SHIBA_RAM_USB_TCPM", "SHIBA_USB_RECONNECT"})
        clients = {"I2C", "I2C_BOARDINFO", "I2C_EXYNOS5", "TYPEC", "TYPEC_TCPM", "TYPEC_TCPCI",
                   "SHIBA_HSI2C11_ADAPTER", "SHIBA_HSI2C11_TRANSFERS"}
        if usb_touch_wake:
            clients.add("I2C_SHIBA_ACPM")
        required = USB_TCPM_OPTIONS | {"EXYNOS_USI", "REGMAP_I2C", "POWER_SUPPLY"}
        if not usb_rndis or buses != clients or required - enabled:
            raise ValueError("Unexpected TCPM client or adapter profile")
    elif buses:
        raise ValueError("Unexpected USB port management")
    # Gadget Zero selects CONFIGFS_FS but never exposes a configfs gadget.
    if usb_loopback:
        expected.update({"SHIBA_RAM_USB_LOOPBACK", "USB_LIBCOMPOSITE", "USB_F_SS_LB", "USB_ZERO"})
    if usb_rndis:
        expected.update({"SHIBA_RAM_USB_RNDIS", "USB_LIBCOMPOSITE", "USB_CONFIGFS", "USB_CONFIGFS_RNDIS",
                         "USB_U_ETHER", "USB_F_RNDIS"})
        forbidden.update({"WIRELESS", "WLAN", "ETHERNET", "NETFILTER", "PACKET", "IPV6",
                          "IP_MULTICAST", "IP_ADVANCED_ROUTER"})
        required = {"NET", "NETDEVICES", "INET", "UNIX", "FUTEX", "POSIX_TIMERS",
                    "EPOLL", "EVENTFD", "SIGNALFD", "TIMERFD"}
        if usb_loopback or required - enabled:
            raise ValueError("Unexpected RNDIS network profile")
    else:
        forbidden.add("NET")
    if drivers != expected or enabled & forbidden or ("CONFIGFS_FS" in enabled) != (usb_loopback or usb_rndis):
        raise ValueError("Unexpected USB controller or gadget profile")


def check_usb_init(data, usb_udc, usb_loopback=False, usb_rndis=False, usb_tcpm=False, usb_replug=False,
                   usb_managed=False):
    bound = usb_loopback or usb_rndis
    marker = b"shiba-ram-init: udc "
    udc = b"/sys/class/udc"
    if (data.count(marker) != int(usb_udc) or (udc in data) != usb_udc
            or (bound and not usb_udc) or (usb_loopback and usb_rndis)):
        raise ValueError("Init does not match the USB controller profile")
    for item in (b"/bin/dropbear", b"/bin/dropbearkey", b"shiba-rndis-echo",
                 b"shiba-ram-ssh: host ssh-ed25519 %s\n", b"shiba-ram-ssh: echo step=%u bytes=65536\n"):
        if (item + b"\0" in data) != usb_rndis:
            raise ValueError("Init does not match the USB SSH profile")
    if ((usb_tcpm and not usb_rndis)
            or data.count(b"shiba-ram-init: tcpm step=") != int(usb_tcpm) + int(usb_managed)):
        raise ValueError("Init does not match the TCPM profile")
    for item in (b"shiba-ram-init: tcpm step=%u armed=1 irq=%u cc=0x%02x\n",
                 b"/sys/bus/i2c/devices/i2c-20/new_device", b"shiba-tcpm 0x25\n",
                 b"shiba-max77759-alert\n", b"zuma-hsi2c-adapter-only\n"):
        if (item + b"\0" in data) != usb_tcpm:
            raise ValueError("Init does not match the TCPM profile")
    if usb_replug and not usb_tcpm:
        raise ValueError("USB replug requires TCPM")
    if ((usb_managed and not usb_replug)
            or data.count(b"shiba-ram-init: tcpm step=%u managed=1 irq=%u cc=0x%02x\n\0") != int(usb_managed)):
        raise ValueError("Init does not match the managed USB profile")
    for item in (b"shiba-ram-init: replug wait=180\n", b"shiba-ram-init: replug detached irq=%u down_ms=%ld\n",
                 b"shiba-ram-init: replug managed irq=%u cc=0x%02x\n", b"/sys/class/typec/port0/data_role",
                 b"/sys/class/typec/port0/power_role", b"/sys/class/typec/port0-partner"):
        if data.count(item + b"\0") != int(usb_replug):
            raise ValueError("Init does not match the USB replug profile")
    if not usb_udc:
        return
    power = b"/sys/devices/platform/shiba-usb-handoff/11210000.usb/power/"
    status = b"step=%u devices=1 bound=" + (b"1" if bound else b"0") + b" active=1\n"
    required = [marker + status, udc, b"/sys/bus/gadget/devices",
                power + b"control", power + b"runtime_status", b"%s/%s/device",
                b"/sys/class/phy", b"phy-11100000.phy.", b"phy-11110000.phy.",
                b"/sys/bus/platform/drivers/dwc3/11210000.usb",
                b"/sys/bus/platform/drivers/exynos5_usb3drd_phy/11100000.phy",
                b"/sys/bus/platform/drivers/snps-eusb2-hsphy/11110000.phy",
                b"high-speed\n", b"\0on\n", b"\0active\n"]
    if usb_tcpm:
        required.extend(b"/sys/bus/i2c/devices/20-0025/" + attr
                        for attr in (b"arm", b"link", b"name", b"status", b"data_path"))
        required.extend((b"/sys/kernel/irq/%u/%s", b"arm\n", b"gpa8\n",
                         b"switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01\n"))
    if (b"\0configured\n\0" in data) != bound:
        raise ValueError("Init does not match the USB configuration state")
    for item in (b"/sys/bus/gadget/drivers/configfs-gadget.g1", b"\0g1\n", b"/config/usb_gadget/g1/UDC",
                 b"/config/usb_gadget/g1/functions/rndis.usb0/host_addr", b"/sys/class/net/usb0/address",
                 b"02:68:00:00:00:01\n", b"02:68:00:00:00:02\n", b"shiba-mobile\n", b"google-shiba\n"):
        if (item + b"\0" in data) != usb_rndis:
            raise ValueError("Init does not match the RNDIS profile")
    for item in (b"/sys/bus/gadget/drivers/zero", b"\0zero\n"):
        if (item + b"\0" in data) != usb_loopback:
            raise ValueError("Init does not match the Gadget Zero profile")
    for item in (b"\0not attached\n", b"\0UNKNOWN\n"):
        if (item + b"\0" in data) == bound:
            raise ValueError("Unexpected unbound controller check")
    required.extend(udc + b"/11210000.usb/" + attr for attr in
                    (b"state", b"function", b"maximum_speed", b"current_speed", b"is_otg", b"gadget/driver"))
    if any(item + b"\0" not in data for item in required):
        raise ValueError("Missing USB controller or PHY check")


def check_usb_kernel(raw, usb_loopback, usb_rndis=False, usb_tcpm=False, usb_managed=False):
    if (usb_loopback and usb_rndis) or (usb_tcpm and not usb_rndis) or (usb_managed and not usb_tcpm):
        raise ValueError("Select a single USB profile")
    for item in (b"shiba-ram-irq: GPA8-3 parent installed",
                 b"shiba-ram-hsi2c: suspend cycle=%u", b"shiba-ram-hsi2c: resume cycle=%u"):
        if (item + b"\n\0" in raw) != usb_tcpm:
            raise ValueError("Unexpected TCPM interrupt route or PM callbacks")
    for prefix, selected in ((b"", usb_tcpm and not usb_managed), (b"managed ", usb_managed)):
        for phase in (b"paused", b"resumed"):
            if (b"shiba-ram-tcpm: " + prefix + b"alert " + phase + b"\n\0" in raw) != selected:
                raise ValueError("Unexpected TCPM alert profile")
    if b"peripheral high-speed only" not in raw or (b"g_zero.loopdefault\0" in raw) != usb_loopback:
        raise ValueError("Unexpected USB handoff or loopback parameter")
    for prefix, expected in ((b"shiba-ram-usb: ", not (usb_loopback or usb_rndis)),
                             (b"shiba-ram-usb: loopback ", usb_loopback), (b"shiba-ram-usb: rndis ", usb_rndis)):
        for phase in (b"ready", b"suspend cycle=%u", b"resume cycle=%u"):
            if (prefix + phase + b"\n\0" in raw) != expected:
                raise ValueError("Unexpected USB profile or PM check")


def check_spi_host(enabled, touch_input=False):
    drivers = {name for name in enabled if name == "SPI" or name.startswith("SPI_")}
    touch = {name for name in enabled if name == "INPUT_TOUCHSCREEN" or name.startswith("TOUCHSCREEN_")}
    expected = {"INPUT_TOUCHSCREEN", "TOUCHSCREEN_GOODIX_BERLIN_CORE",
                "TOUCHSCREEN_GOODIX_BERLIN_SPI"} if touch_input else set()
    if (drivers != {"SPI", "SPI_MASTER", "SPI_S3C64XX", "SPI_DYNAMIC"}
            or "EXYNOS_USI" not in enabled or touch != expected):
        raise ValueError("Unexpected SPI or touchscreen driver in the RAM profile")


def check_acpm_read(enabled, acpm_mfd=False, touch_provider=False):
    # Zuma rings the doorbell directly. Keep even other mailbox drivers out.
    drivers = {name for name in enabled if name.startswith(("MFD_", "REGULATOR_"))
               or name in {"REGMAP_IRQ", "SHIBA_RAM_TOUCH_PROVIDER"}
               or any(token in name for token in ("ACPM", "MBOX", "MAILBOX"))}
    expected = {"MAILBOX", "EXYNOS_ACPM_PROTOCOL", "MFD_CORE", "MFD_SYSCON", "REGULATOR_FIXED_VOLTAGE"}
    if acpm_mfd:
        expected.update({"SHIBA_RAM_ACPM_MFD", "I2C_SHIBA_ACPM", "MFD_SEC_ACPM", "MFD_SEC_CORE", "REGMAP_IRQ"})
    else:
        expected.add("SHIBA_RAM_ACPM_READ")
    if touch_provider:
        expected.update({"REGULATOR_S2MPG14", "SHIBA_RAM_TOUCH_PROVIDER"})
    if drivers != expected or (touch_provider and not acpm_mfd):
        raise ValueError("Expected only the ACPM reader and inherited RAM drivers")


def check_acpm_init(data, acpm_read, acpm_mfd, touch_rails=False, touch_provider=False):
    direct = b"/sys/bus/platform/drivers/shiba-ram-acpm/acpm_mfd_bus@15500000/shiba_ram_acpm_id\0"
    child = b"/sys/bus/platform/drivers/s2mpg14-regulator/s2mpg14-regulator/shiba_ram_acpm_id\0"
    rails = b"shiba-ram-init: acpm step=%u id=match rails=match"
    if ((b"shiba-ram-init: acpm step=" in data) != (acpm_read or acpm_mfd)
            or (rails in data) != touch_rails
            or (rails + b" provider=" in data) != touch_provider
            or (touch_provider and not re.search(rails + rb" provider=2(?:\n|\0|$)", data))
            or (direct in data) != acpm_read or (child in data) != acpm_mfd):
        raise ValueError("Init does not match the ACPM reader profile")


def check_spi_init(data, spi_host, touch_identity):
    prefix = b"shiba-ram-init: spi step="
    inventory = prefix + b"%u hosts=1 devices=" + (b"1" if touch_identity else b"0")
    if ((b"/sys/bus/spi/devices\0" in data) != spi_host or data.count(prefix) != int(spi_host)
            or (touch_identity and not spi_host) or (spi_host and inventory + b"\n\0" not in data)):
        raise ValueError("Init does not match the SPI inventory")


def check_consumer_init(data, touch_consumer, touch_reset=False, touch_power=False,
                        touch_release=False, touch_identity=False, touch_irq=False, touch_input=False):
    path = b"/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer\0"
    spi_path = b"/sys/bus/spi/drivers/shiba-ram-consumer/%s/shiba_ram_consumer\0"
    reset_only = touch_reset and not touch_power
    power_only = touch_power and not touch_release
    release_only = touch_release and not touch_identity
    # Profile 34 replaces the SPI test consumer with the normal Berlin driver.
    for marker in (b"/sys/bus/spi/drivers/goodix-berlin-spi/%s\0",
                   b"/sys/bus/spi/drivers/goodix-berlin-spi/unbind\0",
                   b"Goodix Berlin Capacitive TouchScreen\0", b"/dev/input/%s\0",
                   b"shiba-ram-init: input step=%u goodix=1 keys=1\n\0",
                   b"shiba-ram-init: input ready step=2\n\0",
                   b"shiba-ram-init: input tap reports=%u press=1 release=1\n\0",
                   b"shiba-ram-init: input unbound\n\0"):
        if (marker in data) != touch_input:
            raise ValueError("Init does not match the Goodix input profile")
    if touch_input:
        required = (b"/sys/class/input\0", b"%s/device/device\0", b"/sys/dev/char/%u:%u\0", b"off\n\0")
        forbidden = (b"shiba-ram-consumer", b"/dev/input/event", b"/sys/class/input/event")
        if not touch_irq or any(m not in data for m in required) or any(m in data for m in forbidden):
            raise ValueError("Expected dynamic Goodix input discovery and a final supply check")
    test_spi = touch_identity and not touch_input
    test_irq = touch_irq and not touch_input
    if ((path in data) != (touch_consumer and not touch_identity) or (spi_path in data) != test_spi
            or (touch_reset and not touch_consumer)
            or (touch_power and not touch_reset)
            or (touch_release and not touch_power)
            or (touch_identity and not touch_release)
            or (touch_irq and not touch_identity)
            or (b"shiba-ram-init: consumer step=%u match" in data) != (touch_consumer and not touch_reset)
            or (b"shiba-ram-init: reset step=%u output-low" in data) != reset_only
            or (b"output-low\n\0" in data) != reset_only
            or (b"shiba-ram-init: power step=%u off" in data) != power_only
            or (b"cycle-off\n\0" in data) != power_only
            or (b"shiba-ram-init: release step=%u off" in data) != release_only
            or (b"reset-off\n\0" in data) != release_only
            or (b"shiba-ram-init: identity step=%u match off" in data) != test_spi
            or (b"identity-off\n\0" in data) != test_spi
            or (b"shiba-ram-init: tap verified off" in data) != test_irq
            or (b"tap-off\n\0" in data) != test_irq):
        raise ValueError("Init does not match the touch consumer profile")


def check_power_init(data, power_wake, spi_host, touch_power_wake=False):
    # Profiles 23–34 keep gpio-keys in runtime mode across both timer wakes.
    if touch_power_wake and not (power_wake and spi_host):
        raise ValueError("Touch Power wake requires the SPI and key checks")
    active = power_wake and (not spi_host or touch_power_wake)
    for marker, suffix in ((b"shiba-ram-init: power ready", b"\n"),
                           (b"shiba-ram-init: power done", b" irq=%s press=1 release=1\n"),
                           (b"shiba-ram-init: start ready", b"\n"),
                           (b"shiba-ram-init: start released", b" elapsed_ms=%ld\n"),
                           (b"/sys/power/pm_wakeup_irq", b"")):
        if data.count(marker) != int(active) or (active and marker + suffix + b"\0" not in data):
            raise ValueError("Init does not match the Power wake profile")


def profile_version(core_watchdog, pinctrl, ufs, hibern8, device_sleep,
                    wlan_stop, wlan_restart, wlan_resources=False, wlan_attach=False,
                    radio=False, station=False, repeat=False, compare=False, spare=False,
                    interleave=False, depart=False, joined=False, side_keys=False, power_wake=False,
                    display=False, spi_host=False, acpm_read=False, acpm_mfd=False,
                    touch_rails=False, touch_provider=False, touch_consumer=False,
                    touch_reset=False, touch_power=False, touch_release=False, touch_identity=False,
                    touch_irq=False, touch_input=False, touch_power_wake=False,
                    usb_udc=False, usb_loopback=False, usb_rndis=False, usb_tcpm=False, usb_replug=False,
                    usb_managed=False, usb_touch_wake=False):
    stages = (True, core_watchdog, pinctrl, ufs, hibern8, device_sleep,
              wlan_stop, wlan_restart, wlan_resources, wlan_attach, radio, station, repeat,
              compare, spare, interleave, depart, joined)
    if touch_power_wake and not touch_input:
        raise ValueError("Touch Power wake requires the Goodix input profile")
    if touch_input and not touch_irq:
        raise ValueError("Goodix input requires the touch IRQ profile")
    if touch_irq and not touch_identity:
        raise ValueError("Touch IRQ requires the identity profile")
    if touch_identity and not touch_release:
        raise ValueError("Touch identity requires reset release")
    if touch_release and not touch_power:
        raise ValueError("Touch reset release requires the touch power cycle")
    if touch_power and not touch_reset:
        raise ValueError("Touch power cycle requires reset")
    if touch_reset and not touch_consumer:
        raise ValueError("Touch reset requires the touch consumer")
    if touch_consumer and not touch_provider:
        raise ValueError("Touch consumer requires the regulator provider")
    if touch_provider and not touch_rails:
        raise ValueError("Touch regulator provider requires the touch rail checks")
    if touch_rails and not acpm_mfd:
        raise ValueError("Touch rail checks require the ACPM MFD profile")
    if acpm_read and acpm_mfd:
        raise ValueError("Choose one ACPM reader")
    if (acpm_read or acpm_mfd) and not spi_host:
        raise ValueError("ACPM reader requires the SPI host profile")
    if spi_host and not display:
        raise ValueError("SPI host requires the display profile")
    if display and not (power_wake and device_sleep):
        raise ValueError("Display requires Power wake and UFS device sleep")
    if usb_managed and not usb_replug:
        raise ValueError("Managed USB requires replug")
    if usb_replug and not usb_tcpm:
        raise ValueError("USB replug requires TCPM")
    if usb_tcpm and not usb_rndis:
        raise ValueError("TCPM requires RNDIS")
    if (usb_loopback or usb_rndis) and (not usb_udc or (usb_loopback and usb_rndis)):
        raise ValueError("USB requires one gadget and the controller")
    if usb_touch_wake:
        if (not all(stages[:6]) or any(stages[6:]) or not touch_power_wake or not usb_tcpm or usb_replug):
            raise ValueError("USB touch Power wake requires the inherited TCPM and Goodix profiles")
        return 42
    if usb_udc:
        if not all(stages[:6]) or any(stages[6:]) or side_keys or power_wake:
            raise ValueError("USB requires isolated UFS device sleep")
        if usb_replug:
            return 41 if usb_managed else 40
        if usb_rndis:
            return 39 if usb_tcpm else 38
        return 37 if usb_loopback else 36
    if side_keys or power_wake:
        if power_wake and device_sleep and not any(stages[6:]):
            wake_stages = (True, display, spi_host, acpm_read, acpm_mfd,
                           touch_rails, touch_provider, touch_consumer, touch_reset, touch_power,
                           touch_release, touch_identity, touch_irq, touch_input, touch_power_wake)
            return max(version for version, enabled in enumerate(wake_stages, 21) if enabled)
        if any(stages[3:]):
            raise ValueError("Only Power wake supports read-only UFS device sleep without Wi-Fi")
        return 20 if power_wake else 19
    return max(version for version, enabled in enumerate(stages, 1) if enabled)


def ram_releases(version):
    if version in (13, 14):
        return ("7.3.0-rc7", "7.3.11")
    if 15 <= version <= 42:
        return ("7.3.11",)
    if 1 <= version <= 12:
        return ("7.3.0-rc7",)
    raise ValueError("Unknown RAM profile")


def verify(build, init, core_watchdog=False, pinctrl=False, ufs=False, hibern8=False,
           device_sleep=False, wlan_stop=False, wlan_restart=False, wlan_resources=False,
           wlan_attach=False, radio=None, station=None, repeat=False, compare=False, spare=False,
           interleave=False, depart=False, joined=False, side_keys=False, power_wake=False,
           display=False, spi_host=False, acpm_read=False, acpm_mfd=False,
           touch_rails=False, touch_provider=False, touch_consumer=False,
           touch_reset=False, touch_power=False, touch_release=False, touch_identity=False,
           touch_irq=False, touch_input=False, touch_power_wake=False,
           usb_udc=False, usb_loopback=False, usb_rndis=None, usb_tcpm=False, usb_replug=False,
           usb_managed=False, usb_touch_wake=False):
    raw = (build / "arch/arm64/boot/Image").read_bytes()
    config = (build / ".config").read_bytes()
    rndis = usb_rndis is not None
    if ((b"CONFIG_SHIBA_RAM_USB_TOUCH_WAKE=y" in config.splitlines()) != usb_touch_wake
            or (usb_touch_wake and (not usb_tcpm or usb_replug or not touch_power_wake or not power_wake))):
        raise ValueError("Unexpected RAM USB touch Power wake configuration")
    if ((b"CONFIG_SHIBA_RAM_USB_MANAGED=y" in config.splitlines()) != usb_managed
            or (usb_managed and not usb_replug)):
        raise ValueError("Unexpected RAM USB managed configuration")
    if ((b"CONFIG_SHIBA_RAM_USB_TCPM=y" in config.splitlines()) != usb_tcpm
            or (usb_tcpm and not rndis) or (usb_replug and not usb_tcpm)):
        raise ValueError("Unexpected RAM USB TCPM configuration")
    if ((b"CONFIG_SHIBA_RAM_USB_RNDIS=y" in config.splitlines()) != rndis
            or (rndis and (not usb_udc or usb_loopback))):
        raise ValueError("Unexpected RAM USB RNDIS configuration")
    if ((b"CONFIG_SHIBA_RAM_USB_LOOPBACK=y" in config.splitlines()) != usb_loopback
            or (usb_loopback and not usb_udc)):
        raise ValueError("Unexpected RAM USB loopback configuration")
    if ((b"CONFIG_SHIBA_RAM_USB_UDC=y" in config.splitlines()) != usb_udc
            or (usb_udc and (not device_sleep or ((side_keys or power_wake) and not usb_touch_wake)))):
        raise ValueError("Unexpected RAM USB controller configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE=y" in config.splitlines()) != touch_power_wake
            or (touch_power_wake and not touch_input)):
        raise ValueError("Unexpected RAM touch Power wake configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_INPUT=y" in config.splitlines()) != touch_input
            or (touch_input and not touch_irq)):
        raise ValueError("Unexpected RAM touch input configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_IRQ=y" in config.splitlines()) != touch_irq
            or (touch_irq and not touch_identity)):
        raise ValueError("Unexpected RAM touch IRQ configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_IDENTITY=y" in config.splitlines()) != touch_identity
            or (touch_identity and not touch_release)):
        raise ValueError("Unexpected RAM touch identity configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_RELEASE=y" in config.splitlines()) != touch_release
            or (touch_release and not touch_power)):
        raise ValueError("Unexpected RAM touch release configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_POWER=y" in config.splitlines()) != touch_power
            or (touch_power and not touch_reset)):
        raise ValueError("Unexpected RAM touch power configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_RESET=y" in config.splitlines()) != touch_reset
            or (touch_reset and not touch_consumer)):
        raise ValueError("Unexpected RAM touch reset configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_CONSUMER=y" in config.splitlines()) != touch_consumer
            or (touch_consumer and not touch_provider)):
        raise ValueError("Unexpected RAM touch consumer configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_PROVIDER=y" in config.splitlines()) != touch_provider
            or (touch_provider and not touch_rails)):
        raise ValueError("Unexpected RAM touch provider configuration")
    if ((b"CONFIG_SHIBA_RAM_TOUCH_RAILS=y" in config.splitlines()) != touch_rails
            or (touch_rails and not acpm_mfd)):
        raise ValueError("Unexpected RAM touch rail configuration")
    if ((b"CONFIG_SHIBA_RAM_ACPM_READ=y" in config.splitlines()) != acpm_read
            or (b"CONFIG_SHIBA_RAM_ACPM_MFD=y" in config.splitlines()) != acpm_mfd
            or (acpm_read and acpm_mfd) or ((acpm_read or acpm_mfd) and not spi_host)):
        raise ValueError("Unexpected RAM ACPM reader configuration")
    if (b"CONFIG_SHIBA_RAM_SPI_HOST=y" in config.splitlines()) != spi_host or (spi_host and not display):
        raise ValueError("Unexpected RAM SPI host configuration")
    if (b"CONFIG_SHIBA_RAM_DISPLAY=y" in config.splitlines()) != display:
        raise ValueError("Unexpected RAM display configuration")
    if display and not (power_wake and device_sleep):
        raise ValueError("Display requires Power wake and UFS device sleep")
    if (b"CONFIG_SHIBA_RAM_KEY_WAKE=y" in config.splitlines()) != power_wake:
        raise ValueError("Unexpected RAM Power wake configuration")
    side_keys = side_keys or power_wake
    if (b"CONFIG_SHIBA_RAM_SIDE_KEYS=y" in config.splitlines()) != side_keys:
        raise ValueError("Unexpected RAM key configuration")
    if side_keys:
        enabled = {line.split("=", 1)[0].removeprefix("CONFIG_")
                   for line in config.decode().splitlines() if line.startswith("CONFIG_")}
        allowed = {"SHIBA_INHERITED_CLOCKS", "SHIBA_RAM_S2IDLE_TEST", "SHIBA_RAM_S2IDLE_SUPPORTED",
                   "SHIBA_WDT_CORE_HANDOFF", "SHIBA_WDT_DIAGNOSTICS", "SHIBA_RAM_SIDE_KEYS"}
        if power_wake:
            allowed.add("SHIBA_RAM_KEY_WAKE")
        forbidden = {"PCI", "GPIO_CDEV", "GPIO_SYSFS"}
        if usb_touch_wake:
            allowed.update(USB_TOUCH_OPTIONS)
        else:
            forbidden.update({"NET", "USB_SUPPORT"})
        if display:
            allowed.update(DISPLAY_OPTIONS)
            forbidden.update({"FB", "FRAMEBUFFER_CONSOLE", "VT", "DRM_CLIENT_LOG",
                              "DRM_SAMSUNG_DSIM", "DRM_FBDEV_LEAK_PHYS_SMEM"})
            # DRM selects the core. The combined test also uses USI11.
            i2c = {"I2C", "I2C_BOARDINFO"}
            if acpm_mfd:
                i2c.add("I2C_SHIBA_ACPM")
            if usb_touch_wake:
                i2c.add("I2C_EXYNOS5")
            if {key for key in enabled if key.startswith("I2C")} != i2c:
                raise ValueError("Unexpected I2C driver in RAM display profile")
        if spi_host:
            allowed.update(SPI_HOST_OPTIONS)
            check_spi_host(enabled, touch_input)
        else:
            forbidden.add("SPI")
        if acpm_read or acpm_mfd:
            allowed.add("SHIBA_RAM_ACPM_MFD" if acpm_mfd else "SHIBA_RAM_ACPM_READ")
            check_acpm_read(enabled, acpm_mfd, touch_provider)
        else:
            forbidden.update({"EXYNOS_ACPM_PROTOCOL", "MAILBOX"})
        if touch_rails:
            allowed.add("SHIBA_RAM_TOUCH_RAILS")
        if touch_provider:
            allowed.add("SHIBA_RAM_TOUCH_PROVIDER")
        if touch_consumer:
            allowed.add("SHIBA_RAM_TOUCH_CONSUMER")
        if touch_reset:
            allowed.add("SHIBA_RAM_TOUCH_RESET")
        if touch_power:
            allowed.add("SHIBA_RAM_TOUCH_POWER")
        if touch_release:
            allowed.add("SHIBA_RAM_TOUCH_RELEASE")
        if touch_identity:
            allowed.add("SHIBA_RAM_TOUCH_IDENTITY")
        if touch_irq:
            allowed.add("SHIBA_RAM_TOUCH_IRQ")
        if touch_input:
            allowed.add("SHIBA_RAM_TOUCH_INPUT")
        if touch_power_wake:
            allowed.add("SHIBA_RAM_TOUCH_POWER_WAKE")
        if power_wake and device_sleep:
            allowed.update({"SHIBA_RAM_UFS_TEST", "SHIBA_RAM_UFS_SUPPORTED", "SHIBA_UFS_HANDOFF",
                            "SHIBA_RAM_UFS_HIBERN8", "SHIBA_RAM_UFS_DEVICE_SLEEP"})
        elif ufs or hibern8 or device_sleep:
            raise ValueError("Storage requires Power wake with device sleep")
        else:
            forbidden.update({"BLOCK", "REGULATOR"})
        if (any((wlan_stop, wlan_restart, wlan_resources, wlan_attach,
                 radio is not None, station is not None, repeat, compare, spare, interleave, depart, joined))
                or {key for key in enabled if key.startswith("SHIBA_")} != allowed
                or enabled & forbidden):
            raise ValueError("Unexpected side key configuration")
    if joined and not depart:
        raise ValueError("Join completion requires the departure recorder")
    if (b"shiba_wifi_joined\0" in raw) != joined:
        raise ValueError("Unexpected firmware join attribute")
    if depart and not interleave:
        raise ValueError("Departure tracing requires interleaved Wi-Fi sessions")
    if (b"shiba wlan: depart cycle=" in raw) != depart:
        raise ValueError("Unexpected driver departure trace")
    if interleave and (not repeat or compare):
        raise ValueError("Interleaved wakes require repeated station cycles with suspend")
    if (b"CONFIG_SHIBA_RAM_WLAN_INTERLEAVE=y" in config.splitlines()) != interleave:
        raise ValueError("Unexpected WLAN interleave configuration")
    if spare and not compare:
        raise ValueError("Spare counters require the WLAN comparison")
    if compare and not repeat:
        raise ValueError("WLAN comparison requires repeated station cycles")
    if repeat and station is None:
        raise ValueError("Repeated WLAN cycles require the station profile")
    if station is not None and (not station or radio is None):
        raise ValueError("Expected radio and station inputs")
    if radio is not None and (not radio or wlan_resources or wlan_attach):
        raise ValueError("Expected only the radio profile and its inputs")
    wlan_restart = wlan_restart or wlan_resources or wlan_attach or radio is not None
    wlan_stop = wlan_stop or wlan_restart
    device_sleep = device_sleep or wlan_stop
    hibern8 = hibern8 or device_sleep
    ufs = ufs or hibern8
    pinctrl = pinctrl or ufs or side_keys
    core_watchdog = core_watchdog or pinctrl
    profile = "core" if core_watchdog else "boot"
    fragments = ["config", f"watchdog-{profile}.config",
                 "usb-udc.config" if usb_udc else "no-usb.config"]
    if usb_udc:
        fragments.append("usb-touch-wake.config" if usb_touch_wake else "no-usb-debug.config")
        fragments.append("usb-tcpm.config" if usb_tcpm else "no-usb-tcpm.config")
    if usb_tcpm:
        # The Linux revisions originally used by 39 and 40 predate this option.
        if usb_managed:
            fragments.append("usb-managed.config")
        elif b"CONFIG_SHIBA_RAM_USB_MANAGED" in config:
            fragments.append("no-usb-managed.config")
    if rndis:
        fragments.append("usb-rndis.config")
    elif usb_udc:
        fragments.append("usb-loopback.config" if usb_loopback else "no-usb-loopback.config")
    if wlan_attach or radio is not None:
        fragments.append("wlan-station.config" if station is not None else "wlan-no-ip.config")
        fragments.extend(("wlan-client.config", "wlan-attach.config" if wlan_attach else "wlan-radio.config"))
    elif not rndis:
        fragments.append("no-net.config")
    fragments.append("wlan.config" if wlan_stop else "no-pci.config")
    if wlan_resources:
        fragments.append("wlan-resources.config")
    if repeat:
        fragments.append("wlan-repeat.config")
    if interleave:
        fragments.append("wlan-interleave.config")
    if pinctrl:
        fragments.extend(("pinctrl.config", "side-keys.config" if side_keys else "no-input.config"))
        if display:
            fragments.append("display.config")
        elif not usb_tcpm:
            fragments.append("no-i2c.config")
        fragments.append("spi-host.config" if spi_host else "no-spi.config")
        if spi_host:
            fragments.append("touch-input.config" if touch_input else "no-touch-input.config")
        if acpm_read or acpm_mfd:
            fragments.append("acpm-mfd.config" if acpm_mfd else "acpm.config")
        if touch_rails:
            fragments.append("touch-rails.config")
        if touch_provider:
            fragments.append("touch-provider.config")
        if touch_consumer:
            fragments.append("touch-consumer.config")
        if touch_reset:
            fragments.append("touch-reset.config")
        if touch_power:
            fragments.append("touch-power.config")
        if touch_release:
            fragments.append("touch-release.config")
        if touch_identity:
            fragments.append("touch-identity.config")
        if touch_irq:
            fragments.append("touch-irq.config")
        if touch_power_wake:
            fragments.append("touch-power-wake.config")
    fragments.append("ufs.config" if ufs else "no-block.config")
    for fragment in fragments:
        subprocess.run([sys.executable, "-IB", ROOT / "pkgs/kernel/verify-config.py",
                        ROOT / "pkgs/kernel-ram-sleep" / fragment, build / ".config"],
                       check=True, stdout=subprocess.DEVNULL)
    for name in ("PM_SLEEP_DEBUG", "SUSPEND_FREEZER", "ARM_ARCH_TIMER",
                 "HZ_PERIODIC", "ARM_PSCI_FW"):
        if f"CONFIG_{name}=y".encode() not in config.splitlines():
            raise ValueError(f"Missing {name}")
    symbols = {}
    test_consumer = touch_consumer and not touch_input
    readers = {"shiba_path_read": compare, "shiba_spare_read": spare,
               "shiba_ram_touch_rails": touch_rails,
               "shiba_ram_consumer_show": test_consumer}
    functions = {"samsung_gpio_ram_assert_reset": (touch_reset, "t"),
                 "shiba_ram_touch_cycle": (touch_power and not touch_input, "t"),
                 "samsung_gpio_ram_set_reset": (touch_release, "t"),
                 "shiba_ram_touch_identity": (touch_identity and not touch_input, "t"),
                 "shiba_ram_touch_tap": (touch_irq and not touch_input, "t"),
                 "shiba_ram_touch_irq": (touch_irq and not touch_input, "t"),
                 "shiba_ram_spi_message": (touch_identity, "T"),
                 "shiba_ram_spi_probe": (touch_identity and not touch_input, "t"),
                 "shiba_ram_input_probe_ready": (touch_input, "T"),
                 "shiba_ram_input_avdd_off": (touch_input, "T"),
                 "shiba_ram_input_begin": (touch_input, "T"),
                 "shiba_ram_input_check": (touch_input, "T"),
                 "shiba_ram_input_abort": (touch_input, "T"),
                 "shiba_ram_input_ready": (touch_input, "T"),
                 "goodix_berlin_spi_probe": (touch_input, "t"),
                 "goodix_berlin_probe": (touch_input, "T"),
                 "goodix_berlin_irq": (touch_input, "t"),
                 "goodix_berlin_suspend": (touch_input, "t"),
                 "goodix_berlin_resume": (touch_input, "t"),
                 "shiba_tcpm_sink_idle": (usb_managed, "T")}
    common = "shiba_ram_consumer_probe"
    platform = "shiba_ram_platform_probe"
    reader_types = {name: [] for name in (*readers, *functions, common, platform)}
    for line in (build / "System.map").read_text().splitlines():
        addr, kind, name = line.split()
        symbols[name] = int(addr, 16)
        if name in reader_types:
            reader_types[name].append(kind)

    def offset(name):
        if name not in symbols or "_text" not in symbols:
            raise ValueError(f"Missing kernel symbol for {name}")
        pos = symbols[name] - symbols["_text"]
        if not 0 <= pos < len(raw):
            raise ValueError(f"Invalid offset for {name}")
        return pos

    for name in ("pm_suspend", "shiba_ram_sleep_init",
                 "shiba_ram_wakes_show", "wake_timeout", "ram_check", "ram_end"):
        offset(name)
    # Older platform-only kernels register the common probe directly.
    # In newer builds it can be inlined into the bus-specific callback.
    if touch_identity or platform in symbols:
        functions[platform] = (touch_consumer and not touch_identity, "t")
        readers[common] = test_consumer and common in symbols
    else:
        readers[common] = touch_consumer
    for name, required in readers.items():
        if required:
            if reader_types[name] not in (["t"], ["T"]):
                raise ValueError(f"Missing or ambiguous reader {name}")
            offset(name)
        elif reader_types[name]:
            raise ValueError(f"Unexpected reader {name}")
    for name, (required, kind) in functions.items():
        if reader_types[name] != ([kind] if required else []):
            raise ValueError(f"Unexpected kernel symbol or binding for {name}")
        if required:
            offset(name)
    boot, core = "shiba_boot_wdt_handoff_init", "shiba_watchdog_core_init"
    offset(core if core_watchdog else boot)
    if (boot if core_watchdog else core) in symbols:
        raise ValueError("Two watchdog owners")
    if core_watchdog:
        offset("s3c2410wdt_zuma_timeleft")
        offset("shiba_ram_s2idle_active")
    if (b"CONFIG_PINCTRL_ZUMA=y" in config.splitlines()) != pinctrl:
        raise ValueError("Unexpected Zuma pinctrl configuration")
    if pinctrl:
        for name in ("samsung_pinctrl_suspend", "samsung_pinctrl_resume", "zuma_of_data"):
            offset(name)
        if (b"shiba-ram-pins: " not in raw or
                (b"CONFIG_REGULATOR_FIXED_VOLTAGE=y" in config.splitlines()) != ufs):
            raise ValueError("Expected isolated pinctrl callbacks")
    if side_keys:
        for name in ("gpio_keys_probe", "evdev_connect", "samsung_gpio_ram_key_input"):
            offset(name)
    if ufs:
        enabled = {line.split("=", 1)[0].removeprefix("CONFIG_")
                   for line in config.decode().splitlines() if line.startswith("CONFIG_")}
        expected = {"SHIBA_INHERITED_CLOCKS", "SHIBA_RAM_S2IDLE_TEST",
                    "SHIBA_RAM_S2IDLE_SUPPORTED", "SHIBA_RAM_UFS_TEST",
                    "SHIBA_RAM_UFS_SUPPORTED", "SHIBA_WDT_CORE_HANDOFF",
                    "SHIBA_WDT_DIAGNOSTICS", "SHIBA_UFS_HANDOFF"}
        if usb_udc:
            expected.update(USB_UDC_OPTIONS)
            if usb_loopback:
                expected.add("SHIBA_RAM_USB_LOOPBACK")
            if rndis:
                expected.add("SHIBA_RAM_USB_RNDIS")
            if usb_tcpm:
                expected.update(USB_TCPM_OPTIONS)
            if usb_managed:
                expected.add("SHIBA_RAM_USB_MANAGED")
            if usb_touch_wake:
                expected.add("SHIBA_RAM_USB_TOUCH_WAKE")
            check_usb_udc(enabled, usb_loopback, rndis, usb_tcpm, usb_managed, usb_touch_wake)
        if power_wake:
            expected.update({"SHIBA_RAM_SIDE_KEYS", "SHIBA_RAM_KEY_WAKE"})
        if display:
            expected.update(DISPLAY_OPTIONS)
        if spi_host:
            expected.update(SPI_HOST_OPTIONS)
        if acpm_read or acpm_mfd:
            expected.add("SHIBA_RAM_ACPM_MFD" if acpm_mfd else "SHIBA_RAM_ACPM_READ")
        if touch_rails:
            expected.add("SHIBA_RAM_TOUCH_RAILS")
        if touch_provider:
            expected.add("SHIBA_RAM_TOUCH_PROVIDER")
        if touch_consumer:
            expected.add("SHIBA_RAM_TOUCH_CONSUMER")
        if touch_reset:
            expected.add("SHIBA_RAM_TOUCH_RESET")
        if touch_power:
            expected.add("SHIBA_RAM_TOUCH_POWER")
        if touch_release:
            expected.add("SHIBA_RAM_TOUCH_RELEASE")
        if touch_identity:
            expected.add("SHIBA_RAM_TOUCH_IDENTITY")
        if touch_irq:
            expected.add("SHIBA_RAM_TOUCH_IRQ")
        if touch_input:
            expected.add("SHIBA_RAM_TOUCH_INPUT")
        if touch_power_wake:
            expected.add("SHIBA_RAM_TOUCH_POWER_WAKE")
        if wlan_stop:
            expected.update({"SHIBA_RAM_WLAN_PROFILE", "SHIBA_RAM_WLAN_TEST",
                             "SHIBA_WLAN_PCIE_SNAPSHOT", "SHIBA_WLAN_PHY_TEST",
                             "SHIBA_WLAN_RETAIN_TEST", "SHIBA_WLAN_RELEASE_TEST",
                             "SHIBA_WLAN_HOST", "SHIBA_WLAN_MSI"})
            forbidden = {"PCI_LOCKLESS_CONFIG", "PCI_HOST_GENERIC", "IPV6"}
            if station is None:
                forbidden.update({"INET", "PACKET", "UNIX"})
            else:
                expected.update({"SHIBA_RAM_WLAN_STATION_PROFILE", "SHIBA_RAM_WLAN_STATION"})
                if repeat:
                    expected.add("SHIBA_RAM_WLAN_REPEAT")
                if interleave:
                    expected.add("SHIBA_RAM_WLAN_INTERLEAVE")
                if compare:
                    expected.add("SHIBA_RAM_WLAN_COMPARE")
                    forbidden.update({"SLUB_DEBUG", "SLUB_DEBUG_ON"})
                    if b"# CONFIG_SLUB_DEBUG is not set" not in config.splitlines():
                        raise ValueError("WLAN comparison requires SLUB debugging disabled")
                if spare:
                    expected.add("SHIBA_RAM_WLAN_SPARE")
            if not wlan_attach and radio is None:
                forbidden.update({"WLAN", "WIRELESS"})
            if enabled & forbidden:
                raise ValueError("Unexpected RAM PCI configuration")
            for name in ("shiba_host_prepare", "ram_idle_show", "chip_id_show", "link_store"):
                offset(name)
            if b"shiba-ram-wlan: prepare=" not in raw:
                raise ValueError("Missing WLAN host suspend check")
        if wlan_restart:
            expected.add("SHIBA_RAM_WLAN_RESTART")
            offset("shiba_ram_wakes_ready")
            if b"restart PMU sample=" not in raw or b"restart PMA wake requested" not in raw:
                raise ValueError("Missing WLAN restart check")
        if radio is not None:
            expected.update({"SHIBA_RAM_WLAN_RADIO", "SHIBA_BCM4398", "SHIBA_WLAN_CLIENT"})
            for name in ("shiba_wlan_client_begin", "shiba_wlan_client_quiesce",
                         "shiba_wlan_client_released", "shiba_activate", "dhdpcie_pci_probe"):
                offset(name)
            if (b"shiba wlan: starting firmware" not in raw or
                    b"shiba wlan: firmware country verified" not in raw or
                    b"shiba wlan: radio released" not in raw or
                    b"preflight MSI armed" in raw):
                raise ValueError("Missing DHD radio lifecycle")
        if wlan_attach:
            expected.update({"SHIBA_RAM_WLAN_ATTACH", "SHIBA_BCM4398",
                             "SHIBA_WLAN_CLIENT", "SHIBA_WLAN_CLIENT_PREFLIGHT"})
            for name in ("shiba_wlan_client_begin", "shiba_wlan_client_attached",
                         "shiba_wlan_client_released", "shiba_activate", "dhdpcie_pci_probe"):
                offset(name)
            if (b"preflight MSI armed, endpoint master disabled" not in raw or
                    b"preflight released: no endpoint DMA, MSI off, no firmware" not in raw or
                    b"shiba wlan: starting firmware" in raw):
                raise ValueError("Missing isolated DHD preflight")
        if wlan_resources:
            expected.update({"SHIBA_RAM_WLAN_RESOURCES", "SHIBA_WLAN_DMA_PREFLIGHT",
                             "SHIBA_WLAN_MSI_PREFLIGHT"})
            for name in ("shiba_dma_probe", "shiba_dma_driver"):
                offset(name)
            if b"preflight mask=36 " not in raw or b"MSI preflight virq=" not in raw:
                raise ValueError("Missing DMA or masked MSI preflight")
        if device_sleep:
            expected.add("SHIBA_RAM_UFS_DEVICE_SLEEP")
            if b"shiba-ram-ufs: device %s cycle=" not in raw:
                raise ValueError("Missing UFS device power observation")
        if hibern8:
            expected.add("SHIBA_RAM_UFS_HIBERN8")
            offset("shiba_h8_cycles_show")
            if b"shiba-ram-h8: enter" not in raw or b"shiba-ram-h8: exit" not in raw:
                raise ValueError("Missing Hibern8 observations")
        if ({key for key in enabled if key.startswith("SHIBA_")} != expected or
                enabled & {"SCSI_UFS_CRYPTO", "RPMB"}):
            raise ValueError("Unexpected UFS profile or write grant")

        def early(name):
            entries = [addr for symbol, addr in symbols.items()
                       if symbol.startswith("__initcall") and symbol.endswith(name + "early")]
            if len(entries) != 1:
                raise ValueError(f"Missing or ambiguous early initcall {name}")
            return entries[0]

        if early(core) >= early("shiba_ufs_handoff_init"):
            raise ValueError("UFS needs the core watchdog handoff first")
        if usb_udc:
            if early("shiba_usb_handoff_init") >= early(core):
                raise ValueError("The USB handoff must set up secure PMU access before the watchdog")
            for name in ("shiba_usb_handoff_init", "snps_eusb2_hsphy_probe", "exynos5_usbdrd_phy_probe",
                         "dwc3_probe", "dwc3_plat_suspend", "dwc3_plat_resume", "dwc3_gadget_init",
                         "dwc3_gadget_suspend", "dwc3_gadget_resume", "usb_add_gadget"):
                offset(name)
            check_usb_kernel(raw, usb_loopback, rndis, usb_tcpm, usb_managed)
            if rndis:
                for name in ("rndis_bind", "rndis_set_alt", "gether_connect", "configfs_composite_bind"):
                    offset(name)
            if usb_tcpm:
                for name in ("shiba_hsi2c11_adapter_init", "exynos_usi_resume_noirq", "exynos5_i2c_probe",
                             "exynos5_i2c_suspend_noirq", "exynos5_i2c_resume_noirq", "shiba_tcpm_probe",
                             "zuma_hsi2c_suspend", "zuma_hsi2c_resume", "shiba_tcpm_suspend", "shiba_tcpm_resume",
                             "shiba_tcpc_irq_thread", "tcpci_register_port", "tcpm_register_port",
                             "usb_role_switch_register"):
                    offset(name)
            if usb_loopback:
                for name in ("zero_bind", "loopback_bind", "loopback_complete", "usb_composite_probe"):
                    offset(name)
        # GCC specializes the retained-state check when every phase expects active mode.
        guards = [name for name in symbols
                  if re.fullmatch(r"shiba_ufs_retained(?:\.constprop\.[0-9]+)?", name)]
        if len(guards) != 1:
            raise ValueError("Missing or ambiguous UFS retained-state guard")
        for name in ("shiba_ufs_handoff_init", guards[0], "ufshcd_queuecommand",
                     "ufshcd_system_suspend", "ufshcd_system_resume"):
            offset(name)
        if (b"Shiba first-probe read-only policy" not in raw or
                b"shiba-ram-ufs: gph5-" not in raw or b"shiba-ram-ufs: gpp0-1" not in raw):
            raise ValueError("Missing UFS read-only policy or retention check")
    version = profile_version(core_watchdog, pinctrl, ufs, hibern8, device_sleep,
                              wlan_stop, wlan_restart, wlan_resources, wlan_attach, radio, station,
                              repeat, compare, spare, interleave, depart, joined, side_keys, power_wake,
                              display, spi_host, acpm_read, acpm_mfd,
                              touch_rails, touch_provider, touch_consumer, touch_reset, touch_power,
                              touch_release, touch_identity, touch_irq, touch_input, touch_power_wake,
                              usb_udc, usb_loopback, rndis, usb_tcpm, usb_replug, usb_managed, usb_touch_wake)
    if f'CONFIG_LOCALVERSION="-shiba-ram-sleep{version}"'.encode() not in config.splitlines():
        raise ValueError("Unexpected kernel profile")
    banners = tuple(f"Linux version {release}-shiba-ram-sleep{version} ".encode()
                    for release in ram_releases(version))
    if raw[56:60] != b"ARMd" or not raw.startswith(banners, offset("linux_banner")):
        raise ValueError("Unexpected kernel")
    if gzip.decompress(raw[offset("kernel_config_data"):offset("kernel_config_data_end")]) != config:
        raise ValueError("Embedded configuration mismatch")
    size, = struct.unpack_from("<Q", raw, offset("__initramfs_size"))
    pos = offset("__initramfs_start")
    archive = (build / "usr/shiba-sleep.cpio").read_bytes()
    if size != len(archive) or raw[pos:pos + size] != archive:
        raise ValueError("Embedded RAM filesystem mismatch")
    # PID 1 carries the same basename in its /proc path inside the archive.
    for marker, required in ((b"shiba_skb_path\0", compare), (b"shiba_spare\0", spare)):
        if raw.count(marker, 0, pos) + raw.count(marker, pos + size) != int(required):
            raise ValueError("Unexpected allocation counter profile")
    files, _ = handheld["read_archive"](archive)
    allowed = {"init", "dev", "dev/console", "dev/kmsg", "sys"}
    if rndis:
        import shiba_ram_rndis
        allowed.update(shiba_ram_rndis.verify(files, usb_rndis))
    if radio is not None:
        import shiba_ram_radio
        allowed.update(shiba_ram_radio.verify(files, radio))
    if station is not None:
        allowed.update(shiba_ram_radio.verify_station(files, station))
    if set(files) != allowed:
        raise ValueError("Unexpected RAM filesystem contents")
    if any(files[name].mode != (stat.S_IFDIR | 0o755) for name in ("dev", "sys")):
        raise ValueError("Missing RAM filesystem directories")
    for path, dev in (("dev/kmsg", (1, 11)), ("dev/console", (5, 1))):
        f = files[path]
        numbers = tuple(int(f.encoded[n:n + 8], 16) for n in (78, 86))
        if f.mode != (stat.S_IFCHR | 0o600) or numbers != dev:
            raise ValueError("Bad character device")
    data = files["init"].content()
    if files["init"].mode != (stat.S_IFREG | 0o755) or data != init.read_bytes():
        raise ValueError("Embedded init mismatch")
    verify_init(data)
    check_usb_init(data, usb_udc, usb_loopback, rndis, usb_tcpm, usb_replug, usb_managed)
    if (b"shiba-ram-init: display step=" in data) != display:
        raise ValueError("Init does not match the display profile")
    if display:
        for name in ("shiba_reserve_scanout", "shiba_register_scanout", "shiba_ram_scanout_ready",
                     "shiba_display_handoff_probe_init", "shiba_dsim_brightness_init",
                     "shiba_ram_display_blank", "shiba_ram_display_restore"):
            offset(name)
        for marker in (b"/dev/fb0\0", b"/sys/class/backlight/shoreline/actual_brightness\0",
                       b"/sys/class/drm/card0-Unknown-1/enabled\0", b"blue\0", b"green\0"):
            if marker not in data:
                raise ValueError("Missing framebuffer or brightness check")
    check_spi_init(data, spi_host, touch_identity)
    if spi_host:
        for name in ("shiba_spi20_adapter_init", "exynos_usi_resume_noirq",
                     "s3c64xx_spi_suspend", "s3c64xx_spi_resume"):
            offset(name)
        if any(marker not in raw for marker in (b"shiba-ram-spi: host suspended",
                                               b"shiba-ram-spi: host resumed")):
            raise ValueError("Missing SPI host suspend or resume check")
    check_acpm_init(data, acpm_read, acpm_mfd, touch_rails, touch_provider)
    check_consumer_init(data, touch_consumer, touch_reset, touch_power, touch_release,
                        touch_identity, touch_irq, touch_input)
    if touch_input:
        for name in ("shiba_ram_touch_drive", "shiba_ram_touch_update", "goodix_berlin_pm_ops"):
            offset(name)
        if any(name.startswith(("shiba_ram_consumer", "shiba_ram_touch_layout")) for name in symbols):
            raise ValueError("Unexpected synthetic consumer in the Goodix input profile")
    if acpm_read or acpm_mfd:
        for name in ("acpm_probe", "acpm_pmic_read_reg",
                     "shiba_ram_acpm_id_show", "shiba_ram_acpm_ready"):
            offset(name)
        for name, required in (("shiba_ram_acpm_probe", not touch_provider),
                               ("shiba_ram_acpm_provider_probe", touch_provider),
                               ("s2mpg14_regulator_probe", touch_provider)):
            if required:
                offset(name)
            elif name in symbols:
                raise ValueError(f"Unexpected ACPM probe {name}")
    if acpm_mfd:
        for name in ("shiba_acpm_mfd_probe", "sec_pmic_acpm_probe"):
            offset(name)
    check_power_init(data, power_wake, spi_host, touch_power_wake)
    if power_wake:
        for name in ("shiba_ram_key_irq_show", "shiba_ram_key_set_wake", "shiba_ram_key_edge",
                     "shiba_ram_key_resume", "zuma_ram_key_wake", "ram_key_prepare_late"):
            offset(name)
        for attr in (b"/sys/power/state", b"/sys/kernel/shiba_ram_key_irq"):
            if attr not in data:
                raise ValueError("Missing Power wake check")
    if (b"shiba-ram-init: keys ready" in data) != (side_keys and not power_wake):
        raise ValueError("Init does not match the side key profile")
    if side_keys and not power_wake and b"/sys/power/" in data:
        raise ValueError("Awake key test must not request system suspend")
    if (b"/dev/watchdog0\0" in data) != core_watchdog:
        raise ValueError("Init does not match the watchdog profile")
    if (b"/sys/bus/platform/drivers/samsung-pinctrl\0" in data) != pinctrl:
        raise ValueError("Init does not match the pinctrl profile")
    if (b"shiba-ram-init: ufs step=" in data) != ufs:
        raise ValueError("Init does not match the UFS profile")
    if (b"/shiba_h8_cycles\0" in data) != hibern8:
        raise ValueError("Init does not match the Hibern8 profile")
    if (b"/attributes/current_power_mode\0" in data) != device_sleep:
        raise ValueError("Init does not match the UFS device sleep profile")
    if (b"shiba-ram-init: wlan cycle=" in data) != wlan_stop:
        raise ValueError("Init does not match the WLAN profile")
    if (b"restart\0" in data) != wlan_restart:
        raise ValueError("Init does not match the WLAN restart profile")
    if ((b"shiba-ram-init: resources cycle=" in data) != wlan_resources or
            (b"shiba-wlan-dma\0" in data) != wlan_resources):
        raise ValueError("Init does not match the WLAN resource profile")
    if ((b"shiba-ram-init: attach cycle=" in data) != wlan_attach or
            (b"shiba-ram-init: radio cycle=" in data) != (radio is not None) or
            (b"/sys/kernel/shiba_wifi_activate\0" in data) != (wlan_attach or radio is not None)):
        raise ValueError("Init does not match the DHD profile")
    for marker in (b"shiba-ram-init: station cycle=", b"/bin/wpa_supplicant\0", b"/station.conf\0"):
        if (marker in data) != (station is not None):
            raise ValueError("Init does not match the station profile")
    if (b"shiba-ram-init: repeat cycle=" in data) != repeat:
        raise ValueError("Init does not match the repeated WLAN profile")
    if (b"shiba-ram-init: interleave" in data) != interleave:
        raise ValueError("Init does not match the interleaved wake profile")
    for marker in (b"/sys/kernel/shiba_wifi_joined\0", b"shiba-ram-init: joined cycle="):
        if (marker in data) != joined:
            raise ValueError("Init does not match the join completion profile")
    for marker in (b"/proc/shiba_skb_path\0", b"/freezer_test\0", b"/sys/power/pm_freeze_timeout\0",
                   b"shiba-ram-init: compare thaw=", b"shiba-ram-init: unix cycle=",
                   b"shiba-ram-init: tcp cycle="):
        if (marker in data) != compare:
            raise ValueError("Init does not match the WLAN comparison profile")
    if compare and (b"/sys/power/pm_test\0" in data or b"/sys/power/state\0" in data):
        raise ValueError("WLAN comparison must not request system suspend")
    for marker in (b"/proc/shiba_spare\0", b"shiba-ram-init: spare cycle="):
        if (marker in data) != spare:
            raise ValueError("Init does not match the spare counter profile")
    return raw


def ram_cmdline(version):
    cmdline = handheld["HEADER"]["--cmdline"].replace("rdinit=/init ", "")
    cmdline = cmdline.replace("shiba_trial=handheld-1", f"shiba_trial=ram-sleep-{version}")
    if 7 <= version <= 18:
        cmdline += " pcie_aspm=off"
    if version == 37:
        cmdline += " g_zero.loopdefault=1"
    return cmdline + " reboot=warm"


def pack(build, init, audit, output, core_watchdog=False, pinctrl=False, ufs=False,
         hibern8=False, device_sleep=False, wlan_stop=False, wlan_restart=False, wlan_resources=False,
         wlan_attach=False, wlan_radio_us=None, regdb=None, wlan_station_us=None, station_tools=None,
         wlan_repeat_us=None, wlan_compare_us=None, wlan_spare_us=None, wlan_interleave_us=None,
         wlan_depart_us=None, wlan_joined_us=None, side_keys=False, power_wake=False,
         power_wake_ufs=False, power_wake_display=False, spi_host=False, acpm_read=False, acpm_mfd=False,
         touch_rails=False, touch_provider=False, touch_consumer=False,
         touch_reset=False, touch_power=False, touch_release=False, touch_identity=False,
         touch_irq=False, touch_input=False, touch_power_wake=False,
         usb_udc=False, usb_loopback=False, usb_rndis=None, usb_tcpm=None, usb_replug=None, usb_managed=None,
         usb_touch_wake=None):
    handheld["verify_stock"](json.loads(audit.read_bytes()))
    station = None
    modes = [args for args in (wlan_station_us, wlan_repeat_us, wlan_compare_us, wlan_spare_us,
                              wlan_interleave_us, wlan_depart_us, wlan_joined_us)
             if args is not None]
    display_choices = (power_wake_display, spi_host, acpm_read, acpm_mfd,
                       touch_rails, touch_provider, touch_consumer, touch_reset, touch_power,
                       touch_release, touch_identity, touch_irq, touch_input, touch_power_wake)
    display = any(display_choices)
    sessions = [arg for arg in (usb_rndis, usb_tcpm, usb_replug, usb_managed, usb_touch_wake) if arg is not None]
    if len(sessions) > 1:
        raise ValueError("Select a single USB profile")
    managed = usb_managed is not None
    replug = managed or usb_replug is not None
    combined = usb_touch_wake is not None
    tcpm = replug or combined or usb_tcpm is not None
    usb_rndis = sessions[0] if sessions else None
    rndis = usb_rndis is not None
    if usb_loopback or rndis:
        if usb_udc or (usb_loopback and rndis):
            raise ValueError("Select a single USB profile")
        usb_udc = True
    if usb_udc:
        if any((display, side_keys, power_wake, power_wake_ufs, device_sleep, ufs, hibern8, core_watchdog, pinctrl,
                wlan_stop, wlan_restart, wlan_resources, wlan_attach, modes, wlan_radio_us is not None)):
            raise ValueError("Choose a single USB or storage profile")
        if combined:
            display = touch_power_wake = True
    if power_wake_ufs or display:
        if (sum((power_wake_ufs, *display_choices, combined)) != 1
                or any((side_keys, power_wake, ufs, hibern8, device_sleep))):
            raise ValueError("Choose a single RAM key and storage profile")
        touch_input = touch_input or touch_power_wake
        touch_irq = touch_irq or touch_input
        touch_identity = touch_identity or touch_irq
        touch_release = touch_release or touch_identity
        touch_power = touch_power or touch_release
        touch_reset = touch_reset or touch_power
        touch_consumer = touch_consumer or touch_reset
        touch_provider = touch_provider or touch_consumer
        touch_rails = touch_rails or touch_provider
        acpm_mfd = acpm_mfd or touch_rails
        spi_host = spi_host or acpm_read or acpm_mfd
        power_wake = device_sleep = True
    if usb_udc:
        core_watchdog = pinctrl = ufs = hibern8 = device_sleep = True
    if side_keys and power_wake:
        raise ValueError("Choose a single key profile")
    if (side_keys or power_wake) and (modes or wlan_radio_us is not None or station_tools is not None or regdb is not None):
        raise ValueError("Side keys do not take radio inputs")
    if len(modes) > 1:
        raise ValueError("Expected only one station mode")
    wlan_station_us = modes[0] if modes else None
    spare = wlan_spare_us is not None
    compare = spare or wlan_compare_us is not None
    joined = wlan_joined_us is not None
    depart = joined or wlan_depart_us is not None
    interleave = depart or wlan_interleave_us is not None
    repeat = compare or interleave or wlan_repeat_us is not None
    if (wlan_station_us is None) != (station_tools is None):
        raise ValueError("Expected both the station session and public tools")
    if wlan_station_us is not None:
        if wlan_radio_us is not None:
            raise ValueError("Expected only one radio mode")
        import shiba_ram_radio
        wlan_radio_us, session = wlan_station_us
        station = shiba_ram_radio.station_files(station_tools, session)
    if (wlan_radio_us is None) != (regdb is None):
        raise ValueError("Provide both the private firmware and the regulatory database")
    radio = None
    if wlan_radio_us is not None or rndis:
        import shiba_ram_radio
        shiba_ram_radio.check_destination(output)
    if wlan_radio_us is not None:
        radio = shiba_ram_radio.inputs(wlan_radio_us, regdb)
    raw = verify(build, init, core_watchdog, pinctrl, ufs, hibern8, device_sleep,
                 wlan_stop, wlan_restart, wlan_resources, wlan_attach, radio, station,
                 repeat, compare, spare, interleave, depart, joined, side_keys, power_wake,
                 display, spi_host, acpm_read, acpm_mfd,
                 touch_rails, touch_provider, touch_consumer, touch_reset, touch_power,
                 touch_release, touch_identity, touch_irq, touch_input, touch_power_wake,
                 usb_udc, usb_loopback, usb_rndis, tcpm, replug, managed, combined)
    version = profile_version(core_watchdog, pinctrl, ufs, hibern8, device_sleep,
                              wlan_stop, wlan_restart, wlan_resources, wlan_attach, radio, station,
                              repeat, compare, spare, interleave, depart, joined, side_keys, power_wake,
                              display, spi_host, acpm_read, acpm_mfd,
                              touch_rails, touch_provider, touch_consumer, touch_reset, touch_power,
                              touch_release, touch_identity, touch_irq, touch_input, touch_power_wake,
                              usb_udc, usb_loopback, rndis, tcpm, replug, managed, combined)
    header = {"--header_version": "4", "--os_version": "17.0.0", "--os_patch_level": "2026-12",
              "--cmdline": ram_cmdline(version)}
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        payload = Path(directory) / "Image.lz4"
        empty = Path(directory) / "empty"
        empty.touch()
        with payload.open("xb") as stream:
            handheld["write_legacy_kernel"](stream, raw)
        if subprocess.check_output(["lz4", "-dc", payload]) != raw:
            raise ValueError("Kernel compression did not round trip")
        report = handheld["publish"](header, {"--kernel": payload, "--ramdisk": empty}, output)
        return {**report, "raw": hashlib.sha256(raw).hexdigest(), "header_version": 4}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--core-watchdog", action="store_true")
    profile.add_argument("--pinctrl", action="store_true")
    profile.add_argument("--side-keys", action="store_true")
    profile.add_argument("--power-wake", action="store_true")
    profile.add_argument("--power-wake-ufs", action="store_true")
    profile.add_argument("--power-wake-display", action="store_true")
    profile.add_argument("--spi-host", action="store_true")
    profile.add_argument("--acpm-read", action="store_true")
    profile.add_argument("--acpm-mfd", action="store_true")
    profile.add_argument("--touch-rails", action="store_true")
    profile.add_argument("--touch-provider", action="store_true")
    profile.add_argument("--touch-consumer", action="store_true")
    profile.add_argument("--touch-reset", action="store_true")
    profile.add_argument("--touch-power", action="store_true")
    profile.add_argument("--touch-release", action="store_true")
    profile.add_argument("--touch-identity", action="store_true")
    profile.add_argument("--touch-irq", action="store_true")
    profile.add_argument("--touch-input", action="store_true")
    profile.add_argument("--touch-power-wake", action="store_true")
    profile.add_argument("--ufs", action="store_true")
    profile.add_argument("--hibern8", action="store_true")
    profile.add_argument("--device-sleep", action="store_true")
    profile.add_argument("--usb-udc", action="store_true")
    profile.add_argument("--usb-loopback", action="store_true")
    profile.add_argument("--usb-rndis", type=Path, metavar="SESSION")
    profile.add_argument("--usb-tcpm", type=Path, metavar="SESSION")
    profile.add_argument("--usb-replug", type=Path, metavar="SESSION")
    profile.add_argument("--usb-managed", type=Path, metavar="SESSION")
    profile.add_argument("--usb-touch-wake", type=Path, metavar="SESSION")
    profile.add_argument("--wlan-stop", action="store_true")
    profile.add_argument("--wlan-restart", action="store_true")
    profile.add_argument("--wlan-resources", action="store_true")
    profile.add_argument("--wlan-attach", action="store_true")
    profile.add_argument("--wlan-radio-us", type=Path)
    profile.add_argument("--wlan-station-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    profile.add_argument("--wlan-repeat-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    profile.add_argument("--wlan-compare-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    profile.add_argument("--wlan-spare-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    profile.add_argument("--wlan-interleave-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    profile.add_argument("--wlan-depart-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    profile.add_argument("--wlan-joined-us", type=Path, nargs=2, metavar=("FIRMWARE", "SESSION"))
    parser.add_argument("--station-tools", type=Path)
    parser.add_argument("--regdb", type=Path)
    for option in ("build", "init", "audit", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    print(json.dumps(pack(**vars(parser.parse_args())), sort_keys=True))

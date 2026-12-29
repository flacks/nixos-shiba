#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the RAM profile and installed return independently, without a phone."""

from pathlib import Path
import runpy
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
checker = runpy.run_path(str(ROOT / "tests/ram-sleep.py"))
packer = runpy.run_path(str(ROOT / "tools/shiba-ram-sleep.py"))
RC = "7.3.0-rc7"
STABLE = "7.3.11"


class BootReleases(unittest.TestCase):
    def test_profiles(self):
        for profile in range(1, 43):
            cmdline = packer["ram_cmdline"](profile).split()
            self.assertIn(f"shiba_trial=ram-sleep-{profile}", cmdline)
            self.assertEqual(cmdline.count("pcie_aspm=off"), int(7 <= profile <= 18))
            self.assertEqual([arg for arg in cmdline if arg.startswith("g_zero.")],
                             ["g_zero.loopdefault=1"] if profile == 37 else [])
            for ram in (RC, STABLE):
                allowed = profile < 15 if ram == RC else profile >= 13
                self.assertEqual(ram in packer["ram_releases"](profile), allowed)
                for installed in (RC, STABLE):
                    first = f"Linux version {ram}-shiba-ram-sleep{profile} build"
                    last = f"Linux version {installed}-shiba-mobile-root1 build"
                    lines = [first, "events", last]
                    with self.subTest(profile=profile, ram=ram, installed=installed):
                        parse = checker["boot_window"]
                        if allowed:
                            self.assertEqual(parse(lines, installed), (lines[:2], ram, profile))
                        else:
                            with self.assertRaises(ValueError):
                                parse(lines, installed)
                        with self.assertRaises(ValueError):
                            parse(lines, RC if installed == STABLE else STABLE)

    def test_interleave_selection(self):
        common = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                      device_sleep=True, wlan_stop=True, wlan_restart=True,
                      radio=True, station=True, repeat=True)
        version = packer["profile_version"]
        self.assertEqual(version(**common), 13)
        self.assertEqual(version(**common, compare=True), 14)
        self.assertEqual(version(**common, compare=True, spare=True), 15)
        self.assertEqual(version(**common, interleave=True), 16)
        self.assertEqual(version(**common, interleave=True, depart=True), 17)
        self.assertEqual(version(**common, interleave=True, depart=True, joined=True), 18)

        # Reject inconsistent requests before reading the firmware or the init.
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            config = build / ".config"
            config.write_text("CONFIG_SHIBA_RAM_WLAN_INTERLEAVE=y\n")
            verify = packer["verify"]
            for flags in (dict(), dict(interleave=True, compare=True), dict(interleave=True, joined=True),
                          dict(interleave=True, repeat=False), dict(interleave=True, station=None)):
                with self.subTest(flags=flags), self.assertRaises(ValueError):
                    verify(build, build / "init", **(common | flags))
            config.write_text("# CONFIG_SHIBA_RAM_WLAN_INTERLEAVE is not set\n")
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, interleave=True)
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, depart=True)
            config.write_text("CONFIG_SHIBA_RAM_WLAN_INTERLEAVE=y\n")
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, interleave=True, depart=True)
            image.write_bytes(b"shiba wlan: depart cycle=")
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, interleave=True)
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, interleave=True, depart=True, joined=True)
            image.write_bytes(b"shiba wlan: depart cycle=\0shiba_wifi_joined\0")
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, interleave=True, depart=True)

    def test_spi_host_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False,
                    power_wake=True, display=True)
        self.assertEqual(version(**base), 22)
        self.assertEqual(version(**base, spi_host=True), 23)
        for flags in (dict(power_wake=False), dict(display=False), dict(device_sleep=False),
                      dict(wlan_stop=True), dict(radio=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), spi_host=True)

    def test_spi_host_isolation(self):
        check = packer["check_spi_host"]
        enabled = {"SPI", "SPI_MASTER", "SPI_S3C64XX", "SPI_DYNAMIC", "EXYNOS_USI"}
        check(enabled)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name})
        for name in ("SPI_SPIDEV", "SPI_GPIO", "INPUT_TOUCHSCREEN", "TOUCHSCREEN_GOODIX_BERLIN_SPI"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name})

    def test_acpm_read_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False,
                    power_wake=True, display=True, spi_host=True, acpm_read=True)
        self.assertEqual(version(**base), 24)
        for flags in (dict(spi_host=False), dict(display=False), dict(power_wake=False),
                      dict(device_sleep=False), dict(wlan_stop=True), dict(station=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags))

    def test_acpm_read_isolation(self):
        check = packer["check_acpm_read"]
        required = {"SHIBA_RAM_ACPM_READ", "MAILBOX", "EXYNOS_ACPM_PROTOCOL"}
        fragment = ROOT / "pkgs/kernel-ram-sleep/acpm.config"
        self.assertCountEqual(fragment.read_text().splitlines(), [f"CONFIG_{name}=y" for name in required])
        enabled = required | {"REGULATOR_FIXED_VOLTAGE", "MFD_CORE", "MFD_SYSCON"}
        check(enabled)
        for name in required:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name})
        for name in ("EXYNOS_MBOX", "PL320_MBOX", "MAILBOX_TEST", "EXYNOS_ACPM_CLK",
                     "I2C_SHIBA_ACPM", "MFD_SEC_ACPM", "MFD_SEC_CORE", "REGULATOR_S2MPG14"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name})

    def test_acpm_mfd_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False,
                    power_wake=True, display=True, spi_host=True, acpm_mfd=True)
        self.assertEqual(version(**base), 25)
        for flags in (dict(acpm_read=True), dict(spi_host=False), dict(display=False),
                      dict(power_wake=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags))

    def test_acpm_mfd_isolation(self):
        check = packer["check_acpm_read"]
        required = {"SHIBA_RAM_ACPM_MFD", "MAILBOX", "EXYNOS_ACPM_PROTOCOL",
                    "I2C_SHIBA_ACPM", "MFD_SEC_ACPM"}
        fragment = ROOT / "pkgs/kernel-ram-sleep/acpm-mfd.config"
        self.assertCountEqual(fragment.read_text().splitlines(), [f"CONFIG_{name}=y" for name in required])
        enabled = required | {"REGULATOR_FIXED_VOLTAGE", "MFD_CORE", "MFD_SYSCON",
                              "MFD_SEC_CORE", "REGMAP_IRQ"}
        check(enabled, acpm_mfd=True)
        with self.assertRaises(ValueError):
            check(enabled)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, acpm_mfd=True)
        for name in ("SHIBA_RAM_ACPM_READ", "EXYNOS_MBOX", "MFD_SEC_I2C", "REGULATOR_S2MPG14"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, acpm_mfd=True)

    def test_acpm_init(self):
        check = packer["check_acpm_init"]
        marker = b"shiba-ram-init: acpm step="
        direct = b"/sys/bus/platform/drivers/shiba-ram-acpm/acpm_mfd_bus@15500000/shiba_ram_acpm_id\0"
        mfd = b"/sys/bus/platform/drivers/s2mpg14-regulator/s2mpg14-regulator/shiba_ram_acpm_id\0"
        for read, child, path in ((True, False, direct), (False, True, mfd)):
            check(marker + path, read, child)
            for data in (marker, path, marker + direct + mfd, marker + (mfd if read else direct)):
                with self.subTest(read=read, data=data), self.assertRaises(ValueError):
                    check(data, read, child)

    def test_touch_rails_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False,
                    power_wake=True, display=True, spi_host=True, acpm_mfd=True)
        self.assertEqual(version(**base), 25)
        self.assertEqual(version(**base, touch_rails=True), 26)
        for flags in (dict(acpm_mfd=False), dict(acpm_mfd=False, acpm_read=True), dict(spi_host=False),
                      dict(display=False), dict(power_wake=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_rails=True)
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-rails.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_RAILS=y"])

    def test_touch_rails_init(self):
        check = packer["check_acpm_init"]
        path = b"/sys/bus/platform/drivers/s2mpg14-regulator/s2mpg14-regulator/shiba_ram_acpm_id\0"
        id_only = path + b"shiba-ram-init: acpm step=%u id=match"
        rails = id_only + b" rails=match"
        check(rails, acpm_read=False, acpm_mfd=True, touch_rails=True)
        check(id_only, acpm_read=False, acpm_mfd=True)
        with self.assertRaises(ValueError):
            check(rails, acpm_read=False, acpm_mfd=True)
        with self.assertRaises(ValueError):
            check(id_only, acpm_read=False, acpm_mfd=True, touch_rails=True)

    def test_touch_rails_config(self):
        verify = packer["verify"]
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            config = build / ".config"
            for enabled, requested, mfd in ((False, True, True), (True, False, True), (True, True, False)):
                config.write_text("CONFIG_SHIBA_RAM_TOUCH_RAILS=y\n" if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, mfd=mfd), self.assertRaisesRegex(
                        ValueError, "RAM touch rail configuration"):
                    verify(build, build / "init", power_wake=True, device_sleep=True, display=True,
                           spi_host=True, acpm_mfd=mfd, touch_rails=requested)

    def test_touch_provider_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False,
                    power_wake=True, display=True, spi_host=True, acpm_mfd=True, touch_rails=True)
        self.assertEqual(version(**base), 26)
        self.assertEqual(version(**base, touch_provider=True), 27)
        for flags in (dict(touch_rails=False), dict(acpm_mfd=False), dict(acpm_read=True),
                      dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_provider=True)

    def test_touch_provider_config(self):
        check = packer["check_acpm_read"]
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-provider.config"
        added = {"REGULATOR_S2MPG14", "SHIBA_RAM_TOUCH_PROVIDER"}
        self.assertCountEqual(fragment.read_text().splitlines(), [f"CONFIG_{name}=y" for name in added])
        enabled = added | {"MAILBOX", "EXYNOS_ACPM_PROTOCOL", "I2C_SHIBA_ACPM", "MFD_SEC_ACPM",
                           "REGULATOR_FIXED_VOLTAGE", "MFD_CORE", "MFD_SYSCON", "MFD_SEC_CORE",
                           "REGMAP_IRQ", "SHIBA_RAM_ACPM_MFD", "SHIBA_RAM_TOUCH_RAILS"}
        check(enabled, acpm_mfd=True, touch_provider=True)
        with self.assertRaises(ValueError):
            check(enabled, acpm_mfd=True)
        for name in added | {"REGULATOR_FIXED_VOLTAGE"}:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, acpm_mfd=True, touch_provider=True)
        for name in ("REGULATOR_S2MPG15", "REGULATOR_GPIO", "EXYNOS_MBOX", "MFD_SEC_I2C"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, acpm_mfd=True, touch_provider=True)

    def test_touch_provider_init(self):
        check = packer["check_acpm_init"]
        path = b"/sys/bus/platform/drivers/s2mpg14-regulator/s2mpg14-regulator/shiba_ram_acpm_id\0"
        marker = path + b"shiba-ram-init: acpm step=%u id=match rails=match"
        flags = dict(acpm_read=False, acpm_mfd=True, touch_rails=True)
        check(marker + b" provider=2", **flags, touch_provider=True)
        with self.assertRaises(ValueError):
            check(marker + b" provider=2", **flags)
        for suffix in (b"", b" provider=1", b" provider=3", b" provider=20"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                check(marker + suffix, **flags, touch_provider=True)

    def test_touch_consumer_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False, power_wake=True,
                    display=True, spi_host=True, acpm_mfd=True, touch_rails=True, touch_provider=True)
        self.assertEqual(version(**base), 27)
        self.assertEqual(version(**base, touch_consumer=True), 28)
        for flags in (dict(touch_provider=False), dict(touch_rails=False), dict(acpm_mfd=False),
                      dict(acpm_read=True), dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_consumer=True)

    def test_touch_consumer_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-consumer.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_CONSUMER=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for enabled, requested, provider in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, provider=provider), self.assertRaisesRegex(
                        ValueError, "RAM touch consumer configuration"):
                    packer["verify"](build, build / "init", power_wake=True, device_sleep=True, display=True,
                                     spi_host=True, acpm_mfd=True, touch_rails=True,
                                     touch_provider=provider, touch_consumer=requested)

    def test_touch_consumer_init(self):
        check = packer["check_consumer_init"]
        path = b"/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer\0"
        marker = b"shiba-ram-init: consumer step=%u match"
        check(path + marker, True)
        check(b"", False)
        for enabled, data in ((False, path + marker), (True, path), (True, marker), (True, b""),
                              (False, path), (False, marker), (True, path + b"shiba-ram-init: consumer step=%u")):
            with self.subTest(enabled=enabled, data=data), self.assertRaises(ValueError):
                check(data, enabled)

    def test_touch_reset_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False, power_wake=True,
                    display=True, spi_host=True, acpm_mfd=True, touch_rails=True,
                    touch_provider=True, touch_consumer=True)
        self.assertEqual(version(**base), 28)
        self.assertEqual(version(**base, touch_reset=True), 29)
        for flags in (dict(touch_consumer=False), dict(touch_provider=False), dict(acpm_mfd=False),
                      dict(acpm_read=True), dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_reset=True)

    def test_touch_reset_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-reset.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_RESET=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for enabled, requested, consumer in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, consumer=consumer), self.assertRaisesRegex(
                        ValueError, "RAM touch reset configuration"):
                    packer["verify"](build, build / "init", power_wake=True, device_sleep=True, display=True,
                                     spi_host=True, acpm_mfd=True, touch_rails=True, touch_provider=True,
                                     touch_consumer=consumer, touch_reset=requested)

    def test_touch_reset_init(self):
        check = packer["check_consumer_init"]
        path = b"/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer\0"
        previous = b"shiba-ram-init: consumer step=%u match"
        marker = b"shiba-ram-init: reset step=%u output-low"
        expected = b"output-low\n\0"
        check(path + marker + b"\n\0" + expected, True, True)
        for data in (path + previous, path + marker, path + expected, marker + expected,
                     path + marker + expected + previous, path + marker + b"output-high\n\0"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check(data, True, True)
        for extra in (marker, expected):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check(path + previous + extra, True, False)

    def test_touch_power_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False, power_wake=True,
                    display=True, spi_host=True, acpm_mfd=True, touch_rails=True,
                    touch_provider=True, touch_consumer=True, touch_reset=True)
        self.assertEqual(version(**base), 29)
        self.assertEqual(version(**base, touch_power=True), 30)
        for flags in (dict(touch_reset=False), dict(touch_consumer=False), dict(acpm_mfd=False),
                      dict(acpm_read=True), dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_power=True)

    def test_touch_power_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-power.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_POWER=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for enabled, requested, reset in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, reset=reset), self.assertRaisesRegex(
                        ValueError, "RAM touch power configuration"):
                    packer["verify"](build, build / "init", power_wake=True, device_sleep=True, display=True,
                                     spi_host=True, acpm_mfd=True, touch_rails=True, touch_provider=True,
                                     touch_consumer=True, touch_reset=reset, touch_power=requested)

    def test_touch_power_init(self):
        check = packer["check_consumer_init"]
        path = b"/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer\0"
        marker = b"shiba-ram-init: power step=%u off"
        expected = b"cycle-off\n\0"
        previous = b"shiba-ram-init: reset step=%u output-low"
        low = b"output-low\n\0"
        valid = path + marker + b"\n\0" + expected
        check(valid, True, True, True)
        for data in (path + marker, path + expected, marker + expected, valid + previous, valid + low,
                     path + previous + low, valid + b"shiba-ram-init: consumer step=%u match"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check(data, True, True, True)
        for extra in (marker, expected):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check(path + previous + low + extra, True, True)

    def test_touch_release_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False, power_wake=True,
                    display=True, spi_host=True, acpm_mfd=True, touch_rails=True,
                    touch_provider=True, touch_consumer=True, touch_reset=True, touch_power=True)
        self.assertEqual(version(**base), 30)
        self.assertEqual(version(**base, touch_release=True), 31)
        for flags in (dict(touch_power=False), dict(touch_reset=False), dict(touch_consumer=False),
                      dict(acpm_read=True), dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_release=True)

    def test_touch_release_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-release.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_RELEASE=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for enabled, requested, power in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, power=power), self.assertRaisesRegex(
                        ValueError, "RAM touch release configuration"):
                    packer["verify"](build, build / "init", power_wake=True, device_sleep=True, display=True,
                                     spi_host=True, acpm_mfd=True, touch_rails=True, touch_provider=True,
                                     touch_consumer=True, touch_reset=True, touch_power=power, touch_release=requested)

    def test_touch_release_init(self):
        check = packer["check_consumer_init"]
        path = b"/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer\0"
        marker = b"shiba-ram-init: release step=%u off"
        expected = b"reset-off\n\0"
        previous = b"shiba-ram-init: power step=%u off"
        off = b"cycle-off\n\0"
        valid = path + marker + b"\n\0" + expected
        flags = dict(touch_consumer=True, touch_reset=True, touch_power=True)
        check(valid, **flags, touch_release=True)
        for data in (path + marker, path + expected, marker + expected, valid + previous,
                     valid + off, path + previous + off, valid + b"output-low\n\0"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check(data, **flags, touch_release=True)
        for extra in (marker, expected):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check(path + previous + off + extra, **flags)

    def test_touch_identity_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False, power_wake=True,
                    display=True, spi_host=True, acpm_mfd=True, touch_rails=True,
                    touch_provider=True, touch_consumer=True, touch_reset=True,
                    touch_power=True, touch_release=True)
        self.assertEqual(version(**base), 31)
        self.assertEqual(version(**base, touch_identity=True), 32)
        for flags in (dict(touch_release=False), dict(touch_power=False), dict(touch_consumer=False),
                      dict(acpm_read=True), dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_identity=True)

    def test_touch_identity_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-identity.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_IDENTITY=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for enabled, requested, release in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, release=release), self.assertRaisesRegex(
                        ValueError, "RAM touch identity configuration"):
                    packer["verify"](build, build / "init", power_wake=True, device_sleep=True, display=True,
                                     spi_host=True, acpm_mfd=True, touch_rails=True, touch_provider=True,
                                     touch_consumer=True, touch_reset=True, touch_power=True,
                                     touch_release=release, touch_identity=requested)

    def test_touch_identity_init(self):
        check = packer["check_consumer_init"]
        path = b"/sys/bus/spi/drivers/shiba-ram-consumer/%s/shiba_ram_consumer\0"
        marker = b"shiba-ram-init: identity step=%u match off"
        expected = b"identity-off\n\0"
        old_path = b"/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer\0"
        previous = b"shiba-ram-init: release step=%u off"
        off = b"reset-off\n\0"
        valid = path + marker + b"\n\0" + expected
        flags = dict(touch_consumer=True, touch_reset=True, touch_power=True, touch_release=True)
        check(valid, **flags, touch_identity=True)
        for data in (path + marker, path + expected, marker + expected, valid + previous,
                     valid + off, valid + old_path, old_path + marker + expected, path + previous + off):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check(data, **flags, touch_identity=True)
        for extra in (path, marker, expected):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check(old_path + previous + off + extra, **flags)

    def test_touch_irq_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False, power_wake=True,
                    display=True, spi_host=True, acpm_mfd=True, touch_rails=True,
                    touch_provider=True, touch_consumer=True, touch_reset=True,
                    touch_power=True, touch_release=True, touch_identity=True)
        self.assertEqual(version(**base), 32)
        self.assertEqual(version(**base, touch_irq=True), 33)
        driver = base | dict(touch_irq=True, touch_input=True)
        self.assertEqual(version(**driver), 34)
        self.assertEqual(version(**driver, touch_power_wake=True), 35)
        combined = dict(driver, touch_power_wake=True, usb_udc=True, usb_rndis=True, usb_tcpm=True,
                        usb_touch_wake=True)
        self.assertEqual(version(**combined), 42)
        for flag, value in combined.items():
            with self.subTest(changed=flag), self.assertRaises(ValueError):
                version(**(combined | {flag: not value}))
        for flag in ("usb_replug", "usb_managed", "usb_loopback", "acpm_read", "station", "radio"):
            with self.subTest(extra=flag), self.assertRaises(ValueError):
                version(**combined, **{flag: True})
        with self.assertRaises(ValueError):
            version(**base, touch_irq=True, touch_power_wake=True)
        for flags in (dict(touch_irq=False), dict(touch_identity=False), dict(acpm_mfd=False),
                      dict(power_wake=False), dict(spi_host=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(driver | flags))
            with self.subTest(flags=flags, touch_power_wake=True), self.assertRaises(ValueError):
                version(**(driver | flags), touch_power_wake=True)
        for flags in (dict(touch_identity=False), dict(touch_release=False), dict(touch_consumer=False),
                      dict(acpm_read=True), dict(spi_host=False), dict(device_sleep=False), dict(wlan_stop=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), touch_irq=True)

    def test_touch_irq_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-irq.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_IRQ=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for enabled, requested, identity in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if enabled else "")
                with self.subTest(enabled=enabled, requested=requested, identity=identity), self.assertRaisesRegex(
                        ValueError, "RAM touch IRQ configuration"):
                    packer["verify"](build, build / "init", power_wake=True, device_sleep=True, display=True,
                                     spi_host=True, acpm_mfd=True, touch_rails=True, touch_provider=True,
                                     touch_consumer=True, touch_reset=True, touch_power=True, touch_release=True,
                                     touch_identity=identity, touch_irq=requested)

    def test_touch_irq_init(self):
        check = packer["check_consumer_init"]
        path = b"/sys/bus/spi/drivers/shiba-ram-consumer/%s/shiba_ram_consumer\0"
        identity = b"shiba-ram-init: identity step=%u match off\n\0identity-off\n\0"
        tap = b"shiba-ram-init: tap verified off"
        off = b"tap-off\n\0"
        flags = dict(touch_consumer=True, touch_reset=True, touch_power=True,
                     touch_release=True, touch_identity=True)
        check(path + identity + tap + off, **flags, touch_irq=True)
        for data in (path + identity, path + identity + tap, path + identity + off, path + tap + off):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check(data, **flags, touch_irq=True)
        for extra in (tap, off):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check(path + identity + extra, **flags)

    def test_touch_input_config(self):
        check = packer["check_spi_host"]
        enabled = {"SPI", "SPI_MASTER", "SPI_S3C64XX", "SPI_DYNAMIC", "EXYNOS_USI",
                   "INPUT_TOUCHSCREEN", "TOUCHSCREEN_GOODIX_BERLIN_CORE", "TOUCHSCREEN_GOODIX_BERLIN_SPI"}
        check(enabled, touch_input=True)
        with self.assertRaises(ValueError):
            check(enabled)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, touch_input=True)
        for name in ("SPI_SPIDEV", "SPI_GPIO", "TOUCHSCREEN_GOODIX_BERLIN_I2C"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, touch_input=True)

        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-input.config"
        self.assertEqual(fragment.read_text().splitlines(), [
            "CONFIG_INPUT_TOUCHSCREEN=y", "CONFIG_TOUCHSCREEN_GOODIX_BERLIN_CORE=y",
            "CONFIG_TOUCHSCREEN_GOODIX_BERLIN_SPI=y", "CONFIG_SHIBA_RAM_TOUCH_INPUT=y"])
        self.assertEqual(fragment.with_name("no-touch-input.config").read_text().splitlines(),
                         ["# CONFIG_INPUT_TOUCHSCREEN is not set"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for present, requested, irq in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if present else "")
                with self.subTest(present=present, requested=requested, irq=irq), self.assertRaisesRegex(
                        ValueError, "RAM touch input configuration"):
                    packer["verify"](build, build / "init", touch_irq=irq, touch_input=requested)

    def test_touch_input_init(self):
        check = packer["check_consumer_init"]
        flags = dict(touch_consumer=True, touch_reset=True, touch_power=True,
                     touch_release=True, touch_identity=True, touch_irq=True)
        markers = (b"/sys/bus/spi/drivers/goodix-berlin-spi/%s\0",
                   b"/sys/bus/spi/drivers/goodix-berlin-spi/unbind\0",
                   b"Goodix Berlin Capacitive TouchScreen\0", b"/dev/input/%s\0",
                   b"shiba-ram-init: input step=%u goodix=1 keys=1\n\0",
                   b"shiba-ram-init: input ready step=2\n\0",
                   b"shiba-ram-init: input tap reports=%u press=1 release=1\n\0",
                   b"shiba-ram-init: input unbound\n\0", b"off\n\0",
                   b"/sys/class/input\0", b"%s/device/device\0", b"/sys/dev/char/%u:%u\0")
        data = b"".join(markers)
        check(data, **flags, touch_input=True)
        with self.assertRaises(ValueError):
            check(data, **flags)
        for marker in markers:
            with self.subTest(missing=marker), self.assertRaises(ValueError):
                check(data.replace(marker, b""), **flags, touch_input=True)
        for extra in (b"shiba-ram-consumer", b"tap-off\n\0", b"identity-off\n\0",
                      b"/dev/input/event0\0", b"/sys/class/input/event1\0"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check(data + extra, **flags, touch_input=True)

    def test_touch_power_wake_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/touch-power-wake.config"
        self.assertEqual(fragment.read_text().splitlines(), ["CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE=y"])
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for present, requested, driver in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if present else "")
                with self.subTest(present=present, requested=requested, driver=driver), self.assertRaisesRegex(
                        ValueError, "RAM touch Power wake configuration"):
                    packer["verify"](build, build / "init", touch_input=driver, touch_power_wake=requested)

    def test_touch_power_wake_init(self):
        check = packer["check_power_init"]
        markers = (b"shiba-ram-init: start ready\n\0",
                   b"shiba-ram-init: start released elapsed_ms=%ld\n\0",
                   b"shiba-ram-init: power ready\n\0",
                   b"shiba-ram-init: power done irq=%s press=1 release=1\n\0",
                   b"/sys/power/pm_wakeup_irq\0")
        data = b"".join(markers)
        check(data, power_wake=True, spi_host=False)
        check(b"", power_wake=True, spi_host=True)
        check(data, power_wake=True, spi_host=True, touch_power_wake=True)
        for power, spi in ((False, False), (False, True), (True, False)):
            with self.subTest(power=power, spi=spi), self.assertRaises(ValueError):
                check(data, power_wake=power, spi_host=spi, touch_power_wake=True)
        for marker in markers:
            with self.subTest(extra=marker), self.assertRaises(ValueError):
                check(marker, power_wake=True, spi_host=True)
            for broken in (data.replace(marker, b""), data + marker, data.replace(marker, marker[:-1] + b"!\0")):
                with self.subTest(broken=broken), self.assertRaises(ValueError):
                    check(broken, power_wake=True, spi_host=True, touch_power_wake=True)

    def test_spi_inventory(self):
        check = packer["check_spi_init"]
        path = b"/sys/bus/spi/devices\0"
        message = b"shiba-ram-init: spi step=%u hosts=1 devices="
        check(b"", False, False)
        for identity in (False, True):
            count = b"1" if identity else b"0"
            valid = path + message + count + b"\n\0"
            check(valid, True, identity)
            with self.assertRaises(ValueError):
                check(valid, True, not identity)
            with self.assertRaises(ValueError):
                check(valid, False, identity)
            for data in (path, message + count + b"\n\0", path + message + b"2\n\0",
                         valid + message + b"0\n\0", valid + message + b"1\n\0"):
                with self.subTest(data=data, identity=identity), self.assertRaises(ValueError):
                    check(data, True, identity)

    def test_usb_udc_selection(self):
        version = packer["profile_version"]
        base = dict(core_watchdog=True, pinctrl=True, ufs=True, hibern8=True,
                    device_sleep=True, wlan_stop=False, wlan_restart=False)
        self.assertEqual(version(**base), 6)
        self.assertEqual(version(**base, usb_udc=True), 36)
        self.assertEqual(version(**base, usb_udc=True, usb_loopback=True), 37)
        self.assertEqual(version(**base, usb_udc=True, usb_rndis=True), 38)
        self.assertEqual(version(**base, usb_udc=True, usb_rndis=True, usb_tcpm=True), 39)
        replug = dict(usb_udc=True, usb_rndis=True, usb_tcpm=True, usb_replug=True)
        self.assertEqual(version(**base, **replug), 40)
        managed = dict(replug, usb_managed=True)
        self.assertEqual(version(**base, **managed), 41)
        for required in replug:
            with self.subTest(missing=required, managed=True), self.assertRaises(ValueError):
                version(**base, **(managed | {required: False}))
        for required in ("usb_udc", "usb_rndis", "usb_tcpm"):
            with self.subTest(missing=required), self.assertRaises(ValueError):
                version(**base, **(replug | {required: False}))
        with self.assertRaises(ValueError):
            version(**base, usb_tcpm=True)
        with self.assertRaises(ValueError):
            version(**base, usb_udc=True, usb_tcpm=True)
        with self.assertRaises(ValueError):
            version(**base, usb_udc=True, usb_loopback=True, usb_tcpm=True)
        with self.assertRaises(ValueError):
            version(**base, usb_loopback=True)
        with self.assertRaises(ValueError):
            version(**base, usb_rndis=True)
        with self.assertRaises(ValueError):
            version(**base, usb_udc=True, usb_loopback=True, usb_rndis=True)
        for flags in (dict(ufs=False), dict(device_sleep=False), dict(hibern8=False),
                      dict(side_keys=True), dict(power_wake=True), dict(wlan_stop=True),
                      dict(radio=True), dict(display=True), dict(touch_input=True)):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                version(**(base | flags), usb_udc=True)
            with self.subTest(flags=flags, loopback=True), self.assertRaises(ValueError):
                version(**(base | flags), usb_udc=True, usb_loopback=True)
            with self.subTest(flags=flags, rndis=True), self.assertRaises(ValueError):
                version(**(base | flags), usb_udc=True, usb_rndis=True)
            with self.subTest(flags=flags, tcpm=True), self.assertRaises(ValueError):
                version(**(base | flags), usb_udc=True, usb_rndis=True, usb_tcpm=True)
            with self.subTest(flags=flags, replug=True), self.assertRaises(ValueError):
                version(**(base | flags), **replug)
            with self.subTest(flags=flags, managed=True), self.assertRaises(ValueError):
                version(**(base | flags), **managed)

    def test_usb_udc_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/usb-udc.config"
        self.assertEqual(fragment.with_name("no-usb.config").read_text(), "# CONFIG_USB_SUPPORT is not set\n")
        enabled = {line[7:-2] for line in fragment.read_text().splitlines() if line.endswith("=y")}
        enabled.add("USB_COMMON")  # Selected by USB_GADGET.
        check = packer["check_usb_udc"]
        check(enabled)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name})
        for name in ("USB", "USB_XHCI_HCD", "USB_DWC3_HOST", "USB_DWC3_DUAL_ROLE", "USB_F_ACM",
                     "USB_ETH", "USB_CONFIGFS", "USB_LIBCOMPOSITE", "USB_ROLE_SWITCH", "TYPEC",
                     "SHIBA_USB_RECONNECT", "CONFIGFS_FS", "DEBUG_FS", "NET", "PCI", "INPUT"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name})
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for present, requested, sleep in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if present else "")
                with self.subTest(present=present, requested=requested, sleep=sleep), self.assertRaisesRegex(
                        ValueError, "RAM USB controller configuration"):
                    packer["verify"](build, build / "init", usb_udc=requested, device_sleep=sleep)

    def test_usb_loopback_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/usb-loopback.config"
        options = {line[7:-2] for line in fragment.read_text().splitlines() if line.endswith("=y")}
        self.assertEqual(options, {"SHIBA_RAM_USB_LOOPBACK", "USB_ZERO", "USB_LIBCOMPOSITE",
                                   "USB_F_SS_LB", "CONFIGFS_FS"})
        ctrl = fragment.with_name("usb-udc.config")
        enabled = {line[7:-2] for line in ctrl.read_text().splitlines() if line.endswith("=y")}
        enabled |= options | {"USB_COMMON"}
        check = packer["check_usb_udc"]
        check(enabled, usb_loopback=True)
        with self.assertRaises(ValueError):
            check(enabled)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, usb_loopback=True)
        for name in ("USB_ZERO_HNPTEST", "USB", "USB_OTG", "USB_CONFIGFS", "USB_F_ACM", "USB_F_RNDIS",
                     "USB_MASS_STORAGE", "USB_ETH", "USB_ROLE_SWITCH", "TYPEC", "NET", "DEBUG_FS"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, usb_loopback=True)
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for present, requested, udc in ((False, True, True), (True, False, True), (True, True, False)):
                (build / ".config").write_text(fragment.read_text() if present else "")
                with self.subTest(present=present, requested=requested, udc=udc), self.assertRaisesRegex(
                        ValueError, "RAM USB loopback configuration"):
                    packer["verify"](build, build / "init", usb_udc=udc, usb_loopback=requested)

    def test_usb_rndis_config(self):
        fragment = ROOT / "pkgs/kernel-ram-sleep/usb-rndis.config"
        options = {line[7:-2] for line in fragment.read_text().splitlines() if line.endswith("=y")}
        self.assertEqual(options, {"SHIBA_RAM_USB_RNDIS", "USB_CONFIGFS", "USB_CONFIGFS_RNDIS",
                                   "USB_LIBCOMPOSITE", "CONFIGFS_FS", "USB_F_RNDIS", "USB_U_ETHER",
                                   "NET", "NETDEVICES", "INET", "UNIX", "POSIX_TIMERS", "EPOLL",
                                   "EVENTFD", "SIGNALFD", "TIMERFD"})
        ctrl = fragment.with_name("usb-udc.config")
        enabled = {line[7:-2] for line in ctrl.read_text().splitlines() if line.endswith("=y")}
        enabled |= options | {"USB_COMMON", "FUTEX"}
        check = packer["check_usb_udc"]
        check(enabled, usb_rndis=True)
        with self.assertRaises(ValueError):
            check(enabled)
        with self.assertRaises(ValueError):
            check(enabled, usb_rndis=True, usb_loopback=True)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, usb_rndis=True)
        for name in ("USB_ZERO", "USB", "USB_OTG", "USB_F_SS_LB", "USB_CONFIGFS_ECM", "USB_F_ACM",
                     "USB_MASS_STORAGE", "USB_ETH", "USB_ROLE_SWITCH", "SHIBA_USB_RECONNECT", "TYPEC",
                     "WIRELESS", "WLAN", "PCI", "ETHERNET", "NETFILTER", "IPV6", "PACKET", "DEBUG_FS"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, usb_rndis=True)
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for present, requested, udc in ((False, build, True), (True, None, True), (True, build, False)):
                (build / ".config").write_text(fragment.read_text() if present else "")
                with self.subTest(present=present, requested=requested, udc=udc), self.assertRaisesRegex(
                        ValueError, "RAM USB RNDIS configuration"):
                    packer["verify"](build, build / "init", usb_udc=udc, usb_rndis=requested)

    def test_usb_tcpm_config(self):
        root = ROOT / "pkgs/kernel-ram-sleep"
        self.assertEqual((root / "no-usb-tcpm.config").read_text().splitlines(),
                         ["# CONFIG_USB is not set", "# CONFIG_TYPEC is not set"])
        fragment = root / "usb-tcpm.config"
        enabled = {line[7:-2] for item in (root / "usb-udc.config", root / "usb-rndis.config", fragment)
                   for line in item.read_text().splitlines() if line.endswith("=y")}
        enabled.update({"USB_COMMON", "FUTEX", "EXYNOS_USI", "I2C_BOARDINFO", "REGMAP_I2C", "POWER_SUPPLY"})
        check = packer["check_usb_udc"]
        check(enabled, usb_rndis=True, usb_tcpm=True)
        managed = "SHIBA_RAM_USB_MANAGED"
        self.assertEqual((root / "usb-managed.config").read_text(), f"CONFIG_{managed}=y\n")
        self.assertEqual((root / "no-usb-managed.config").read_text(), f"# CONFIG_{managed} is not set\n")
        check(enabled | {managed}, usb_rndis=True, usb_tcpm=True, usb_managed=True)
        with self.assertRaises(ValueError):
            check(enabled | {managed}, usb_rndis=True, usb_tcpm=True)
        with self.assertRaises(ValueError):
            check(enabled | {managed}, usb_rndis=True, usb_managed=True)
        with self.assertRaises(ValueError):
            check(enabled, usb_rndis=True, usb_tcpm=True, usb_managed=True)
        with self.assertRaises(ValueError):
            check(enabled, usb_rndis=True)
        with self.assertRaises(ValueError):
            check(enabled, usb_tcpm=True)
        for name in enabled:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, usb_rndis=True, usb_tcpm=True)
        for name in ("USB_ZERO", "USB_OTG", "USB_DWC3_HOST", "USB_DWC3_DUAL_ROLE", "USB_XHCI_HCD",
                     "USB_EHCI_HCD", "USB_STORAGE", "USB_CONFIGFS_ECM", "SHIBA_HSI2C11_REPEATER_READ",
                     "TYPEC_TCPCI_MAXIM", "TYPEC_FUSB302", "I2C_CHARDEV", "I2C_SHIBA_ACPM", "I2C_GPIO",
                     "PCI", "IPV6", "PACKET", "DEBUG_FS"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, usb_rndis=True, usb_tcpm=True)
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            for present, requested, rndis in ((False, True, build), (True, False, build), (True, True, None)):
                (build / ".config").write_text(fragment.read_text() if present else "")
                with self.subTest(present=present, requested=requested, rndis=rndis), self.assertRaisesRegex(
                        ValueError, "RAM USB TCPM configuration"):
                    packer["verify"](build, build / "init", usb_udc=True, usb_rndis=rndis, usb_tcpm=requested)
            (build / ".config").write_text("")
            with self.assertRaisesRegex(ValueError, "RAM USB TCPM configuration"):
                packer["verify"](build, build / "init", usb_udc=True, usb_rndis=build, usb_replug=True)
            for present, requested, replug in ((True, False, True), (False, True, True), (True, True, False)):
                name = "usb-managed.config" if present else "no-usb-managed.config"
                (build / ".config").write_text(fragment.read_text() + (root / name).read_text())
                with self.subTest(present=present, requested=requested, replug=replug), self.assertRaisesRegex(
                        ValueError, "RAM USB managed configuration"):
                    packer["verify"](build, build / "init", usb_udc=True, usb_rndis=build, usb_tcpm=True,
                                     usb_replug=replug, usb_managed=requested)

    def test_usb_touch_wake_config(self):
        root = ROOT / "pkgs/kernel-ram-sleep"
        fragment = root / "usb-touch-wake.config"
        self.assertEqual(fragment.read_text(), "CONFIG_SHIBA_RAM_USB_TOUCH_WAKE=y\n")
        self.assertEqual((root / "no-usb-debug.config").read_text(), "# CONFIG_DEBUG_FS is not set\n")
        names = ("usb-udc", "usb-rndis", "usb-tcpm", "usb-touch-wake", "display", "side-keys",
                 "spi-host", "acpm-mfd", "touch-input", "touch-power-wake")
        enabled = {line[7:-2] for name in names for line in (root / (name + ".config")).read_text().splitlines()
                   if line.endswith("=y")}
        enabled.update({"USB_COMMON", "FUTEX", "I2C_BOARDINFO", "REGMAP_I2C", "POWER_SUPPLY"})
        check = packer["check_usb_udc"]
        flags = dict(usb_rndis=True, usb_tcpm=True, usb_touch_wake=True)
        check(enabled, **flags)
        with self.assertRaises(ValueError):
            check(enabled, usb_rndis=True, usb_tcpm=True)
        with self.assertRaises(ValueError):
            check(enabled, **flags, usb_managed=True)
        for name in ("DEBUG_FS", "DRM", "INPUT", "SPI", "I2C_EXYNOS5", "I2C_SHIBA_ACPM",
                     "SHIBA_RAM_TOUCH_POWER_WAKE", "SHIBA_RAM_USB_TCPM", "SHIBA_RAM_USB_TOUCH_WAKE"):
            with self.subTest(missing=name), self.assertRaises(ValueError):
                check(enabled - {name}, **flags)
        for name in ("I2C_CHARDEV", "I2C_GPIO", "TYPEC_FUSB302", "USB_ZERO", "USB_DWC3_HOST",
                     "SHIBA_RAM_USB_MANAGED", "GPIO_CDEV", "GPIO_SYSFS", "PCI", "WLAN", "PACKET"):
            with self.subTest(extra=name), self.assertRaises(ValueError):
                check(enabled | {name}, **flags)
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            combined = dict(usb_udc=True, usb_rndis=build, usb_tcpm=True, usb_touch_wake=True,
                            power_wake=True, touch_power_wake=True)
            for changes in ({}, dict(usb_touch_wake=False), dict(power_wake=False),
                            dict(touch_power_wake=False), dict(usb_tcpm=False), dict(usb_replug=True)):
                (build / ".config").write_text(fragment.read_text() if changes else "")
                with self.subTest(changes=changes), self.assertRaisesRegex(
                        ValueError, "RAM USB touch Power wake configuration"):
                    packer["verify"](build, build / "init", **(combined | changes))

    def test_usb_kernel(self):
        check = packer["check_usb_kernel"]
        profiles = {b"": (False, False), b"loopback ": (True, False), b"rndis ": (False, True)}
        for mode, flags in profiles.items():
            prefix = b"shiba-ram-usb: " + mode
            markers = [prefix + phase + b"\n\0" for phase in (b"ready", b"suspend cycle=%u", b"resume cycle=%u")]
            markers.append(b"peripheral high-speed only")
            if flags[0]:
                markers.append(b"g_zero.loopdefault\0")
            raw = b"".join(markers)
            check(raw, *flags)
            route = [line + b"\n\0" for line in (
                b"shiba-ram-irq: GPA8-3 parent installed", b"shiba-ram-tcpm: alert paused",
                b"shiba-ram-tcpm: alert resumed", b"shiba-ram-hsi2c: suspend cycle=%u",
                b"shiba-ram-hsi2c: resume cycle=%u")]
            tcpm = raw + b"".join(route)
            with self.assertRaises(ValueError):
                check(tcpm, *flags)
            if flags[1]:
                check(tcpm, *flags, usb_tcpm=True)
                managed = tcpm.replace(b"tcpm: alert ", b"tcpm: managed alert ")
                check(managed, *flags, usb_tcpm=True, usb_managed=True)
                with self.assertRaises(ValueError):
                    check(managed, *flags, usb_tcpm=True)
                with self.assertRaises(ValueError):
                    check(tcpm, *flags, usb_tcpm=True, usb_managed=True)
                with self.assertRaises(ValueError):
                    check(managed, *flags, usb_managed=True)
                for phase in (b"paused", b"resumed"):
                    old = b"shiba-ram-tcpm: alert " + phase + b"\n\0"
                    new = old.replace(b": alert ", b": managed alert ")
                    for damaged in (managed.replace(new, b""), managed + old, managed.replace(new, old)):
                        with self.subTest(phase=phase), self.assertRaises(ValueError):
                            check(damaged, *flags, usb_tcpm=True, usb_managed=True)
                    with self.assertRaises(ValueError):
                        check(tcpm + new, *flags, usb_tcpm=True)
                for line in route:
                    with self.assertRaises(ValueError):
                        check(tcpm.replace(line, b""), *flags, usb_tcpm=True)
            else:
                with self.assertRaises(ValueError):
                    check(tcpm, *flags, usb_tcpm=True)
            for marker in markers:
                with self.subTest(missing=marker, mode=mode), self.assertRaises(ValueError):
                    check(raw.replace(marker, b""), *flags)
            for other, wrong in profiles.items():
                if mode == other:
                    continue
                with self.subTest(mode=mode, other=other), self.assertRaises(ValueError):
                    check(raw, *wrong)
                with self.subTest(mode=mode, mixed=other), self.assertRaises(ValueError):
                    check(raw + b"shiba-ram-usb: " + other + b"ready\n\0", *flags)

    def test_usb_udc_init(self):
        check = packer["check_usb_init"]
        log = b"shiba-ram-init: udc step=%u devices=1 bound=0 active=1\n"
        udc = b"/sys/class/udc"
        power = b"/sys/devices/platform/shiba-usb-handoff/11210000.usb/power/"
        markers = [log, udc, b"/sys/bus/gadget/devices", power + b"control", power + b"runtime_status",
                   b"/sys/bus/platform/drivers/dwc3/11210000.usb",
                   b"/sys/bus/platform/drivers/exynos5_usb3drd_phy/11100000.phy",
                   b"/sys/bus/platform/drivers/snps-eusb2-hsphy/11110000.phy",
                   b"/sys/class/phy", b"%s/%s/device", b"phy-11100000.phy.", b"phy-11110000.phy.",
                   b"not attached\n", b"UNKNOWN\n", b"high-speed\n", b"on\n", b"active\n"]
        markers += [udc + b"/11210000.usb/" + attr for attr in
                    (b"state", b"function", b"maximum_speed", b"current_speed", b"is_otg", b"gadget/driver")]
        # The watchdog also has an inactive state. It cannot stand in for active.
        data = b"\0".join(markers) + b"\0inactive\n\0"
        check(data, True)
        check(b"", False)
        for marker in markers:
            with self.subTest(missing=marker), self.assertRaises(ValueError):
                check(data.replace(marker + b"\0", b"", 1), True)
        for wrong in (data + log, data.replace(b"bound=0", b"bound=1"), data.replace(b"UNKNOWN", b"high-speed")):
            with self.assertRaises(ValueError):
                check(wrong, True)
        for unexpected in (data, log, udc):
            with self.assertRaises(ValueError):
                check(unexpected, False)

        bound = data.replace(b"bound=0", b"bound=1").replace(b"not attached\n", b"configured\n")
        bound = bound.replace(b"UNKNOWN\n", b"zero\n") + b"/sys/bus/gadget/drivers/zero\0"
        check(bound, True, usb_loopback=True)
        with self.assertRaises(ValueError):
            check(bound, True)
        with self.assertRaises(ValueError):
            check(bound, False, usb_loopback=True)
        for marker in (b"/sys/bus/gadget/drivers/zero", b"zero\n", b"configured\n", b"high-speed\n"):
            with self.subTest(missing=marker), self.assertRaises(ValueError):
                check(bound.replace(marker + b"\0", b""), True, usb_loopback=True)
        for wrong in (data, bound + b"UNKNOWN\n\0", bound + b"not attached\n\0", bound.replace(b"bound=1", b"bound=0")):
            with self.assertRaises(ValueError):
                check(wrong, True, usb_loopback=True)

        rndis_markers = (b"/sys/bus/gadget/drivers/configfs-gadget.g1", b"g1\n", b"/config/usb_gadget/g1/UDC",
                         b"/config/usb_gadget/g1/functions/rndis.usb0/host_addr", b"/sys/class/net/usb0/address",
                         b"02:68:00:00:00:01\n", b"02:68:00:00:00:02\n", b"shiba-mobile\n", b"google-shiba\n")
        ssh = (b"/bin/dropbear", b"/bin/dropbearkey", b"shiba-rndis-echo",
               b"shiba-ram-ssh: host ssh-ed25519 %s\n", b"shiba-ram-ssh: echo step=%u bytes=65536\n")
        for marker in ssh:
            with self.subTest(unexpected=marker), self.assertRaises(ValueError):
                check(marker + b"\0", False)
        rndis_markers += ssh
        rndis = bound.replace(b"zero\n\0", b"").replace(b"/sys/bus/gadget/drivers/zero\0", b"")
        rndis += b"\0".join(rndis_markers) + b"\0"
        check(rndis, True, usb_rndis=True)
        for marker in (*rndis_markers, b"configured\n", b"high-speed\n"):
            with self.subTest(missing=marker), self.assertRaises(ValueError):
                check(rndis.replace(marker + b"\0", b""), True, usb_rndis=True)
        for wrong in (data, bound, rndis + b"zero\n\0", rndis + b"UNKNOWN\n\0", rndis.replace(b"bound=1", b"bound=0")):
            with self.assertRaises(ValueError):
                check(wrong, True, usb_rndis=True)
        with self.assertRaises(ValueError):
            check(rndis, True, usb_loopback=True)

        tcpm_markers = [b"shiba-ram-init: tcpm step=%u armed=1 irq=%u cc=0x%02x\n",
                        b"/sys/bus/i2c/devices/i2c-20/new_device", b"shiba-tcpm 0x25\n",
                        b"shiba-max77759-alert\n", b"zuma-hsi2c-adapter-only\n",
                        b"/sys/kernel/irq/%u/%s", b"arm\n", b"gpa8\n",
                        b"switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01\n"]
        tcpm_markers += [b"/sys/bus/i2c/devices/20-0025/" + attr
                         for attr in (b"arm", b"link", b"name", b"status", b"data_path")]
        tcpm = rndis + b"\0".join(tcpm_markers) + b"\0"
        check(tcpm, True, usb_rndis=True, usb_tcpm=True)
        with self.assertRaises(ValueError):
            check(tcpm, True, usb_rndis=True)
        with self.assertRaises(ValueError):
            check(tcpm, True, usb_tcpm=True)
        for marker in (*tcpm_markers, *ssh):
            with self.subTest(missing=marker), self.assertRaises(ValueError):
                check(tcpm.replace(marker + b"\0", b""), True, usb_rndis=True, usb_tcpm=True)
        for wrong in (rndis, tcpm + tcpm_markers[0] + b"\0", tcpm.replace(b"armed=1", b"armed=0")):
            with self.assertRaises(ValueError):
                check(wrong, True, usb_rndis=True, usb_tcpm=True)

        replug_markers = (b"shiba-ram-init: replug wait=180\n",
                          b"shiba-ram-init: replug detached irq=%u down_ms=%ld\n",
                          b"shiba-ram-init: replug managed irq=%u cc=0x%02x\n",
                          b"/sys/class/typec/port0/data_role", b"/sys/class/typec/port0/power_role",
                          b"/sys/class/typec/port0-partner")
        replug = tcpm + b"\0".join(replug_markers) + b"\0"
        flags = dict(usb_udc=True, usb_rndis=True, usb_tcpm=True, usb_replug=True)
        check(replug, **flags)
        for marker in replug_markers:
            with self.subTest(missing=marker), self.assertRaises(ValueError):
                check(replug.replace(marker + b"\0", b""), **flags)
            with self.subTest(duplicate=marker), self.assertRaises(ValueError):
                check(replug + marker + b"\0", **flags)
            with self.subTest(unexpected=marker), self.assertRaises(ValueError):
                check(tcpm + marker + b"\0", True, usb_rndis=True, usb_tcpm=True)
        with self.assertRaises(ValueError):
            check(rndis + b"\0".join(replug_markers) + b"\0", True, usb_rndis=True, usb_replug=True)
        for wrong in (tcpm, replug.replace(b"wait=180", b"wait=181"), replug.replace(b"armed=1", b"armed=0")):
            with self.assertRaises(ValueError):
                check(wrong, **flags)
        marker = b"shiba-ram-init: tcpm step=%u managed=1 irq=%u cc=0x%02x\n\0"
        managed = replug + marker
        check(managed, **flags, usb_managed=True)
        with self.assertRaises(ValueError):
            check(managed, **flags)
        with self.assertRaises(ValueError):
            check(tcpm + marker, True, usb_rndis=True, usb_tcpm=True, usb_managed=True)
        for wrong in (replug, managed + marker, managed.replace(b"managed=1", b"managed=0"),
                      managed.replace(b"armed=1", b"armed=0")):
            with self.assertRaises(ValueError):
                check(wrong, **flags, usb_managed=True)

    def test_invalid_return(self):
        first = "Linux version 7.3.11-shiba-ram-sleep13 build"
        last = "Linux version 7.3.11-shiba-mobile-root1 build"
        with self.assertRaises(ValueError):
            checker["boot_window"]([first, last.replace("7.3.11", "7.3.12")], "7.3.12")
        with self.assertRaises(ValueError):
            packer["ram_releases"](43)
        for lines in ([first], [first, last, last], [last, first], [first, first],
                      [first.replace("sleep13", "sleep43"), last],
                      [first, last.replace("root1", "root10")],
                      [first, last.replace("7.3.11", "7.3.110")]):
            with self.assertRaises(ValueError):
                checker["boot_window"](lines, STABLE)

    def test_repeat_peer(self):
        check_peer = checker["check_peer"]
        report = {"wlan_udp_echoes": 64, "wlan_associations": 8, "wlan_disconnects": 8}
        peer = "Ready\nUnique UDP requests 64\n"
        check_peer(report, peer)
        for damaged in ("", "Ready\n", peer.replace("64", "63"), peer * 2):
            with self.assertRaises(ValueError):
                check_peer(report, damaged)
        for key in report:
            with self.assertRaises(ValueError):
                check_peer({**report, key: report[key] - 1}, peer)
        with self.assertRaises(ValueError):
            check_peer({**report, "tcp_samples": []}, peer)

    def test_join_wait(self):
        parse = checker["join_wait"]
        marker = "shiba-ram-init: joined cycle=2 wait_ms="
        for wait in (0, 1, 999, 1000):
            self.assertEqual(parse(marker + str(wait), 2), wait)
        for value in ("", "1001", "-1", "+1", "00", "2 extra"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse(marker + value, 2)
        with self.assertRaises(ValueError):
            parse(marker + "10", 3)

    def test_departure(self):
        parse = checker["departure"]
        base = dict(cycle=2, joined_us=100, call_us=100, ret_us=120, fw_us=125, timeout_us=0,
                    done_us=150, print_us=200, event=16, status=0, reason=2, rc=0, bad=0)

        def line(**changes):
            return "shiba wlan: depart " + " ".join(
                f"{key}={value}" for key, value in (base | changes).items())

        for changes in (dict(), dict(fw_us=110), dict(fw_us=0, timeout_us=149, event=0, reason=0),
                        dict(fw_us=146, timeout_us=145), dict(fw_us=144, timeout_us=145),
                        dict(joined_us=0), dict(joined_us=170), dict(event=0, status=1, reason=0),
                        dict(event=0, status=2**32-1, timeout_us=130),
                        dict(event=5, reason=0), dict(event=6, reason=2**32-1), dict(event=12)):
            with self.subTest(changes=changes):
                self.assertEqual(parse(line(**changes), 2, 99), base | changes)
        for changes in (dict(cycle=1), dict(call_us=99), dict(ret_us=99), dict(ret_us=151),
                        dict(fw_us=99), dict(fw_us=151), dict(timeout_us=119), dict(timeout_us=151),
                        dict(fw_us=0, timeout_us=145), dict(fw_us=0, event=0, reason=0),
                        dict(joined_us=99), dict(joined_us=201), dict(event=0, reason=0),
                        dict(event=0, status=1, reason=0, bad=1), dict(status=2**32),
                        dict(fw_us=0, timeout_us=145, event=0, status=1, reason=0),
                        dict(print_us=149), dict(print_us=2**64), dict(event=11), dict(reason=2**32),
                        dict(rc=-5), dict(bad=1), dict(call_us="0100"), dict(reason="private")):
            with self.subTest(changes=changes), self.assertRaises(ValueError) as err:
                parse(line(**changes), 2, 99)
            self.assertNotIn("private", str(err.exception))
        with self.assertRaises(ValueError):
            parse(line() + " extra=1", 2, 99)
        old = line(event=0, reason=0, bad=1).replace(" joined_us=100", "").replace(" status=0", "")
        with self.assertRaises(ValueError):
            parse(old, 2, 99)

        # Profile 18 requires a join in this cycle before disassociation.
        # The two timestamp boundaries can share a microsecond.
        for changes in (dict(), dict(call_us=101), dict(event=6)):
            with self.subTest(changes=changes):
                self.assertEqual(parse(line(**changes), 2, 99, require_joined=True), base | changes)
        for changes in (dict(joined_us=0), dict(joined_us=101), dict(timeout_us=125),
                        dict(fw_us=0, timeout_us=145, event=0, reason=0),
                        dict(event=0, status=4, reason=0),
                        dict(joined_us=0, event=0, status=4, reason=0)):
            with self.subTest(changes=changes):
                self.assertEqual(parse(line(**changes), 2, 99), base | changes)
                with self.assertRaises(ValueError):
                    parse(line(**changes), 2, 99, require_joined=True)

    def test_live_ap_log(self):
        check = checker["check_ap"]
        start = "lab: AP-ENABLED \n"
        station = ":".join(["02"] * 6)
        join = f"lab: AP-STA-CONNECTED {station}\n"
        leave = f"lab: AP-STA-DISCONNECTED {station}\n"
        full = start + (join + "unrelated event\n" + leave) * 8
        check(full)
        for damaged in ("", full[len(start):], full[:-len(leave)], full + join,
                        full + join + leave, full + "lab: AP-DISABLED\n",
                        full + "lab: CTRL-EVENT-TERMINATING\n", full + start,
                        full.replace(leave, leave.replace("lab:", "other:"), 1),
                        full.replace(leave, leave.replace("02", "04"), 1),
                        full.replace(join, join * 2, 1), full.replace(join, leave, 1)):
            with self.assertRaises(ValueError) as err:
                check(damaged)
            self.assertNotIn(station, str(err.exception))


if __name__ == "__main__":
    unittest.main()

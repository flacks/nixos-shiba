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
        for profile in range(1, 17):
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

        # Reject inconsistent requests before reading the firmware or the init.
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            image = build / "arch/arm64/boot/Image"
            image.parent.mkdir(parents=True)
            image.touch()
            config = build / ".config"
            config.write_text("CONFIG_SHIBA_RAM_WLAN_INTERLEAVE=y\n")
            verify = packer["verify"]
            for flags in (dict(), dict(interleave=True, compare=True),
                          dict(interleave=True, repeat=False), dict(interleave=True, station=None)):
                with self.subTest(flags=flags), self.assertRaises(ValueError):
                    verify(build, build / "init", **(common | flags))
            config.write_text("# CONFIG_SHIBA_RAM_WLAN_INTERLEAVE is not set\n")
            with self.assertRaises(ValueError):
                verify(build, build / "init", **common, interleave=True)

    def test_invalid_return(self):
        first = "Linux version 7.3.11-shiba-ram-sleep13 build"
        last = "Linux version 7.3.11-shiba-mobile-root1 build"
        with self.assertRaises(ValueError):
            checker["boot_window"]([first, last.replace("7.3.11", "7.3.12")], "7.3.12")
        with self.assertRaises(ValueError):
            packer["ram_releases"](17)
        for lines in ([first], [first, last, last], [last, first], [first, first],
                      [first.replace("sleep13", "sleep17"), last],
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

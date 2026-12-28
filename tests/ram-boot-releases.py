#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the RAM profile and installed return independently, without a phone."""

from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parents[1]
checker = runpy.run_path(str(ROOT / "tests/ram-sleep.py"))
packer = runpy.run_path(str(ROOT / "tools/shiba-ram-sleep.py"))
RC = "7.3.0-rc7"
STABLE = "7.3.11"


class BootReleases(unittest.TestCase):
    def test_profiles(self):
        for profile in range(1, 16):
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

    def test_invalid_return(self):
        first = "Linux version 7.3.11-shiba-ram-sleep13 build"
        last = "Linux version 7.3.11-shiba-mobile-root1 build"
        with self.assertRaises(ValueError):
            checker["boot_window"]([first, last.replace("7.3.11", "7.3.12")], "7.3.12")
        with self.assertRaises(ValueError):
            packer["ram_releases"](16)
        for lines in ([first], [first, last, last], [last, first], [first, first],
                      [first.replace("sleep13", "sleep16"), last],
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


if __name__ == "__main__":
    unittest.main()

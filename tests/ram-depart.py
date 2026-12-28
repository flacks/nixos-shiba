#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Test the independent departure clocks without UART or network access."""

from io import BytesIO
from pathlib import Path
import runpy
import unittest


api = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/shiba-ram-depart.py"))
events, correlate = api["events"], api["correlate"]


class Departures(unittest.TestCase):
    def setUp(self):
        self.report = {"wlan_udp_echoes": 64, "departures": []}
        self.observed = []
        self.echo = []
        for cycle in range(1, 9):
            host = cycle * 4_000_000_000
            phone = cycle * 4_000_000 + 123_456_000
            self.observed += [f"join {cycle} {host-200_000_000}",
                              f"leave {cycle} {host+10_000_000}",
                              f"driver {cycle} {host+500_000_000}"]
            self.echo.append(f"{cycle} {host}")
            self.report["departures"].append(dict(
                joined_us=phone-40_000, event=16, status=0,
                cycle=cycle, call_us=phone, fw_us=phone+10_000, timeout_us=0,
                done_us=phone+50_000, print_us=phone+480_000))
        self.observed.append(f"end 5000000 {host+10_500_000_000}")

    def results(self):
        summary = correlate("\n".join(self.observed), "\n".join(self.echo), self.report)
        self.assertEqual(summary["max_poll_gap_ms"], 5)
        return summary["cycles"]

    def test_offset(self):
        for row in self.results():
            self.assertEqual(row["join_to_call_ms"], 40)
            self.assertEqual(row["firmware_by_ms"], 30)
            self.assertEqual(row["ap_left_ms"], 10)
            self.assertEqual(row["done_by_ms"], 70)
            self.assertIsNone(row["timeout_by_ms"])

    def test_late_and_missing(self):
        self.observed.pop(-3)
        self.observed.pop(1)
        self.observed.insert(2, "leave 1 7790000000")
        self.report["departures"][0].update(joined_us=0, fw_us=0, event=0, timeout_us=127_496_000)
        self.report["departures"][1].update(joined_us=131_460_000)
        rows = self.results()
        self.assertIsNone(rows[0]["join_to_call_ms"])
        self.assertEqual(rows[1]["join_to_call_ms"], -4)
        self.assertIsNone(rows[-1]["ap_left_ms"])
        self.assertEqual(rows[0]["ap_left_ms"], 3790)
        self.assertIsNone(rows[0]["firmware_by_ms"])
        self.assertEqual(rows[0]["timeout_by_ms"], 60)

    def test_reject_mismatches(self):
        for index, value in ((0, "join 2 1"), (1, "leave 1 3700000000"),
                             (2, "driver 1 4100000000"), (-1, "end 5000000 32500000000"),
                             (-1, "end 110000000 42500000000")):
            original = self.observed[index]
            self.observed[index] = value
            with self.assertRaises(ValueError):
                self.results()
            self.observed[index] = original
        self.echo.pop()
        with self.assertRaises(ValueError):
            self.results()

    def test_partial_lines(self):
        serial = BytesIO(b"ignored\nshiba wlan: depart cycle=1 ")
        self.assertEqual(list(events(serial, True)), [])
        pos = serial.tell()
        serial.seek(0, 2)
        serial.write(b"call_us=1\n")
        serial.seek(pos)
        self.assertEqual(list(events(serial, True)), [("driver", 1)])
        ap = BytesIO(b"test: AP-STA-CONNECTED private\ntest: AP-STA-DISCONNECTED private\n")
        self.assertEqual(list(events(ap, False)), [("join", None), ("leave", None)])
        with self.assertRaises(ValueError):
            list(events(BytesIO(b"test: AP-DISABLED\n"), False))


if __name__ == "__main__":
    unittest.main()

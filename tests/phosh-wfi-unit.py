#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay synthetic Shiba WFI samples and check both command-line modes."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("phosh-wfi.py")
report = runpy.run_path(str(CLI))["report"]
HZ = 24_576_000
SPAN = 19 * HZ


def live(cpu, ticks=200 * HZ, idle=120 * HZ, entries=2000, active=0):
    return f"live cpu={cpu} ticks={ticks} idle={idle} entries={entries} active={active}\n".encode()


def wait(number, cpu, ticks=SPAN, idle=18 * HZ, entries=4, active="0,0"):
    return (f"wait={number} cpu={cpu} ticks={ticks} idle={idle} entries={entries} "
            f"active={active}\n").encode()


AWAKE = b"hz=24576000\n" + b"".join(live(cpu) for cpu in range(9))
CYCLES = AWAKE + b"".join(wait(n, cpu) for n in range(1, 4) for cpu in range(9))


class Wfi(unittest.TestCase):
    def test_boundaries(self):
        data = CYCLES.replace(live(8), live(8, active=1))
        data = data.replace(wait(1, 0), wait(1, 0, idle=0, entries=0))
        data = data.replace(wait(1, 1), wait(1, 1, idle=SPAN, entries=0, active="1,1"))
        data = data.replace(wait(1, 2), wait(1, 2, idle=SPAN // 2, entries=0, active="1,0"))
        data = data.replace(wait(1, 3), wait(1, 3, entries=1, active="0,1"))
        result = report(data, cycles=True)
        self.assertEqual(result["hz"], HZ)
        self.assertEqual(result["live"][8]["active"], 1)
        self.assertNotIn("idle_percent", result["live"][8])
        self.assertEqual([len(batch) for batch in result["cycles"]], [9, 9, 9])
        first = result["cycles"][0]
        self.assertEqual([row["cpu"] for row in first], list(range(9)))
        self.assertEqual([row["idle_percent"] for row in first[:3]], [0, 100, 50])
        self.assertEqual(first[2]["active"], [1, 0])
        self.assertEqual(first[2]["idle"], SPAN // 2)
        self.assertEqual(first[2]["outside_idle_seconds"], 9.5)
        self.assertEqual(first[3]["entries"], 1)
        self.assertEqual(first[3]["wall_seconds"], 19)
        self.assertEqual(first[3]["idle_seconds"], 18)
        self.assertEqual(result["cycles"][2][8]["wait"], 3)

    def test_framing(self):
        for bad in (b"", AWAKE[:-1], AWAKE + b"\n", AWAKE.replace(b"\n", b"\r\n"),
                    AWAKE.replace(b"24576000", b"24000000"), AWAKE.replace(b" cpu=", b"  cpu="),
                    AWAKE.replace(live(1), live(0)), AWAKE.replace(live(0), wait(1, 0)),
                    AWAKE.replace(live(2), live(2, active="0,0")), AWAKE.replace(b"cpu=8", b"cpu=08"),
                    AWAKE.replace(live(8), b""), CYCLES):
            with self.assertRaises(ValueError):
                report(bad)
        for bad in (AWAKE, CYCLES + wait(1, 0), CYCLES.removesuffix(wait(3, 8)), CYCLES[:-1],
                    CYCLES.replace(wait(2, 0), wait(1, 0)), CYCLES.replace(wait(3, 1), wait(3, 2)),
                    CYCLES.replace(wait(2, 1), wait(2, 1, active="1"))):
            with self.assertRaises(ValueError):
                report(bad, cycles=True)

    def test_counters(self):
        for bad in (live(2, ticks=0, idle=0), live(2, active=2), live(2, entries=0),
                    live(2, idle=0, entries=0, active=1), live(2, idle=200 * HZ + 1),
                    live(2, entries=-1), live(2, ticks=1 << 64), live(2, entries="001")):
            with self.assertRaises(ValueError):
                report(AWAKE.replace(live(2), bad))
        for bad in (wait(2, 1, active="0,2"), wait(2, 1, idle=SPAN + 1), wait(2, 1, idle=-1),
                    wait(2, 1, entries=0), wait(2, 1, entries=0, active="1,1"),
                    wait(2, 1, entries=0, active="0,1"), wait(2, 1, entries=1 << 64)):
            with self.assertRaises(ValueError):
                report(CYCLES.replace(wait(2, 1), bad), cycles=True)
        for bad in (live(8, entries=11), live(8, idle=53 * HZ), live(8, idle=198 * HZ)):
            with self.assertRaises(ValueError):
                report(CYCLES.replace(live(8), bad), cycles=True)

    def test_duration(self):
        for ticks in (17 * HZ, 21 * HZ):
            data = AWAKE + b"".join(wait(n, cpu, ticks=ticks, idle=16 * HZ)
                                   for n in range(1, 4) for cpu in range(9))
            self.assertEqual(report(data, cycles=True)["cycles"][0][0]["ticks"], ticks)
        for ticks in (17 * HZ - 1, 21 * HZ + 1):
            with self.assertRaises(ValueError):
                report(CYCLES.replace(str(SPAN).encode(), str(ticks).encode())
                       .replace(str(18 * HZ).encode(), str(16 * HZ).encode()), cycles=True)
        report(CYCLES.replace(wait(1, 7), wait(1, 7, ticks=SPAN + HZ // 20)), cycles=True)
        with self.assertRaises(ValueError):
            report(CYCLES.replace(wait(1, 7), wait(1, 7, ticks=SPAN + HZ // 20 + 1)), cycles=True)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "capture"

            def run(*args):
                return subprocess.run([sys.executable, "-IB", CLI, *args, capture], capture_output=True)

            capture.write_bytes(AWAKE)
            self.assertEqual(json.loads(run("--awake").stdout), report(AWAKE))
            for args in ((), ("--awake", "--cycles"), ("--cycles",), ("--aw",)):
                self.assertNotEqual(run(*args).returncode, 0)
            capture.write_bytes(CYCLES)
            self.assertEqual(json.loads(run("--cycles").stdout), report(CYCLES, cycles=True))
            capture.write_bytes(AWAKE.replace(b"cpu=0", b"private payload"))
            result = run("--awake")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertNotIn(b"private", result.stderr)


if __name__ == "__main__":
    unittest.main()

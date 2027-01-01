#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Shiba clock decoder against synthetic sysfs captures."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("phosh-rates.py")
report = runpy.run_path(str(CLI))["report"]
PHASES = ("before", "entry", "timer", "exit", "after")
MIF = "mif=421000 stamp=0123456789abcdef"
UNAVAILABLE = "mif=0 stamp=0000000000000000"
# Stock Zuma SHARED0..3 M/P/S tuples 347/4/0, 152/2/0, 391/6/1, 271/5/1.
PLL = "a15b0400,a0980200,a1870601,a10f0501"
ZERO = "00000000"


def sample(phase="live", mif=MIF, noc=(0, 1, 1, 2, 2, 3, 5, 4)):
    pairs = ",".join(f"{word:08x}" for word in noc)
    return f"{phase} {mif} pll={PLL} aux={','.join([ZERO] * 4)} noc={pairs}\n".encode()


LIVE = sample()
CYCLES = LIVE + b"".join(sample(phase) for phase in PHASES) * 3


class Rates(unittest.TestCase):
    def test_parents(self):
        paths = ("NOCL1A", "NOCL1B", "NOCL2AA", "NOCL2AB")
        first = (1065984000, 933888000, 800768000, 666009600, 710656000, 622592000, None, None)
        others = (800768000, 666009600, 622592000, 532992000, 466944000, 400384000, None, 24576000)
        for i, path in enumerate(paths):
            for selector, hz in enumerate(first if i == 0 else others):
                with self.subTest(path=path, selector=selector):
                    words = [0] * 8
                    words[i * 2] = 0x10000000 | selector
                    words[i * 2 + 1] = 0x1000000f
                    if hz is None:
                        with self.assertRaises(ValueError):
                            report(sample(noc=words))
                    else:
                        rates = report(sample(noc=words))["live"]["configured_hz"]
                        self.assertEqual(rates[path], hz // 16)

    def test_busy_or_bad_selected_pll(self):
        for i in range(8):
            words = [0] * 8
            words[i] = 1 << 16
            with self.assertRaises(ValueError):
                report(sample(noc=words))
        # Disabled, unlocked, bad M/P/S, reference and VCO outside spec.
        for word in (b"215b0400", b"815b0400", b"a0000400", b"a15b0000", b"a15b0407",
                     b"a0640100", b"a15b0700", b"a0600400", b"a3000400"):
            with self.assertRaises(ValueError):
                report(LIVE.replace(b"a15b0400", word))
        for i in range(4):
            aux = [ZERO] * 4
            aux[i] = "80000000"
            with self.assertRaises(ValueError):
                report(LIVE.replace((",".join([ZERO] * 4)).encode(), ",".join(aux).encode()))

    def test_missing_stable_bit(self):
        awake = sample(noc=(4, 1, 4, 0, 3, 1, 3, 1))
        missing = awake.replace(b"a0980200", b"80980200")
        with self.assertRaises(ValueError):
            report(missing)
        live = report(missing, partial=True)["live"]
        self.assertEqual(live["unstable_sources"], {"NOCL1B": "SHARED1"})
        self.assertEqual(live["configured_hz"], {"NOCL1A": 355328000, "NOCL1B": None,
                                                "NOCL2AA": 266496000, "NOCL2AB": 266496000})
        mixed = CYCLES.replace(sample("timer"), missing.replace(b"live", b"timer"), 1)
        history = report(mixed, cycles=True, partial=True)["cycles"]
        self.assertEqual(history[0]["timer"], live)
        self.assertFalse(history[1]["timer"]["unstable_sources"])
        for failure in (b"timer changed=20000 busy=00\n", b"timer changed=00000 busy=01\n"):
            rejected = CYCLES.replace(sample("timer"), failure, 1)
            for partial in (False, True):
                with self.assertRaisesRegex(ValueError, "Rejected timer pair"):
                    report(rejected, cycles=True, partial=partial)
        for bad in (missing.replace(b"80980200", b"00980200"),
                    missing.replace(b"80980200", b"80980000"),
                    missing.replace(b"00000000,00000000", b"00000000,00000001", 1),
                    missing.replace(b"00000004", b"00010004"),
                    missing.replace(b"00000004", b"00000006"),
                    sample(noc=(1, 0, 2, 1, 4, 2, 4, 3)).replace(b"a0980200", b"80980200")):
            with self.assertRaises(ValueError):
                report(bad, partial=True)

    def test_mif(self):
        for mhz in (3744, 3172, 2730, 2288, 2028, 1716, 1539, 1352, 1014, 845, 676, 546, 421):
            live = report(LIVE.replace(b"421000", str(mhz * 1000).encode()))["live"]
            self.assertEqual(live["mif_khz"], mhz * 1000)
            self.assertEqual(live["stamp"], "0123456789abcdef")
        for bad in (b"421", b"421000000", b"422000", b"0421000", b"0"):
            with self.assertRaises(ValueError):
                report(LIVE.replace(b"421000", bad))
        missing = CYCLES.replace(MIF.encode(), UNAVAILABLE.encode())
        with self.assertRaises(ValueError):
            report(missing, cycles=True)
        for mixed in (CYCLES, missing.replace(b"mif=0", b"mif=421000", 1),
                      missing.replace(b"stamp=0", b"stamp=1", 1),
                      missing.removesuffix(sample("after", UNAVAILABLE)) + sample("after")):
            with self.assertRaises(ValueError):
                report(mixed, cycles=True, noc_only=True)

    def test_framing(self):
        for bad in (b"", LIVE + LIVE, LIVE + b"\n", LIVE.replace(b"\n", b"\r\n"),
                    LIVE.replace(b"a15b", b"A15B"), LIVE.replace(b"abcdef", b"abcde"),
                    LIVE.replace(b"pll=", b"pll=00000000,"), LIVE.replace(b"aux=", b"aux=0,"),
                    LIVE.replace(b" noc=", b"  noc="), LIVE[:-2], LIVE[:-1] + b",00000000"):
            with self.assertRaises(ValueError):
                report(bad)
        for bad in (LIVE, CYCLES.removesuffix(sample("after")), CYCLES + sample("before"),
                    CYCLES.replace(b"exit", b"timer", 1), CYCLES.replace(b"live", b"before")):
            with self.assertRaises(ValueError):
                report(bad, cycles=True)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = Path(directory) / "capture"

            def run(*args):
                return subprocess.run([sys.executable, "-IB", CLI, *args, capture], capture_output=True)

            capture.write_bytes(LIVE)
            decoded = json.loads(run("--awake").stdout)
            self.assertEqual(decoded["cycles"], [])
            self.assertEqual(decoded["live"]["configured_hz"],
                             {"NOCL1A": 532992000, "NOCL1B": 222003200,
                              "NOCL2AA": 155648000, "NOCL2AB": 80076800})
            for args in ((), ("--cycles",), ("--awake", "--cycles"), ("--awake", "--noc-only")):
                self.assertNotEqual(run(*args).returncode, 0)
            capture.write_bytes(CYCLES.removesuffix(sample("after")) + sample("after", MIF.replace("421000", "546000")))
            decoded = json.loads(run("--cycles").stdout)
            self.assertEqual([cycle["after"]["mif_khz"] for cycle in decoded["cycles"]],
                             [421000, 421000, 546000])
            capture.write_bytes(CYCLES.replace(b"a0980200", b"80980200", 1))
            self.assertNotEqual(run("--cycles").returncode, 0)
            decoded = json.loads(run("--cycles", "--partial").stdout)
            self.assertEqual(decoded["live"]["unstable_sources"], {"NOCL2AA": "SHARED1"})
            self.assertIsNone(decoded["live"]["configured_hz"]["NOCL2AA"])
            capture.write_bytes(CYCLES.replace(MIF.encode(), UNAVAILABLE.encode()))
            decoded = json.loads(run("--cycles", "--noc-only").stdout)
            self.assertIsNone(decoded["live"]["mif_khz"])
            self.assertIsNone(decoded["cycles"][2]["timer"]["stamp"])
            capture.write_bytes(b"private payload\n")
            result = run("--awake")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertNotIn(b"private", result.stderr)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check AP stop timing against a synthetic driver trace and two clocks."""

import copy
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SCRIPT = TOOLS / "shiba-wlan-ap-report.py"
report = runpy.run_path(str(SCRIPT))["report"]
driver = runpy.run_path(str(TOOLS / "shiba-wlan-rejoin-report.py"))["report"]
MS = 1_000_000
PHONE = 250_000 * MS


def trial(host=700_000 * MS, ppm=0):
    def clock(ms):
        return host + ms * (MS + ppm)

    def samples(base):
        return [[clock(ms) - 450_000, PHONE + ms * MS, clock(ms) + 550_000]
                for ms in range(base, base + 60, 5)]

    trace = bytearray()
    for connect, call in [(100, 1300), (1900, 2010)]:
        for step, ms in enumerate((connect, connect + 50, call, call + 1, call + 2, 0, call + 70), 1):
            if ms:
                fields = "16 0 2 0" if step == 5 else "0 0 0 0"
                trace.extend(f"{PHONE // 1000 + ms * 1000} 4 {step} {fields}\n".encode())
    start = PHONE // 1000 + 2_000_000
    stop = driver(trace, 2, stop=(start, start + 100_000))
    stop["stop_us"] = start
    events = [["join", clock(200)], ["leave", clock(1310)],
              ["join", clock(1960)], ["leave", clock(2033)]]
    return dict(stop=stop, events=events, before=samples(1000), after=samples(2250),
                cutoff_ns=clock(12500))


class TestAPReport(unittest.TestCase):
    def test_legacy_fields(self):
        self.assertEqual(report(**trial()), dict(
            state="departed", call_to_leave_ms=[22.209, 23.69],
            done_to_leave_ms=[-47.721, -46.38], clock_span_ms=1.481,
            offline_ms=10399.299))

    def test_authorization_relative_to_sample_and_stop(self):
        for ppm in (-850, 0, 950):
            for sample in (1900, 1940, 1950, 1960, 1970, 2000):
                data = trial(ppm=ppm)
                result = report(**data, supplicant_us=PHONE // 1000 + sample * 1000)
                self.assertEqual(result["join_to_sample_us"], (sample - 1950) * 1000)
                for key, delay in (("auth_to_sample_ms", sample - 1960), ("auth_to_stop_ms", 40)):
                    lo, hi = result[key]
                    self.assertLessEqual(lo, delay * (1 + ppm / MS))
                    self.assertGreaterEqual(hi, delay * (1 + ppm / MS))
                    self.assertLess(hi - lo, 3)

    def test_missing_events_and_late_join(self):
        data = trial()
        data["supplicant_us"] = data["stop"]["stop_us"] - 5000
        timing, last = data["stop"]["stop"], data["stop"]["attempts"][-1]
        for delay in (None, -3000, 0):
            timing["join_to_stop_us"] = delay
            last["join_to_call_us"] = None if delay is None else delay + timing["stop_to_call_us"]
            for count in (2, 3, 4):
                result = report(**dict(data, events=data["events"][:count]))
                self.assertEqual(result["join_to_sample_us"], None if delay is None else delay - 5000)
                for key in ("auth_to_sample_ms", "auth_to_stop_ms"):
                    self.assertEqual(result[key] is None, count == 2)

    def test_invalid_sample_or_join(self):
        data = trial()
        stop = data["stop"]["stop_us"]
        for sample in (stop - 100001, stop + 1, True, float(stop), None):
            with self.assertRaises(ValueError):
                report(**data, supplicant_us=sample)
        for delay in (True, 50001, None, 50000.0):
            data["stop"]["stop"]["join_to_stop_us"] = delay
            with self.assertRaises(ValueError):
                report(**data, supplicant_us=stop)

    def test_clock_uncertainty_at_sample(self):
        data = trial()
        # Keep the call close to the last batch. Put the sample and
        # stop request 30 seconds from either batch, with excessive drift.
        shift = 30_000 * MS
        for key, delta in (("before", -shift), ("after", shift)):
            data[key] = [[n + delta for n in row] for row in data[key]]
        data["cutoff_ns"] += shift
        data["events"][-1][1] += shift
        stop = data["stop"]
        for field in ("stop_duration_us", "stop_to_call_us"):
            stop["stop"][field] += shift // 1000
        for field in ("connect_to_call_us", "join_to_call_us"):
            stop["attempts"][-1][field] += shift // 1000
        self.assertLess(report(**data)["clock_span_ms"], 3)
        with self.assertRaises(ValueError):
            report(**data, supplicant_us=stop["stop_us"] - 10_000)

    def test_arrival_bracket_includes_actual_times(self):
        for host in (1000 * MS, 700_000 * MS):
            for ppm in (-850, 0, 950):
                data = trial(host, ppm)
                # Make one round trip slower without moving the device clock.
                data["before"][2][2] += 3 * MS
                result = report(**data)
                self.assertEqual(result["state"], "departed")
                self.assertGreaterEqual(result["offline_ms"], 10_000)
                self.assertLess(result["clock_span_ms"], 3)
                for key, delta in (("call_to_leave_ms", 23), ("done_to_leave_ms", -47)):
                    lo, hi = result[key]
                    self.assertLessEqual(lo, delta * (1 + ppm / MS))
                    self.assertGreaterEqual(hi, delta * (1 + ppm / MS))

    def test_no_authorization_is_distinct_from_missing_departure(self):
        for count, state in [(2, "not-authorized"), (3, "missing-departure")]:
            data = trial()
            del data["events"][count:]
            result = report(**data)
            self.assertEqual(result["state"], state)
            self.assertIsNone(result["call_to_leave_ms"])
            self.assertIsNone(result["done_to_leave_ms"])

    def test_pairing(self):
        data = trial()
        a, b, c, d = data["events"]
        for events in ([], [a], [b, a], [a, a], [a, b, d], [a, b, c, c],
                       [a, b, c, d, c], [a, b, c, ["leave", c[1]]],
                       [a, b, ["join", b[1] + 1]], [a, ["leave", a[1] + 1]],
                       [a, b, c, ["leave", data["cutoff_ns"] + 1]],
                       [a, b, c, ["disabled", d[1]]], [a, b, c, ["leave", d[1], "private"]]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                report(**dict(data, events=events))

    def test_brackets(self):
        for shift in (-100, 100):
            data = trial()
            for row in data["after"]:
                row[1] += shift * MS
            with self.assertRaises(ValueError):
                report(**data)
        data = trial()
        for batch in ("before", "after"):
            for bad in (data[batch][:-1], list(reversed(data[batch])),
                        [[a, b, c + 1_000_000_000] for a, b, c in data[batch]]):
                with self.assertRaises(ValueError):
                    report(**(data | {batch: bad}))

    def test_bad_input(self):
        data = trial()
        for path, bad in [(("cutoff_ns",), data["cutoff_ns"] - 500 * MS),
                          (("stop", "stop_us"), False), (("stop", "online"), True),
                          (("stop", "stop_us"), 1), (("before", 0, 1), None),
                          (("events", 3, 1), 9.5), (("stop", "stop", "stop_duration_us"), 1),
                          (("stop", "attempts", -1, "disconnect_us"), -1)]:
            invalid = copy.deepcopy(data)
            obj = invalid
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = bad
            with self.subTest(path=path), self.assertRaises(ValueError):
                report(**invalid)

    def test_cli(self):
        def cli(data):
            return subprocess.run([sys.executable, "-IB", SCRIPT], input=json.dumps(data).encode(),
                                  capture_output=True)

        data = trial()
        result = cli(data)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), report(**data))
        self.assertNotIn(str(PHONE).encode(), result.stdout)
        data["supplicant_us"] = data["stop"]["stop_us"] - 5000
        result = cli(data)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), report(**data))
        self.assertNotIn(str(data["supplicant_us"]).encode(), result.stdout)
        result = cli(dict(data, private_identifier="private_payload"))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"private", result.stderr)


if __name__ == "__main__":
    unittest.main()

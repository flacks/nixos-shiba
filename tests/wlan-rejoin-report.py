#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the driver recorder and exercise the reconnect trace checks."""

import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "tools/shiba-wlan-rejoin-report.py"
report = runpy.run_path(str(READER))["report"]
PATCH = ROOT / "pkgs/bcm4398/shiba-rejoin.patch"
STUB = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <sys/types.h>

typedef unsigned long long u64;
typedef unsigned int u32;
struct net_device { int ifindex; };
static int held;
static u64 now;
#define DEFINE_SPINLOCK(name) int name
#define spin_lock_irqsave(lock, flags) do { assert(!held); held = 1; flags = *(lock); } while (0)
#define spin_unlock_irqrestore(lock, flags) do { assert(held); held = 0; *(lock) = flags; } while (0)
static u64 ktime_get_boottime_ns(void) { assert(held); return now += 1000; }
#define BUILD_BUG_ON(cond) _Static_assert(!(cond), "size")
#define PAGE_SIZE 4096
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define sysfs_emit_at(buf, off, ...) (assert(!held), snprintf(buf+off, PAGE_SIZE-off, __VA_ARGS__))
"""
MAIN = r"""
int main(void)
{
    struct net_device dev = {3};
    char buf[PAGE_SIZE];
    assert(!shiba_rejoin_read(buf));
    shiba_note(REJOIN_CONNECT, &dev, 0, 0, 0, 0);
    shiba_note(REJOIN_CALL, &dev, 0, 0, 0, 0);
    shiba_note(REJOIN_ASSOC_FAIL, &dev, 0, 4, 0, 0);
    shiba_note(REJOIN_RET, &dev, 0, 0, 0, 0);
    shiba_note(REJOIN_DONE, &dev, 0, 0, 0, 0);
    assert(shiba_rejoin_read(buf) > 0);
    fputs(buf, stdout);
    shiba_trace_count = 0;
    for (int i = 0; i < 8; ++i) {
        shiba_note(REJOIN_CONNECT, &dev, 0, 0, 0, 0);
        shiba_note(REJOIN_JOIN, &dev, 0, 0, 0, 0);
        shiba_note(REJOIN_CALL, &dev, 0, 0, 0, 0);
        if (i & 1)
            shiba_note(REJOIN_RET, &dev, 0, 0, 0, 0);
        shiba_note(REJOIN_FW, &dev, 16, 0, 2, 0);
        if (!(i & 1))
            shiba_note(REJOIN_RET, &dev, 0, 0, 0, 0);
        shiba_note(REJOIN_DONE, &dev, 0, 0, 0, 0);
        assert(shiba_rejoin_read(buf) > 0);
    }
    fputs(buf, stdout);
    shiba_note(REJOIN_CONNECT, &dev, 0, 0, 0, 0);
    assert(shiba_rejoin_read(buf) == -EOVERFLOW);
    return 0;
}
"""


def trace(steps):
    return b"".join(f"{i} 3 {step} ".encode() + (b"16 0 2 0\n" if step == 5 else b"0 0 0 0\n")
                    for i, step in enumerate(steps, 1))


class TestRejoin(unittest.TestCase):
    def test_driver_call_fields(self):
        # Exercise the expressions the driver compiles, including the default
        # source. The profile flag must be sampled before DHD sets act=true.
        patch = PATCH.read_text()
        added = "\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))
        state = added[added.index("rejoin_state = "):].split(";", 1)[0] + ";"
        call = added[added.index("shiba_note(REJOIN_CALL"):].split(";", 1)[0] + ";"
        code = r"""
#include <assert.h>
#define BIT(n) (1U << (n))
#define WDEV_SSID_LEN(w) ((w)->len)
struct wireless_dev { int connected, len, shiba_disconnect_source; };
enum { REJOIN_CALL = 3 };
static int mask, origin;
static void shiba_note(int step, int device, int source, int flags, int reason, int rc)
{
    assert(step == REJOIN_CALL && device == 7 && rc == 0 && reason == 3);
    assert(source == (origin ? origin : 4) && flags == mask);
}
int main(void)
{
    for (origin = 0; origin < 4; origin++) {
        for (mask = 0; mask < 32; mask++) {
            int connected = mask & 1, conn_in_progress = mask & 2, act = mask & 4;
            struct wireless_dev w = { mask & 8, mask & 16, origin }, *wdev = &w;
            int dev = 7, reason_code = 3, rejoin_state;
            STATE_EXPR
            act = 1;
            CALL_EXPR
        }
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "call"
            subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                           ["-std=gnu11", "-Wall", "-Werror", "-x", "c", "-o", exe, "-"],
                           input=code.replace("STATE_EXPR", state).replace("CALL_EXPR", call),
                           check=True, text=True)
            subprocess.run([exe], check=True)

    def test_stop_window_only_on_last_completed_connection(self):
        raw = trace([1, 2, 3, 4, 5, 7] * 2)
        for span in ((1, 6), (8, 11), (10, 12), (8, 7)):
            with self.assertRaises(ValueError):
                report(raw, 2, stop=span)
        self.assertEqual(report(raw, 2, stop=(7, 12))["stop"],
                         dict(join_to_stop_us=-1, stop_to_call_us=2, stop_duration_us=5))
        self.assertEqual(report(raw, 2, stop=(9, 13))["stop"]["join_to_stop_us"], 1)
        with self.assertRaises(ValueError):
            report(raw + b"13 3 1 0 0 0 0\n14 3 2 0 0 0 0\n", 2, True, stop=(7, 12))

    def test_driver(self):
        additions = "\n".join(line[1:] for line in PATCH.read_text().splitlines()
                              if line.startswith("+") and not line.startswith("+++"))
        end = "return len;\n}"
        body = additions[additions.index("enum shiba_step"):additions.index(end) + len(end)]
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test"
            subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                           ["-std=c11", "-Wall", "-Werror", "-x", "c", "-o", exe, "-"],
                           input=(STUB + body + MAIN).encode(), check=True)
            raw = subprocess.check_output([exe])
        records = raw.splitlines(keepends=True)
        attempt, = report(b"".join(records[:5]), 1)["attempts"]
        self.assertEqual(attempt["handler"], "association-failure")
        self.assertEqual(attempt["indication"], [0, 4, 0])
        raw = b"".join(records[5:])
        result = report(raw, 8)
        self.assertEqual(result["missing_or_late_joins"], 0)
        self.assertEqual([a["event_us"] for a in result["attempts"]], [1, 2] * 4)
        for i in range(48):
            # The absence of the success handler is itself observable.
            rows = raw.splitlines(keepends=True)
            rows.pop(i)
            if i % 6 == 1:
                self.assertEqual(report(b"".join(rows), 8)["missing_or_late_joins"], 1)
            else:
                with self.assertRaises(ValueError):
                    report(b"".join(rows), 8)

    def test_association_failure_is_not_link_down(self):
        for index, order in enumerate(([1, 3, 8, 4, 7], [1, 3, 4, 8, 7]), 1):
            raw = trace(order).replace(b" 8 0 0 0 0\n", b" 8 0 4 0 0\n")
            result = report(raw, 1, stop=(2, 6))
            self.assertEqual(result["failed_joins"], 1)
            self.assertEqual(result["timeouts"], 0)
            self.assertIsNone(result["stop"]["join_to_stop_us"])
            attempt, = result["attempts"]
            self.assertEqual(attempt["handler"], "association-failure")
            self.assertEqual(attempt["event_us"], index)
            self.assertEqual(attempt["indication"], [0, 4, 0])
        # A link event while associating can also take the failure path.
        self.assertEqual(report(raw.replace(b"8 0 4 0", b"8 16 0 2"), 1)["failed_joins"], 1)
        def failed(steps):
            return trace(steps).replace(b" 8 0 0 0 0\n", b" 8 0 4 0 0\n")

        for bad in (trace([1, 3, 4, 7]), trace([1, 3, 4, 8, 7]),
                    failed([1, 3, 5, 4, 8, 7]), failed([1, 8, 3, 4, 7])):
            with self.assertRaises(ValueError):
                report(bad, 1)

    def test_no_stale_join(self):
        raw = trace([1, 2, 3, 4, 5, 7, 1, 3, 5, 4, 7, 1, 2])
        result = report(raw.replace(b"9 3 5 16 0 2", b"9 3 5 0 4 0"), 2, True)
        self.assertEqual(result["failed_joins"], 1)
        self.assertEqual(result["missing_or_late_joins"], 1)
        self.assertIsNone(result["attempts"][1]["join_to_call_us"])
        with self.assertRaises(ValueError):
            report(raw, 2)

    def test_second_disassociation_without_connect(self):
        # An extra call after the AP has already reported departure must
        # fail even if the first disconnect and both ioctl returns were OK.
        steps = [1, 2, 3, 4, 5, 7]
        for extra in ([3, 4, 6, 7], [3, 4, 5, 7], [3]):
            for count in (1, 2):
                with self.assertRaisesRegex(ValueError, "Repeated disassociation"):
                    report(trace(steps + extra), count)
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            report(trace([3, 4, 6, 7]), 1)
        self.assertEqual(report(trace(steps * 2), 2)["timeouts"], 0)

    def test_disconnect_source_and_state(self):
        rows = trace([1, 2, 3, 4, 5, 7] * 4)
        old = report(rows, 4)
        names = ["nl80211", "netdev-down", "owner-work", "other"]
        bits = ["dhd_connected", "dhd_connecting", "profile_active", "cfg_connected", "ssid_present"]
        for mask in range(32):
            tagged = rows
            for source in range(1, 5):
                tagged = tagged.replace(b" 3 3 0 0 0 0\n",
                                        f" 3 3 {source} {mask} 65535 0\n".encode(), 1)
            result = report(tagged, 4)
            for attempt, name in zip(result["attempts"], names):
                call = attempt.pop("call")
                self.assertEqual(call, dict(source=name, reason=65535,
                                            **{key: bool(mask & (1 << i)) for i, key in enumerate(bits)}))
                self.assertTrue(all(type(call[key]) is bool for key in bits))
            self.assertEqual(result, old)

    def test_mixed_or_invalid_disconnect_tags(self):
        rows = trace([1, 2, 3, 4, 5, 7] * 2)
        first, second = b"3 3 3 0 0 0 0\n", b"9 3 3 0 0 0 0\n"
        for row in (first, second):
            with self.assertRaises(ValueError):
                report(rows.replace(row, row.replace(b"0 0 0 0", b"1 0 0 0")), 2)
        for triple in (b"0 0 1", b"0 1 0", b"1 32 3", b"5 0 0", b"1 1 65536"):
            with self.assertRaisesRegex(ValueError, "Inconsistent"):
                report(rows.replace(b" 3 3 0 0 0 0\n", b" 3 3 " + triple + b" 0\n"), 2)

    def test_repeated_disconnect_diagnostic(self):
        raw = trace([1, 2, 3, 4, 5, 7]).replace(b"3 3 3 0 0 0 0\n", b"3 3 3 1 29 3 0\n")
        repeat = b"42 3 3 2 28 0 0\n43 3 4 0 0 0 0\n44 3 6 0 0 0 0\n45 3 7 0 0 0 0\n"
        result = subprocess.run([sys.executable, "-IB", READER, "1"],
                                input=raw + repeat, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        prefix = b"Repeated disassociation without an intervening connect request "
        self.assertTrue(result.stderr.startswith(prefix))
        with self.assertRaises(ValueError) as legacy:
            report(trace([1, 2, 3, 4, 5, 7, 3]), 1)
        self.assertEqual(str(legacy.exception).encode(), prefix.rstrip())
        first = dict(source="nl80211", dhd_connected=True, dhd_connecting=False,
                     profile_active=True, cfg_connected=True, ssid_present=True, reason=3)
        self.assertEqual(json.loads(result.stderr[len(prefix):]), dict(
            gap_us=36, first=first, repeat=dict(first, source="netdev-down", dhd_connected=False, reason=0)))
        for invalid in (b"0 0 0", b"5 28 0", b"2 32 0", b"2 28 65536"):
            with self.assertRaisesRegex(ValueError, "Inconsistent"):
                report(raw + repeat.replace(b"2 28 0", invalid), 1)

    def test_late_join_timeout(self):
        raw = trace([1, 3, 2, 4, 6, 7])
        result = report(raw, 1)
        self.assertEqual(result["timeouts"], 1)
        self.assertEqual(result["attempts"][0]["join_to_call_us"], -1)
        self.assertIsNone(result["attempts"][0]["event_us"])
        # Equal timestamps can still have different event order.
        same = report(raw.replace(b"3 3 2", b"2 3 2"), 1)
        self.assertEqual(same["missing_or_late_joins"], 1)

    def test_reject(self):
        raw = trace([1, 2, 3, 4, 5, 7])
        for bad in (raw[:-1], raw + raw, raw.replace(b"5 3 5", b"5 4 5"),
                    raw.replace(b"16 0 2", b"0 0 0"), raw.replace(b"16 0 2", b"16 0 4294967296"),
                    raw.replace(b"0 2 0", b"0 2 1"), raw.replace(b"5 3 5", b"3 3 5"),
                    trace([2, 1, 3, 4, 5, 7]), trace([1, 2, 5, 3, 4, 7]),
                    trace([1, 2, 3, 6, 4, 7]), trace([1, 2, 3, 4, 5, 5, 7])):
            with self.assertRaises(ValueError):
                report(bad, 1)


if __name__ == "__main__":
    unittest.main()

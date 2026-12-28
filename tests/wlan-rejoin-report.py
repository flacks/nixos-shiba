#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the driver recorder and exercise the reconnect trace checks."""

import os
from pathlib import Path
import runpy
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
report = runpy.run_path(str(ROOT / "tools/shiba-wlan-rejoin-report.py"))["report"]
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

    def test_no_stale_join(self):
        raw = trace([1, 2, 3, 4, 5, 7, 1, 3, 5, 4, 7, 1, 2])
        result = report(raw.replace(b"9 3 5 16 0 2", b"9 3 5 0 4 0"), 2, True)
        self.assertEqual(result["failed_joins"], 1)
        self.assertEqual(result["missing_or_late_joins"], 1)
        self.assertIsNone(result["attempts"][1]["join_to_call_us"])
        with self.assertRaises(ValueError):
            report(raw, 2)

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

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the phone's local workload against simulated CPU placement and time."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import call, Mock, patch


worker = Path(__file__).resolve().parents[1] / "tools/shiba-wlan-baseline.py"
baseline = runpy.run_path(str(worker))["baseline"]
module = baseline.__globals__


class Baseline(unittest.TestCase):
    def setUp(self):
        self.original = set(range(9))
        self.mask = self.original
        self.moves = []

        def move(pid, mask):
            self.assertEqual(pid, 0)
            self.moves.append(mask)
            self.mask = mask

        self.scheduler = Mock()
        self.scheduler.sched_getaffinity.side_effect = lambda pid: self.mask
        self.scheduler.sched_setaffinity.side_effect = move
        self.clock = Mock()
        self.enterContext(patch.dict(module, os=self.scheduler, time=self.clock))

    def test_rotating_order_and_medians(self):
        data = [(0, 3), (4, 8), (8, 7), (4, 7), (8, 9), (0, 1),
                (8, 8), (0, 2), (4, 9)]
        copies = []

        def copy(source, target, count):
            self.assertEqual(len(source), len(target))
            self.assertEqual(len(source) * count, 256 << 20)
            copies.append(len(source))
            return 500

        with patch.dict(module, time_loop=Mock(side_effect=[t for _, t in data]),
                        time_copy=copy):
            result = baseline(400_000)
        self.assertEqual(self.moves, [{cpu} for cpu, _ in data] * 3 + [self.original])
        self.assertEqual(copies, [16 << 10] * 9 + [16 << 20] * 9)
        self.assertEqual(len(result), 9)
        for cpu, median in [(0, 2), (4, 8), (8, 8)]:
            self.assertEqual(result[f"cpu{cpu}_loop_ns"], median)
            for key in ("small", "large"):
                self.assertEqual(result[f"cpu{cpu}_{key}_ns"], 500)

    def test_reject_low_memory_or_missing_cpu_before_work(self):
        with self.assertRaises(ValueError):
            baseline(299_999)
        self.mask = {0, 4}
        with self.assertRaises(ValueError):
            baseline(400_000)
        self.assertFalse(self.moves)

    def test_restore_on_error(self):
        with patch.dict(module, time_loop=Mock(side_effect=[25, RuntimeError])):
            with self.assertRaises(RuntimeError):
                baseline(400_000)
        self.assertEqual(self.moves, [{0}, {4}, self.original])

    def test_reject_migration_or_invalid_time(self):
        for elapsed in (1, 0):
            with self.subTest(elapsed=elapsed):
                self.scheduler.sched_getaffinity.side_effect = [
                    self.original, {4} if elapsed else {0}]
                with patch.dict(module, time_loop=Mock(return_value=elapsed)):
                    with self.assertRaises(ValueError):
                        baseline(400_000)
                self.assertEqual(self.mask, self.original)

    def test_workloads(self):
        self.clock.process_time_ns.side_effect = [10, 40, 50, 100]
        self.assertEqual(module["time_loop"](), 30)
        target = bytearray(b"bbbb")
        self.assertEqual(module["time_copy"](b"aaaa", target, 2), 50)
        self.assertEqual(target, b"aaaa")
        self.assertEqual(self.clock.process_time_ns.call_args_list, [call()] * 4)


if __name__ == "__main__":
    unittest.main()

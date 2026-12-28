#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the local stream worker with synthetic kernel attributes and logs."""

import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import unittest
from unittest.mock import Mock, call, patch


worker = Path(__file__).resolve().parents[1] / "tools/shiba-wlan-slab.py"
main = runpy.run_path(str(worker))["main"]
module = main.__globals__
workload = module["workload"]
SLAB = Path("/sys/kernel/slab")
CACHE = SLAB / "kmalloc-2k"
CMD = Path("/proc/cmdline")
TAINT = Path("/proc/sys/kernel/tainted")
PATHS = Path("/proc/shiba_skb_path")
DEBUG = b"slab_debug=F,kmalloc-2k"
CLEAN = b"DEBUG PREFIX WARNING: unrelated driver message\n"
SUCCESS = "AF_UNIX rounds=4096 sendmsg=8192 bytes=12288000\n"
BEFORE = (b"all direct=200 empty=3 fallback=1 other=0 miss=0 bad=0\n"
          b"task direct=0 empty=0 fallback=0 other=0 miss=0 bad=0\n")
AFTER = (b"all direct=8496 empty=17 fallback=4 other=0 miss=0 bad=0\n"
         b"task direct=8181 empty=10 fallback=1 other=0 miss=0 bad=0\n")
MEASURED = (SUCCESS + "before direct=200 empty=3 fallback=1\n"
            "all direct=8496 empty=17 fallback=4\n"
            "task direct=8181 empty=10 fallback=1\n")


class Slab(unittest.TestCase):
    def setUp(self):
        self.values = {
            CMD: b"console=tty0 " + DEBUG + b" quiet\n",
            TAINT: b"4\n",
            CACHE / "object_size": b"2048\n",
            CACHE / "sanity_checks": b"1\n",
            CACHE / "sheaf_capacity": b"0\n",
            SLAB / "kmalloc-1k/sanity_checks": b"0\n",
            SLAB / "kmalloc-4k/sanity_checks": b"0\n",
        }
        for attr in ("red_zone", "poison", "store_user", "trace"):
            self.values[CACHE / attr] = b"0\n"

        def read(path):
            if path not in self.values:
                raise FileNotFoundError
            return self.values[path]

        self.enterContext(patch.object(Path, "read_bytes", autospec=True, side_effect=read))
        self.lstat = self.enterContext(patch.object(Path, "lstat", autospec=True, side_effect=FileNotFoundError))
        self.io = Mock(O_WRONLY=os.O_WRONLY, O_NOFOLLOW=os.O_NOFOLLOW, O_RDONLY=os.O_RDONLY,
                       O_CLOEXEC=os.O_CLOEXEC, SEEK_SET=os.SEEK_SET)
        self.io.open.return_value = 31
        self.io.write.return_value = 1
        self.io.lseek.return_value = 0
        self.log = self.enterContext(patch.object(subprocess, "run"))
        self.log.return_value = subprocess.CompletedProcess(["dmesg"], 0, CLEAN, b"")
        self.exercise = Mock()
        self.enterContext(patch.dict(module, os=self.io, workload=self.exercise))

    def check(self, args=(), success=False):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(list(args))
        self.assertEqual(status, 0 if success else 1)
        expected = MEASURED if args else SUCCESS
        if "--burst" in args:
            expected = expected.replace("AF_UNIX ", "AF_UNIX depth=32 ")
        self.assertEqual(out.getvalue(), expected if success else "")
        self.assertEqual(err.getvalue(), "")

    def test_debug_stream_and_order(self):
        def exercise():
            self.assertEqual(self.log.call_count, 2)
            self.assertEqual(self.io.close.call_count, 1)
            workload()

        self.exercise.side_effect = exercise
        self.check(success=True)
        self.exercise.assert_called_once()
        self.assertEqual(self.lstat.call_args_list, [call(PATHS)] * 2)
        self.assertEqual(self.io.mock_calls, [
            call.open(CACHE / "validate", os.O_WRONLY | os.O_NOFOLLOW),
            call.write(31, b"1"), call.close(31),
        ] * 2)
        self.assertEqual(self.log.call_args_list, [
            call(["dmesg"], stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=5)
        ] * 4)

    def test_reject_other_arguments(self):
        for args in (("--debug",), ("--control", "--control"), ("--control", "extra")):
            self.check(args)
        self.assertFalse(self.io.mock_calls)
        self.log.assert_not_called()
        self.exercise.assert_not_called()

    def test_wrong_debug_options(self):
        for options in (b"", b"slab_debug", b"slab_debug=F", b"slab_debug=F,kmalloc-2k*",
                        b"-- " + DEBUG, DEBUG + b" " + DEBUG, DEBUG + b" slab_debug=-",
                        DEBUG + b" slub_debug", DEBUG + b" slub-debug=F",
                        DEBUG + b' "slab-debug=F"'):
            with self.subTest(options=options):
                self.values[CMD] = b"quiet " + options + b"\n"
                self.check()
        self.assertFalse(self.io.mock_calls)
        self.exercise.assert_not_called()

    def test_wrong_cache_or_taint(self):
        for path, expected in self.values.items():
            with self.subTest(path=path):
                wrong = b"1\n" if expected == b"0\n" else b"0\n"
                if path == TAINT:
                    wrong = b"8\n"
                with patch.dict(self.values, {path: wrong}):
                    self.check()
        self.assertFalse(self.io.mock_calls)
        self.exercise.assert_not_called()

    def test_post_workload_recheck(self):
        for path, value in ((CMD, b"quiet\n"), (TAINT, b"0\n"), (CACHE / "trace", b"1\n")):
            with self.subTest(path=path), patch.dict(self.values):
                self.io.reset_mock()
                self.exercise.side_effect = lambda: self.values.update({path: value})
                self.check()
                self.io.write.assert_called_once_with(31, b"1")

    def test_reject_diagnostics_at_all_boundaries(self):
        for fault in (b"BUG kmalloc-2k", b"BUG:", b"FIX kmalloc-2k", b"WARNING: CPU: 0",
                      b"Internal error:", b"Bad page state", b"SLUB kmalloc-2k: count"):
            for index in range(4):
                with self.subTest(fault=fault, index=index):
                    self.io.reset_mock()
                    self.log.side_effect = [self.log.return_value] * index + [
                        subprocess.CompletedProcess(["dmesg"], 0, fault + b" private details", b"")]
                    self.check()
                    self.assertEqual(self.io.write.call_count, (index + 1) // 2)

    def test_reject_unavailable_logs(self):
        for result in (subprocess.TimeoutExpired("dmesg", 5),
                       subprocess.CalledProcessError(1, "dmesg", stderr=b"private details"),
                       subprocess.CompletedProcess(["dmesg"], 0, b"", b""),
                       subprocess.CompletedProcess(["dmesg"], 0, CLEAN, b"private details")):
            self.log.side_effect = [result]
            self.check()
        self.assertFalse(self.io.mock_calls)

    def test_failed_validation(self):
        for result in (0, OSError("write failed")):
            self.io.reset_mock()
            self.io.write.side_effect = [result]
            self.check()
            self.io.close.assert_called_once_with(31)
        self.exercise.assert_not_called()

    def test_debug_refuses_path_reader(self):
        self.lstat.side_effect = None
        self.check()
        self.exercise.assert_not_called()
        self.assertFalse(self.io.mock_calls)

    def ordinary(self):
        self.values[CMD] = b"quiet\n"
        self.values[TAINT] = b"0\n"
        self.values[CACHE / "sheaf_capacity"] = b"12\n"
        del self.values[CACHE / "sanity_checks"]
        self.io.read.side_effect = [BEFORE, AFTER]

    def test_control_measures_without_validation(self):
        self.ordinary()

        def exercise():
            self.io.read.assert_called_once_with(31, 512)
            self.io.close.assert_not_called()
            workload()

        self.exercise.side_effect = exercise
        self.check(["--control"], success=True)
        self.exercise.assert_called_once()
        self.assertEqual(self.log.call_count, 2)
        self.assertEqual(self.io.mock_calls, [
            call.open(PATHS, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC),
            call.read(31, 512), call.lseek(31, 0, os.SEEK_SET), call.read(31, 512), call.close(31),
        ])

    def test_control_cache_and_health(self):
        self.ordinary()
        for path, value in ((CMD, DEBUG), (CMD, b"slub_debug=F"), (CACHE / "sanity_checks", b"0\n"),
                            (CACHE / "sheaf_capacity", b"0\n"), (CACHE / "object_size", b"4096\n")):
            with self.subTest(path=path), patch.dict(self.values, {path: value}):
                self.check(["--control"])
        self.assertFalse(self.io.mock_calls)
        self.exercise.side_effect = lambda: self.values.update({TAINT: b"4\n"})
        self.check(["--control"])
        self.io.write.assert_not_called()

    def test_burst_requires_control_and_checks_depth(self):
        self.check(["--burst"])
        self.exercise.assert_not_called()
        self.ordinary()
        self.exercise.side_effect = workload
        self.check(["--control", "--burst"], success=True)
        self.exercise.assert_called_once_with(32)

    def test_queue_before_reading(self):
        sender, receiver = Mock(), Mock()
        pending = []
        depths = []

        def send(args):
            pending.append(args[0])
            depths.append(len(pending))
            return len(args[0])

        sender.sendmsg.side_effect = send
        receiver.recv.side_effect = lambda size: pending.pop(0)
        module["transfer"](sender, receiver, 0, 32)
        self.assertEqual(depths, list(range(1, 33)))
        self.assertFalse(pending)

    def test_refuse_bad_first_snapshot(self):
        self.ordinary()
        for bad in (b"", AFTER, BEFORE[:-1], BEFORE + b"private details", OSError("private details"),
                    BEFORE.replace(b"200", b"0200"), BEFORE.replace(b"200", str(2**64).encode()),
                    BEFORE.replace(b"task ", b"all "), BEFORE.replace(b"bad=0", b"bad=1", 1)):
            with self.subTest(bad=bad):
                self.io.reset_mock()
                self.io.read.side_effect = [bad]
                self.check(["--control"])
                self.io.close.assert_called_once_with(31)
        self.exercise.assert_not_called()

    def test_refuse_bad_second_snapshot(self):
        self.ordinary()
        for bad in (AFTER[:-1], AFTER + b"extra\n", AFTER.replace(b"8181", b"8182"),
                    AFTER.replace(b"8496", b"8380"), AFTER.replace(b"17", b"12"),
                    AFTER.replace(b"fallback=4", b"fallback=1"), AFTER.replace(b"8181", b"8180"),
                    AFTER.replace(b"miss=0", b"miss=1", 1), AFTER.replace(b"other=0", b"other=1"),
                    AFTER.replace(b"bad=0\n", b"bad=1\n"), OSError("private details")):
            with self.subTest(bad=bad):
                self.io.reset_mock()
                self.io.read.side_effect = [BEFORE, bad]
                self.check(["--control"])
                self.io.close.assert_called_once_with(31)

    def test_control_io_failure(self):
        self.ordinary()
        self.io.open.side_effect = FileNotFoundError
        self.check(["--control"])
        self.exercise.assert_not_called()
        self.io.close.assert_not_called()
        self.io.open.side_effect = None
        self.io.lseek.return_value = 1
        self.check(["--control"])
        self.io.close.assert_called_once_with(31)

    def test_stream_failures(self):
        sender, receiver = Mock(), Mock()
        for sent, recv in ((1499, []), (1500, [b""]), (1500, [b"x" * 1500])):
            sender.sendmsg.return_value = sent
            receiver.recv.side_effect = recv
            with self.assertRaises(RuntimeError):
                module["transfer"](sender, receiver, 9)
        sender.sendmsg.side_effect = lambda args: len(args[0])
        receiver.recv.side_effect = lambda n: sender.sendmsg.call_args.args[0][0][1500 - n:1500 - n + 277]
        module["transfer"](sender, receiver, 9)


if __name__ == "__main__":
    unittest.main()

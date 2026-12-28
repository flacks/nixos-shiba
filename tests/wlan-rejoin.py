#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the early station disconnect with a simulated service and clock."""

import ipaddress
from pathlib import Path
import runpy
import unittest
from unittest.mock import MagicMock, Mock, patch


worker = Path(__file__).resolve().parents[1] / "tools/shiba-wlan-rejoin.py"
cycle = runpy.run_path(str(worker))["cycle"]


class Rejoin(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.state = b"wpa_state=DISCONNECTED\n"
        self.path = Mock()
        self.path.stat.return_value.st_ino = 15
        net = Mock()
        net.read_bytes.return_value = b"4\n"
        # Avoid real filesystem, control socket, process and timing operations.
        self.s = Mock()
        self.s.SYS = MagicMock()
        self.s.SYS.__truediv__.return_value = net
        self.s.CONTROL = MagicMock()
        self.s.CONTROL.__truediv__.return_value = self.path
        self.s.NET = "wlan0"
        self.s.USB = ipaddress.ip_network("192.0.2.0/30")
        self.s.addresses.return_value = [("usb0", None, ipaddress.ip_interface("192.0.2.2/30"))]
        self.s.CONFIG.exists.return_value = False
        self.s.ROUTED.exists.return_value = False
        self.s.mine.return_value = []
        self.s.run.return_value = b"1" * 32
        self.s.identity.return_value = 4
        self.s.associated.side_effect = [False, True]
        self.s.ctl.side_effect = self.reply
        self.s.wait_for.side_effect = self.wait
        self.clock = Mock()
        self.clock.monotonic_ns.side_effect = [0, 5_000_000, 11_000_000, 11_040_000]
        self.enterContext(patch.dict(cycle.__globals__, time=self.clock))

    def wait(self, check, seconds):
        if not check():
            raise TimeoutError

    def reply(self, command):
        if command == b"STATUS":
            return self.state
        self.commands.append(command)
        return b"OK\n"

    def test_same_socket_and_lease_restored(self):
        self.assertEqual(cycle(self.s), dict(ok=True, polls=2, elapsed_ms=11, issue_us=40))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"] * 2)
        self.assertEqual(self.s.ready.call_count, 2)
        self.assertEqual([call.args[1] for call in self.s.wait_for.call_args_list], [15, 15, 60])
        self.clock.sleep.assert_called_once_with(0.005)

    def test_required_guards(self):
        for method, value in [(self.s.addresses, []), (self.s.active, False),
                              (self.s.ONLINE.is_file, False), (self.s.CONFIG.exists, True),
                              (self.s.ready, False), (self.s.run, b"0" * 32),
                              (self.path.is_socket, False)]:
            with self.subTest(value=value), patch.object(method, "return_value", value):
                with self.assertRaises(ValueError):
                    cycle(self.s)
                self.assertFalse(self.commands)

    def test_offline_requires_clean_lease_and_unambiguous_status(self):
        for state in [b"", b"wpa_state=COMPLETED", self.state * 2, self.state + b"bssid=stale"]:
            self.state = state
            with self.assertRaises(TimeoutError):
                cycle(self.s)
        self.state = b"wpa_state=INACTIVE\n"
        self.s.mine.return_value = [1]
        with self.assertRaises(TimeoutError):
            cycle(self.s)
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"] * 5)

    def test_no_early_disconnect_on_timeout(self):
        self.clock.monotonic_ns.side_effect = [0, 60_000_000_000]
        with self.assertRaises(ValueError):
            cycle(self.s)
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_wait_for_fresh_join(self):
        trace = Mock()
        old = b"2 4 2 0 0 0 0\n3 4 7 0 0 0 0\n"
        pending = old + b"4 4 1 0 0 0 0\n"
        trace.read_bytes.side_effect = [old, pending, pending + b"6 4 2 0 0 0 0\n"]
        self.clock.monotonic_ns.side_effect = [0, 5_000_000, 11_000_000, 11_040_000,
                                               16_040_000, 16_090_000]
        self.assertEqual(cycle(self.s, trace), dict(ok=True, polls=2, elapsed_ms=11,
                                                  issue_us=5090, join_checks=2))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"] * 2)

    def test_reject_wrong_join(self):
        old = b"3 4 7 0 0 0 0\n"
        start = b"4 4 1 0 0 0 0\n"
        ready = b"5 4 2 0 0 0 0\n"
        check = cycle.__globals__["joined_after"]
        for data in [old, start + ready, old + ready, old + start + start,
                     old + start + ready * 2, old + start + b"6 5 2 0 0 0 0\n",
                     old + start + b"2 4 2 0 0 0 0\n", old + start + ready[:-1]]:
            with self.assertRaises(ValueError):
                check(old, data, 4)

    def test_join_wait_expires_without_second_disconnect(self):
        trace = Mock()
        trace.read_bytes.return_value = b"3 4 7 0 0 0 0\n"
        self.clock.monotonic_ns.side_effect = [0, 1, 2, 1_000_000_002]
        with self.assertRaises(ValueError):
            cycle(self.s, trace)
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_no_late_disconnect_after_clock_gap(self):
        self.clock.monotonic_ns.side_effect = [0, 1, 2, 1_000_000_002]
        with self.assertRaises(ValueError):
            cycle(self.s)
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_no_command_to_restarted_service(self):
        self.s.run.side_effect = [b"1" * 32, b"2" * 32, b"2" * 32]
        with self.assertRaises(ValueError):
            cycle(self.s)
        self.assertEqual(self.commands, [b"DISCONNECT"])

    def test_no_command_to_replacement(self):
        def replaced():
            self.path.stat.return_value.st_ino += 1
            return True

        self.s.associated.side_effect = replaced
        with self.assertRaises(ValueError):
            cycle(self.s)
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_restore_after_lost_reply(self):
        def lost(command):
            response = self.reply(command)
            if len(self.commands) == 3:
                raise TimeoutError
            return response

        self.s.ctl.side_effect = lost
        with self.assertRaises(TimeoutError):
            cycle(self.s)
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"] * 2)
        self.assertEqual(self.s.ready.call_count, 2)

    def test_no_success_if_final_lease_missing(self):
        self.s.ready.side_effect = [True, False]
        with self.assertRaises(TimeoutError):
            cycle(self.s)


if __name__ == "__main__":
    unittest.main()

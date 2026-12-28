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

    def stopping(self):
        self.clock.clock_gettime_ns.side_effect = [12_000_000, 53_000_000]
        self.s.run.side_effect = lambda *args: {
            "InvocationID": b"1" * 32, "ActiveState": b"inactive",
        }[args[args.index("-p") + 1]] if args[0] == "systemctl" else b"Link 4 (wlan0):\n"
        self.s.SYS.__truediv__.return_value.read_text.return_value = "0x1002"
        for path in (self.s.INDEX, self.s.ONLINE, self.path, self.s.OTHER):
            path.exists.return_value = False
        self.s.defaults.return_value = []

    def test_timed_stop_keeps_current_connection_until_shutdown(self):
        self.stopping()
        self.assertEqual(cycle(self.s, mode="--stop-timed"),
                         dict(ok=True, stop_us=12000, stopped_us=53000))
        self.assertFalse(self.commands)
        self.s.reconnect.assert_not_called()
        self.s.stop.assert_called_once_with()

    def test_service_stop_without_waiting_for_dhcp(self):
        self.stopping()
        result = cycle(self.s, mode="--stop")
        self.assertEqual(result, dict(ok=True, polls=2, elapsed_ms=11, issue_us=40,
                                     stop_us=12000, stopped_us=53000))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.stop.assert_called_once_with()
        self.assertEqual(self.s.ready.call_count, 1)
        self.s.guard_ssh.assert_called()

    def test_normal_reconnect_then_stop(self):
        self.stopping()
        result = cycle(self.s, mode="--stop-ready")
        self.assertEqual(result, dict(ok=True, stop_us=12000, stopped_us=53000))
        self.s.reconnect.assert_called_once_with()
        self.s.stop.assert_called_once_with()
        self.assertFalse(self.commands)

    def untraced_stop(self, mode, *statuses):
        self.stopping()
        self.clock.clock_gettime_ns.side_effect = [11_000_999, 12_000_000, 53_000_000]
        replies = iter((self.state, *statuses))
        self.s.ctl.side_effect = lambda cmd: next(replies) if cmd == b"STATUS" else self.reply(cmd)
        return cycle(self.s, mode=mode)

    def test_stop_at_associating_without_trace(self):
        result = self.untraced_stop("--stop-associating", b"wpa_state=SCANNING\n",
                                   b"id=0\nwpa_state=ASSOCIATING\nother=private\n")
        self.assertEqual(result, dict(ok=True, polls=2, elapsed_ms=11, issue_us=40,
                                     supplicant_us=11000, stop_us=12000, stopped_us=53000))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.associated.assert_not_called()
        self.s.stop.assert_called_once_with()

    def test_stop_at_completed_without_trace(self):
        result = self.untraced_stop("--stop-completed", b"wpa_state=ASSOCIATING\n",
                                   b"wpa_state=COMPLETED\n")
        self.assertEqual(result, dict(ok=True, polls=2, elapsed_ms=11, issue_us=40,
                                     supplicant_us=11000, stop_us=12000, stopped_us=53000))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.stop.assert_called_once_with()
        self.assertEqual(self.s.ready.call_count, 1)

    def test_associating_refuses_late_state_without_retry(self):
        for status in (b"ASSOCIATED", b"4WAY_HANDSHAKE", b"GROUP_HANDSHAKE", b"COMPLETED"):
            self.commands.clear()
            self.clock.monotonic_ns.side_effect = [0, 1, 2]
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.untraced_stop("--stop-associating", b"wpa_state=" + status + b"\n")
            self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.stop.assert_not_called()

    def test_untraced_stop_requires_unique_state(self):
        for mode in ("--stop-associating", "--stop-completed"):
            for status in (b"", b"FAIL\n", b"wpa_state=UNKNOWN\n",
                           b"wpa_state=ASSOCIATING\nwpa_state=COMPLETED\n",
                           b"wpa_state=COMPLETED\n" * 2, b"wpa_state=ASSOCIATING\n" * 2):
                self.clock.monotonic_ns.side_effect = [0, 1, 2]
                with self.subTest(mode=mode, status=status), self.assertRaises(ValueError):
                    self.untraced_stop(mode, status)
        self.s.stop.assert_not_called()

    def test_untraced_stop_requires_prompt_trigger(self):
        self.clock.monotonic_ns.side_effect = [0, 60_000_000_000]
        with self.assertRaises(ValueError):
            self.untraced_stop("--stop-associating", b"wpa_state=ASSOCIATING\n")
        self.s.stop.assert_not_called()
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_untraced_stop_propagates_cleanup_failure(self):
        self.s.ROUTED.exists.side_effect = [False, True]
        with self.assertRaises(ValueError):
            self.untraced_stop("--stop-completed", b"wpa_state=4WAY_HANDSHAKE\n",
                               b"wpa_state=COMPLETED\n")
        self.s.stop.assert_called_once_with()
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def completed_stop(self, wait, *entries):
        self.stopping()
        self.clock.clock_gettime_ns.side_effect = [11_000_999, 12_000_000, 53_000_000]
        old = b"3 4 7 0 0 0 0\n"
        trace = Mock()
        trace.read_bytes.side_effect = [old] + [old + entry for entry in entries]
        mode = "--stop-sample-wait" if wait else "--stop-sample"
        return cycle(self.s, trace, mode=mode)

    def test_sample_timestamps_supplicant_even_when_join_is_pending(self):
        result = self.completed_stop(False, b"4 4 1 0 0 0 0\n")
        self.assertEqual(result, dict(ok=True, polls=2, elapsed_ms=11, issue_us=40,
                                     supplicant_us=11000, stop_us=12000, stopped_us=53000))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.stop.assert_called_once_with()

    def test_sample_wait_uses_matching_join(self):
        connect = b"4 4 1 0 0 0 0\n"
        self.clock.monotonic_ns.side_effect = [0, 1, 2, 3, 5_000_003, 5_100_003]
        result = self.completed_stop(True, connect, connect + b"11500 4 2 0 0 0 0\n")
        self.assertEqual(result["supplicant_us"], 11000)
        self.assertEqual((result["join_checks"], result["join_seen"]), (2, 1))
        self.assertEqual(self.s.associated.call_count, 2)
        self.s.stop.assert_called_once_with()

    def test_sample_accepts_already_complete_current_join(self):
        result = self.completed_stop(False, b"4 4 1 0 0 0 0\n5 4 2 0 0 0 0\n")
        self.assertEqual(result["supplicant_us"], 11000)
        self.s.stop.assert_called_once_with()

    def test_sample_rejects_stale_supplicant_without_current_connect(self):
        with self.assertRaises(ValueError):
            self.completed_stop(False, b"")
        self.s.stop.assert_not_called()

    def test_stop_mode_requires_matching_trace_selection(self):
        for mode in ("--stop-sample", "--stop-wait", "--stop-sample-wait", "--bad"):
            with self.assertRaises(ValueError):
                cycle(self.s, mode=mode)
        for mode in ("--stop-associating", "--stop-completed"):
            with self.assertRaises(ValueError):
                cycle(self.s, Mock(), mode=mode)
        self.assertFalse(self.commands)

    def test_pending_stop_requires_fresh_connect(self):
        self.stopping()
        trace = Mock()
        old = b"3 4 7 0 0 0 0\n"
        trace.read_bytes.side_effect = [old, old, old + b"4 4 1 0 0 0 0\n"]
        result = cycle(self.s, trace, mode="--stop-pending")
        self.assertEqual(result, dict(ok=True, polls=2, elapsed_ms=11, issue_us=40,
                                     stop_us=12000, stopped_us=53000))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.stop.assert_called_once_with()
        self.s.associated.assert_not_called()

    def test_stop_waits_for_current_firmware_callback(self):
        self.stopping()
        old = b"3 4 7 0 0 0 0\n"
        connect = old + b"4 4 1 0 0 0 0\n"
        trace = Mock()
        trace.read_bytes.side_effect = [old, connect, connect, connect + b"5 4 2 0 0 0 0\n"]
        self.clock.monotonic_ns.side_effect = [0, 1, 2, 5_000_002, 5_100_001]
        result = cycle(self.s, trace, mode="--stop-wait")
        self.assertEqual(result["issue_us"], 5100)
        self.assertEqual((result["join_checks"], result["join_seen"]), (2, 1))
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])
        self.s.stop.assert_called_once_with()

    def test_stop_falls_back_only_on_clean_pending_trace(self):
        self.stopping()
        old = b"3 4 7 0 0 0 0\n"
        connect = old + b"4 4 1 0 0 0 0\n"
        trace = Mock()
        trace.read_bytes.side_effect = [old, connect, connect]
        self.clock.monotonic_ns.side_effect = [0, 1, 750_000_001, 750_000_002]
        result = cycle(self.s, trace, mode="--stop-wait")
        self.assertEqual((result["join_checks"], result["join_seen"]), (1, 0))
        self.s.stop.assert_called_once_with()

    def test_wait_stop_rejects_changed_prefix(self):
        self.stopping()
        old = b"3 4 7 0 0 0 0\n"
        connect = old + b"4 4 1 0 0 0 0\n"
        trace = Mock()
        trace.read_bytes.side_effect = [old, connect, connect[1:]]
        with self.assertRaises(ValueError):
            cycle(self.s, trace, mode="--stop-wait")
        self.s.stop.assert_not_called()

    def test_pending_stop_skips_completed_join(self):
        self.stopping()
        trace = Mock()
        old = b"3 4 7 0 0 0 0\n"
        trace.read_bytes.side_effect = [old, old + b"4 4 1 0 0 0 0\n5 4 2 0 0 0 0\n"]
        with self.assertRaises(ValueError):
            cycle(self.s, trace, mode="--stop-pending")
        self.s.stop.assert_not_called()
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_pending_stop_skips_missing_connect(self):
        self.stopping()
        trace = Mock()
        trace.read_bytes.return_value = b"3 4 7 0 0 0 0\n"
        self.clock.monotonic_ns.side_effect = [0, 60_000_000_000]
        with self.assertRaises(ValueError):
            cycle(self.s, trace, mode="--stop-pending")
        self.s.stop.assert_not_called()
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_stop_requires_offline_cleanup(self):
        self.stopping()
        self.s.defaults.return_value = [{"dev": "wlan0"}]
        with self.assertRaises(ValueError):
            cycle(self.s, mode="--stop")
        self.s.stop.assert_called_once_with()
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_stop_checks_link_and_files(self):
        self.stopping()
        shutdown = cycle.__globals__["shutdown"]
        for method, value in [(self.s.ONLINE.exists, True), (self.s.ROUTED.exists, True),
                              (self.s.INDEX.exists, True), (self.path.exists, True),
                              (self.s.addresses, []), (self.s.identity, 5),
                              (self.s.SYS.__truediv__.return_value.read_text, "0x1003")]:
            self.clock.clock_gettime_ns.side_effect = [12_000_000, 53_000_000]
            with self.subTest(method=method), patch.object(method, "return_value", value):
                with self.assertRaises(ValueError):
                    shutdown(self.s, 4)

    def test_stop_rejects_failed_unit_and_residual_dns(self):
        self.stopping()
        shutdown = cycle.__globals__["shutdown"]
        for replies in ([b"failed"], [b"inactive", b"Link 4 (wlan0): 192.0.2.1"]):
            self.s.run.side_effect = replies
            self.clock.clock_gettime_ns.side_effect = [12_000_000, 53_000_000]
            with self.assertRaises(ValueError):
                shutdown(self.s, 4)

    def test_broken_stop_never_restarts(self):
        self.stopping()
        self.s.stop.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            cycle(self.s, mode="--stop")
        self.assertEqual(self.commands, [b"DISCONNECT", b"RECONNECT"])

    def test_stop_refuses_socket_change(self):
        self.stopping()
        self.s.reconnect.side_effect = lambda: setattr(self.path.stat.return_value, "st_ino", 33)
        with self.assertRaises(ValueError):
            cycle(self.s, mode="--stop-ready")
        self.s.stop.assert_not_called()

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
        self.assertEqual(cycle(self.s, trace, mode="--joined"), dict(ok=True, polls=2, elapsed_ms=11,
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
            cycle(self.s, trace, mode="--joined")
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

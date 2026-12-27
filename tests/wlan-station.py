#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise synthetic Shiba station lifecycles without opening a radio or socket."""
import contextlib
import io
import ipaddress
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
CLIENT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "pkgs/shiba-station/station.py"
ENCODER = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "tools/shiba-wifi.py"
station = runpy.run_path(str(ENCODER))["station"]
s = runpy.run_path(str(CLIENT))["main"].__globals__
ip = ipaddress.IPv4Interface
USB = ("usb0", "usb0", ip("192.0.2.10/24"))
WLAN = ("wlan0", "wlan0:shiba", ip("198.51.100.17/24"))
LEASE = dict(interface="wlan0", ip="198.51.100.17", subnet="255.255.255.0", lease="900")
ROUTED = dict(LEASE, router="198.51.100.1", dns="198.51.100.2 203.0.113.2")
TEST = station("synthetic", 'test#"\\é', False)
PENDING = (b"global\ncountry US: DFS-FCC\n\nphy#10 (self-managed)\ncountry US: DFS-FCC\n"
           b"\nphy#1 (self-managed)\ncountry 99: DFS-UNSET\n")
READY = PENDING.replace(b"country 99:", b"country US:")
INPUT = b"-P INPUT ACCEPT\n"
NIXOS = b"-A INPUT -j nixos-fw\n"
DROP = b"-A INPUT -i wlan0 -p tcp -m tcp --dport 22 -j DROP\n"


class Station(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        paths = {"RUN": "private", "CONFIG": "private/profile", "CONTROL": "private/control",
                 "ONLINE": "private/online", "ROUTED": "private/routing",
                 "INDEX": "private/ifindex", "SYS": "net", "NO6": "disable_ipv6",
                 "PHYS": "class", "PCI": "pcieh", "OTHER": "external"}
        # Replace subprocess and socket boundaries even in negative tests.
        self.use(**{name: root / path for name, path in paths.items()},
                 subprocess=SimpleNamespace(SubprocessError=RuntimeError), socket=SimpleNamespace(),
                 run=Mock(side_effect=AssertionError), ctl=Mock(side_effect=OSError),
                 signal=Mock(), time=Mock(), runtime=Mock())
        self.pci = root / "function"
        self.phy = s["PHYS"] / "phy1"
        self.parent = self.phy / "device"
        for d in (s["RUN"], s["SYS"] / "statistics", self.phy, self.pci, s["PCI"]):
            d.mkdir(parents=True)
        (s["PCI"] / "0001:01:00.0").symlink_to(self.pci)
        (self.pci / "vendor").write_text("0x14e4")
        (self.pci / "device").write_text("0x4444")
        (self.pci / "driver").symlink_to(s["PCI"])
        self.parent.symlink_to(self.pci)
        (self.phy / "index").write_text("1\n")
        (s["SYS"] / "phy80211").symlink_to(self.phy)
        (s["SYS"] / "ifindex").write_text("4")
        (s["SYS"] / "flags").write_text("0x1002")
        s["NO6"].write_text("0\n")
        for field in ("rx_bytes", "tx_bytes", "rx_errors", "tx_errors"):
            (s["SYS"] / "statistics" / field).write_text("7")

    def use(self, **mocks):
        ctx = patch.dict(s, mocks)
        ctx.start()
        self.addCleanup(ctx.stop)

    def owned(self):
        s["INDEX"].write_text("4")

    def test_exact_profile(self):
        for mode in (True, False):
            for size in (1, 32):
                for pwd in ("x"*8, "x"*63, 'test#"\\é'):
                    raw = station("x"*size, pwd, mode)
                    self.assertTrue(s["validate"](raw).endswith(raw))
        for bad in (TEST + b"\n", TEST + b"network={}\n", b"foo\n" + TEST,
                    TEST.replace(b"psk=", b"psk=\n"), TEST.replace(b"w=1", b"w=0"),
                    TEST.replace(b"test", b"\xff"), TEST.replace(b"ssid=", b"ssid=00"),
                    TEST.replace(b"WPA-PSK", b"SAE"), TEST.replace(b"test", b"\rtest"),
                    TEST.replace(b"test", b"X"*64)):
            with self.assertRaises((s["Refused"], UnicodeError)):
                s["validate"](bad)

    def test_identity(self):
        self.assertEqual(s["identity"](), 4)
        self.owned()
        s["owned"]()
        (s["SYS"] / "ifindex").write_text("5")
        with self.assertRaises(s["Refused"]):
            s["owned"]()
        (self.pci / "vendor").write_text("0x0000")
        with self.assertRaises(s["Refused"]):
            s["identity"]()

    def test_unparented_dhd(self):
        self.parent.unlink()
        self.use(run=Mock(return_value=b"driver: wl\n"))
        self.assertEqual(s["identity"](), 4)
        s["run"].assert_called_once_with("ethtool", "-i", "wlan0")
        s["run"].return_value = b"driver: other\n"
        with self.assertRaises(s["Refused"]):
            s["identity"]()
        s["run"].return_value = b"driver: wl\n"
        (s["PHYS"] / "phy2").mkdir()
        with self.assertRaises(s["Refused"]):
            s["identity"]()

    def test_addr_filter(self):
        raw = [{"ifname": name, "addr_info": [{"label": label, "family": "inet",
                 "local": str(addr.ip), "prefixlen": addr.network.prefixlen}]}
               for name, label, addr in (USB, WLAN)]
        self.use(run=Mock(return_value=json.dumps(raw).encode()))
        self.assertEqual(s["mine"](), [WLAN[-1]])
        s["run"].assert_called_once_with("ip", "-j", "-4", "addr", "show")

    def test_private_subprocess(self):
        child = Mock()
        self.use(subprocess=child)
        s["spawn"]("wpa_supplicant")
        opts = child.Popen.call_args.kwargs
        self.assertEqual(set(opts["env"]), {"PATH", "LC_ALL"})
        for stream in ("stdin", "stdout", "stderr"):
            self.assertEqual(opts[stream], s["NULL"])

    def test_guard_reuses_and_retains_rules(self):
        tables = {"iptables": DROP + NIXOS, "ip6tables": NIXOS}
        inserts = []

        def run(tool, *args):
            if args == ("-w", "2", "-S", "INPUT"):
                return INPUT + tables[tool]
            self.assertEqual(args, ("-w", "2", "-I", "INPUT", "1", "-i", "wlan0",
                                    "-p", "tcp", "-m", "tcp", "--dport", "22", "-j", "DROP"))
            tables[tool] = DROP + tables[tool]
            inserts.append(tool)

        self.use(run=run, active=lambda: False)
        for _ in range(2):
            s["guard_ssh"](install=True)
            s["guard_ssh"]()
            s["stop"]()
        self.assertEqual(inserts, ["ip6tables"])
        self.assertEqual(list(tables.values()), [DROP + NIXOS] * 2)

    def test_missing_or_shadowed_guard_prevents_link_up(self):
        self.owned()
        self.use(addresses=lambda: [USB], spawn=Mock())
        for family in ("iptables", "ip6tables"):
            for fault in ("missing", "shadowed", "denied", "dropped"):
                with self.subTest(family=family, fault=fault):
                    s["CONFIG"].write_bytes(TEST)

                    def run(tool, *args):
                        self.assertIn(tool, ("iptables", "ip6tables"))
                        if tool != family:
                            return INPUT + DROP + NIXOS
                        if args == ("-w", "2", "-S", "INPUT"):
                            if fault == "missing":
                                return b""
                            return INPUT + NIXOS + (DROP if fault == "shadowed" else b"")
                        self.assertIn(fault, ("denied", "dropped"))
                        self.assertEqual(args[2:5], ("-I", "INPUT", "1"))
                        if fault == "denied":
                            raise s["Refused"]

                    self.use(run=run)
                    with patch.object(os, "environ", {"INVOCATION_ID": "synthetic"}):
                        with self.assertRaises(s["Refused"]):
                            s["serve"]()
                    self.assertFalse(s["CONFIG"].exists())
                    self.assertEqual(s["NO6"].read_text(), "0\n")
                    s["spawn"].assert_not_called()

    def test_lease(self):
        self.owned()
        self.use(run=Mock(), associated=lambda: True, addresses=lambda: [USB],
                 guard_ssh=Mock())
        s["lease"]("bound", LEASE)
        s["guard_ssh"].assert_called_once_with()
        expected = (b"addr replace 198.51.100.17/24 dev wlan0 label wlan0:shiba "
                    b"metric 2048 valid_lft 900 preferred_lft 900\n")
        s["run"].assert_called_once_with("ip", "-batch", "-", data=expected)
        s["lease"]("deconfig", LEASE)
        s["run"].assert_called_with("ip", "-4", "addr", "flush", "dev",
                                    "wlan0", "label", "wlan0:shiba")
        s["run"].reset_mock()
        s["guard_ssh"].side_effect = s["Refused"]
        with self.assertRaises(s["Refused"]):
            s["lease"]("renew", LEASE)
        s["guard_ssh"].side_effect = None
        for override in (dict(interface="usb0"), dict(ip="192.0.2.21"), dict(lease="0"),
                         dict(subnet="0.0.0.0"), dict(ip="198.51.100.255"),
                         dict(ip="198.51.100.17\ndev usb0"), dict(ip="224.0.0.10")):
            with self.assertRaises((s["Refused"], ValueError)):
                s["lease"]("renew", dict(LEASE, **override))
        for entries in ([], [USB, ("wlan0", "wlan0", WLAN[-1])]):
            self.use(addresses=lambda: entries)
            with self.assertRaises(s["Refused"]):
                s["lease"]("bound", LEASE)
        s["run"].assert_not_called()

    def test_renew_lost_guard_removes_only_station_address(self):
        self.owned()
        self.use(run=Mock(), associated=lambda: True, addresses=lambda: [USB, WLAN],
                 guard_ssh=Mock(side_effect=s["Refused"]))
        with self.assertRaises(s["Refused"]):
            s["lease"]("renew", LEASE)
        s["run"].assert_called_once_with("ip", "-4", "addr", "flush", "dev",
                                        "wlan0", "label", "wlan0:shiba")

    def network(self):
        # Model just the commands that can change addresses, routes or the
        # per-link DNS settings. There need not be a USB carrier at boot.
        self.owned()
        s["ONLINE"].touch()
        self.routes = []
        self.link = {"dns": [], "default-route": ["no"]}
        self.local = []
        self.drop = None

        def run(*args, data=b"", **kwargs):
            if args == ("ip", "-j", "-4", "route", "show", "default"):
                return json.dumps(self.routes).encode()
            if args == ("ip", "-4", "addr", "flush", "dev", "wlan0", "label", "wlan0:shiba"):
                self.local.clear()
            elif args == ("ip", "-batch", "-"):
                words = data.decode().split()
                if words[:2] == ["addr", "replace"]:
                    self.assertEqual(words[3:7], ["dev", "wlan0", "label", "wlan0:shiba"])
                    self.local[:] = [("wlan0", "wlan0:shiba", ip(words[2]))]
                else:
                    self.assertEqual(words[2:4], ["default", "via"])
                    self.assertEqual(words[5:8], ["dev", "wlan0", "src"])
                    self.assertEqual(words[9:], ["proto", "dhcp", "metric", "2048"])
                    row = dict(dst="default", gateway=words[4], dev="wlan0",
                               prefsrc=words[8], protocol="dhcp", metric=2048, flags=[])
                    if words[:2] == ["route", "add"]:
                        if self.drop != "route":
                            self.routes.append(row)
                    else:
                        self.assertEqual(words[:2], ["route", "del"])
                        self.routes.remove(row)
            elif args[0] == "resolvectl":
                _, field, dev, *values = args
                self.assertEqual(dev, "wlan0")
                if not values:
                    return ("Link 4 (wlan0):" + "".join(" " + v for v in self.link[field])
                            + "\n").encode()
                if field != self.drop:
                    self.link[field] = [] if values == [""] else values
            else:
                self.fail("unexpected network command")
            return b""

        self.use(associated=lambda: True, addresses=lambda: self.local,
                 run=Mock(side_effect=run), guard_ssh=Mock(), active=lambda: True)

    def cleared(self):
        self.assertEqual(self.routes, [])
        self.assertEqual(self.local, [])
        self.assertEqual(self.link, {"dns": [], "default-route": ["no"]})
        self.assertFalse(s["ROUTED"].exists())

    def test_routed_lifecycle(self):
        self.network()
        s["lease"]("bound", ROUTED)
        self.assertTrue(s["ready"]())
        self.assertEqual(self.link["dns"], ROUTED["dns"].split())
        self.assertEqual(self.routes[0]["gateway"], ROUTED["router"])
        s["run"].reset_mock()
        s["lease"]("renew", ROUTED)
        self.assertTrue(s["ready"]())
        self.assertFalse(any(c.kwargs.get("data", b"").startswith(b"route ")
                             for c in s["run"].call_args_list))
        changed = dict(ROUTED, dns="203.0.113.3", router="198.51.100.11")
        s["lease"]("renew", changed)
        self.assertTrue(s["ready"]())
        self.assertEqual(self.link["dns"], ["203.0.113.3"])
        self.assertEqual(self.routes[0]["gateway"], changed["router"])
        for event in ("nak", "deconfig", "leasefail"):
            s["lease"](event, ROUTED)
            self.cleared()
            self.assertTrue(s["ONLINE"].exists())
            s["lease"]("bound", ROUTED)
        self.use(active=lambda: False)
        s["stop"]()
        self.cleared()
        self.assertFalse(s["ONLINE"].exists())

    def test_routed_readback(self):
        self.network()
        for fault in ("route", "dns", "default-route"):
            with self.subTest(fault=fault):
                self.drop = fault
                with self.assertRaises(s["Refused"]):
                    s["lease"]("bound", ROUTED)
                self.cleared()

    def test_routed_refuses_bad_options(self):
        self.network()
        for bad in (dict(router="198.51.100.1 dev usb0"), dict(router="198.51.100.255"),
                    dict(router=LEASE["ip"]), dict(router="203.0.113.2"),
                    dict(dns="192.0.2.1 #bad"), dict(dns=""), dict(dns="169.254.0.5"),
                    dict(dns="127.0.0.1"), dict(dns="0.0.0.1"), dict(dns="224.0.0.1"),
                    dict(dns="172.16.88.1"), dict(ip="172.16.88.8", router="172.16.88.7"),
                    dict(lease="4294967296")):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, s["Refused"])):
                    s["lease"]("bound", dict(ROUTED, **bad))
                self.cleared()
        s["lease"]("bound", ROUTED)
        with self.assertRaises(s["Refused"]):
            s["lease"]("renew", dict(ROUTED, dns=""))
        self.cleared()

    def test_routed_preserves_foreign_network(self):
        self.network()
        other = {"dev": "other", "dst": "default"}
        self.routes.append(other)
        with self.assertRaises(s["Refused"]):
            s["lease"]("bound", ROUTED)
        self.assertEqual(self.routes, [other])
        self.routes.clear()
        self.link["dns"] = ["203.0.113.99"]
        with self.assertRaises(s["Refused"]):
            s["lease"]("bound", ROUTED)
        self.assertEqual(self.link["dns"], ["203.0.113.99"])
        self.link["dns"] = []
        s["lease"]("bound", ROUTED)
        self.routes.append(other)
        self.link["dns"] = ["203.0.113.99"]
        self.assertFalse(s["status"]()["ipv4"])
        s["clear_lease"]()
        self.assertEqual(self.routes, [other])
        self.assertEqual(self.link["dns"], ["203.0.113.99"])

    def test_online_launch_and_reconnect(self):
        self.network()
        s["ONLINE"].unlink()
        s["INDEX"].unlink()
        network_run = s["run"]
        state = {"active": False, "associated": False}

        def run(*args, **kwargs):
            if args[0] == "systemd-run":
                self.assertEqual(args[-2:], (s["SELF"], "_serve"))
                self.assertNotIn("RuntimeMaxSec", " ".join(args))
                self.assertTrue(s["ONLINE"].exists())
                self.assertTrue(s["CONFIG"].read_bytes().endswith(TEST))
                state.update(active=True, associated=True)
                s["lease"]("bound", ROUTED)
            elif args[:2] == ("systemctl", "stop"):
                state["active"] = False
            else:
                return network_run(*args, **kwargs)

        def ctl(command):
            self.assertTrue(s["ONLINE"].exists())
            state["associated"] = command == b"RECONNECT"
            s["lease"]("bound" if state["associated"] else "deconfig", ROUTED)
            return b"OK"

        self.use(active=lambda: state["active"], associated=lambda: state["associated"],
                 ctl=ctl, run=run)
        s["time"].monotonic.side_effect = range(200)
        out = s["execute"]("online", io.BytesIO(TEST))
        self.assertTrue(out["active"] and out["associated"] and out["ipv4"])
        self.assertNotIn(ROUTED["router"], json.dumps(out))
        self.assertFalse(s["CONFIG"].exists())
        self.assertEqual(s["execute"]("reconnect", None), out)
        self.link["default-route"] = ["no"]
        self.assertFalse(s["ready"]())
        s["stop"]()
        self.cleared()

    def test_boot_waits_for_profile_consumption_without_ap_or_usb(self):
        running = False

        def run(*args, **kwargs):
            nonlocal running
            self.assertEqual(args[0], "systemd-run")
            self.assertNotIn("RuntimeMaxSec", " ".join(args))
            self.assertTrue(s["CONFIG"].read_bytes().endswith(TEST))
            running = True

        def consume(_):
            s["CONFIG"].unlink()

        self.use(active=lambda: running, run=run, addresses=Mock(side_effect=AssertionError),
                 associated=Mock(side_effect=AssertionError))
        s["time"].monotonic.side_effect = range(200)
        s["time"].sleep.side_effect = consume
        with patch.object(Path, "is_socket", return_value=True):
            self.assertIsNone(s["execute"]("_boot", io.BytesIO(TEST)))
        self.assertTrue(s["ONLINE"].exists())
        self.assertFalse(s["CONFIG"].exists())
        s["time"].sleep.assert_called_once_with(1)

    def test_boot_timeout_clears_profile_and_state(self):
        state = [False]

        def run(*args, **kwargs):
            if args[0] == "systemd-run":
                state[0] = True
                s["CONFIG"].unlink()
            else:
                self.assertEqual(args[:2], ("systemctl", "stop"))
                state[0] = False

        self.use(active=lambda: state[0], run=run)
        s["time"].monotonic.side_effect = [0, 1, 61]
        with self.assertRaises(s["Refused"]):
            s["execute"]("_boot", io.BytesIO(TEST))
        self.assertFalse(any(s[k].exists() for k in ("CONFIG", "ONLINE", "INDEX", "ROUTED")))
        self.assertFalse(state[0])

    def test_service_start(self):
        state = [False]

        def run(*args, **kwargs):
            if args[0] == "systemd-run":
                self.assertIn("--property=RuntimeMaxSec=30min", args)
                self.assertTrue(s["CONFIG"].read_bytes().endswith(TEST))
                self.assertIn("--property=StandardOutput=null", args)
                self.assertIn("--property=StandardError=null", args)
                self.assertIn("--property=LimitCORE=0", args)
                self.assertNotIn("test", " ".join(args[1:-2]))
                self.assertEqual(args[-2:], (s["SELF"], "_serve"))
                state[0] = True
            elif args[1] == "stop":
                self.assertEqual(args[2], s["UNIT"])
                state[0] = False
            else:
                self.assertEqual(args[1], "show")
                return b"active" if state[0] else b"inactive"

        self.use(run=run, addresses=lambda: [USB, WLAN] if state[0] else [USB],
                 associated=lambda: True)
        s["time"].monotonic.return_value = 0
        out = s["execute"]("launch", io.BytesIO(TEST))
        self.assertTrue(out["active"] and out["associated"] and out["ipv4"])
        self.assertFalse(s["CONFIG"].exists())
        with self.assertRaises(s["Refused"]):
            s["execute"]("launch", io.BytesIO(TEST))
        # An expired unit leaves its ownership marker for an explicit stop.
        state[0] = False
        with self.assertRaises(s["Refused"]):
            s["launch"](TEST)
        s["stop"]()
        s["launch"](TEST)
        for _ in range(2):
            self.assertFalse(s["execute"]("stop", None)["active"])
            self.assertFalse(s["INDEX"].exists())
        self.use(wait_for=Mock(side_effect=s["Refused"]))
        with self.assertRaises(s["Refused"]):
            s["launch"](TEST)
        self.assertFalse(state[0] or s["CONFIG"].exists() or s["INDEX"].exists())

    def test_busy_radio_untouched(self):
        self.owned()
        self.use(addresses=lambda: [USB])
        (s["SYS"] / "flags").write_text("0x1003")
        with patch.object(os, "environ", {"INVOCATION_ID": "synthetic"}):
            with self.assertRaises(s["Refused"]):
                s["serve"]()
        s["run"].assert_not_called()
        self.assertEqual(s["NO6"].read_text(), "0\n")

    def test_regulatory_domain(self):
        self.assertTrue(s["us_domain"](READY, b"1"))
        self.assertTrue(s["us_domain"](READY, b"10"))
        for invalid in (PENDING, READY.replace(b"phy#1 (self-managed)", b"phy#1"),
                        READY + b"phy#1 (self-managed)\ncountry CA: DFS-FCC\n",
                        READY.replace(b"US: DFS-UNSET", b"US: DFS-invalid"),
                        b"phy#1 (self-managed)\n", b"global\ncountry US: DFS-FCC\n",
                        b"phy#1 (self-managed)\nphy#2 (self-managed)\ncountry US: DFS-FCC\n"):
            self.assertFalse(s["us_domain"](invalid, b"1"))

    def test_regulatory_radio_change(self):
        self.owned()
        s["time"].monotonic.side_effect = [0, 0]

        def change(*args, **kwargs):
            (self.phy / "index").write_text("10\n")
            return READY

        self.use(run=change)
        with self.assertRaises(s["Refused"]):
            s["wait_us_domain"]()

    def test_regulatory_timeout_prevents_scan(self):
        self.owned()
        s["CONFIG"].write_bytes(TEST)
        s["time"].monotonic.side_effect = [0, 0, 1, 5]
        replies = {("iw", "dev", "wlan0", "info"): b"type managed\n",
                   ("iw", "reg", "get"): PENDING}
        self.use(addresses=lambda: [USB], spawn=Mock(), guard_ssh=Mock(),
                 run=Mock(side_effect=lambda *args, **kwargs: replies.get(args, b"")))
        with patch.object(os, "environ", {"INVOCATION_ID": "synthetic"}):
            with self.assertRaises(s["Refused"]):
                s["serve"]()
        s["spawn"].assert_not_called()
        self.assertEqual(s["run"].call_args.args[-2:], ("wlan0", "down"))
        self.assertEqual(s["NO6"].read_text(), "0\n")
        self.assertFalse(s["CONFIG"].exists())

    def test_radio_reacquisition(self):
        self.reacquire(False)

    def test_routed_reacquisition(self):
        s["ONLINE"].touch()
        self.reacquire(True)

    def reacquire(self, online):
        self.owned()
        s["CONFIG"].write_bytes(TEST)
        events = iter((True, False, True))
        clients = [Mock(), Mock(), Mock()]
        for client in clients:
            client.poll.return_value = None

        radios = iter((PENDING, READY))
        checked = []

        def run(*args, **kwargs):
            if args[-2:] == ("wlan0", "up"):
                s["guard_ssh"].assert_called_once_with(install=True)
            if args[:1] == ("iw",):
                if args == ("iw", "dev", "wlan0", "info"):
                    return b"  type managed\n"
                self.assertEqual(args, ("iw", "reg", "get"))
                self.assertEqual(kwargs, {"timeout": 2})
                self.assertFalse(s["spawn"].called)
                checked.append(next(radios))
                return checked[-1]
            return b""

        def sleep(_):
            if s["spawn"].call_count == 3:
                s["signal"].signal.call_args.args[1]()

        s["time"].sleep.side_effect = sleep
        s["time"].monotonic.side_effect = [0, 0, 0.25]
        self.use(addresses=lambda: [USB], associated=lambda: next(events), guard_ssh=Mock(),
                 run=Mock(side_effect=run), spawn=Mock(side_effect=clients))
        with patch.object(os, "environ", {"INVOCATION_ID": "synthetic"}):
            s["serve"]()
        self.assertEqual(checked, [PENDING, READY])
        self.assertEqual(s["guard_ssh"].call_count, 3)
        self.assertFalse(s["CONFIG"].exists())
        self.assertEqual(s["NO6"].read_text(), "0\n")
        self.assertEqual(s["run"].call_args.args[-2:], ("wlan0", "down"))
        self.assertIn("-Dnl80211", s["spawn"].call_args_list[0].args)
        dhcp1, dhcp2 = s["spawn"].call_args_list[1:]
        self.assertEqual(dhcp1, dhcp2)
        self.assertEqual(dhcp1.args[:2], ("busybox", "udhcpc"))
        self.assertNotIn("-S", dhcp1.args)
        self.assertEqual("router" in dhcp1.args, online)
        self.assertEqual("dns" in dhcp1.args, online)
        for client in clients:
            client.terminate.assert_called_once_with()

    def test_failed_start_rolls_back(self):
        self.owned()
        s["CONFIG"].write_bytes(TEST)
        self.use(addresses=lambda: [USB], run=Mock(return_value=b"type monitor\n"),
                 guard_ssh=Mock())
        with patch.object(os, "environ", {"INVOCATION_ID": "synthetic"}):
            with self.assertRaises(s["Refused"]):
                s["serve"]()
        self.assertEqual(s["run"].call_args.args[-2:], ("wlan0", "down"))
        self.assertEqual(s["NO6"].read_text(), "0\n")
        self.assertFalse(s["CONFIG"].exists())

    def test_reconnect(self):
        self.owned()
        self.use(active=lambda: True, ctl=Mock(return_value=b"OK\n"), guard_ssh=Mock(),
                 associated=Mock(side_effect=[True, False, True]),
                 mine=Mock(side_effect=[[WLAN[-1]], [], [WLAN[-1]]]))
        s["time"].monotonic.return_value = 1
        s["reconnect"]()
        s["guard_ssh"].assert_called_once_with(install=True)
        self.assertEqual([c.args[0] for c in s["ctl"].call_args_list],
                         [b"DISCONNECT", b"RECONNECT"])

    def test_guard_failure_prevents_reconnect(self):
        self.owned()
        self.use(active=lambda: True, ctl=Mock(return_value=b"OK\n"),
                 guard_ssh=Mock(side_effect=s["Refused"]),
                 associated=Mock(side_effect=[True, False]),
                 mine=Mock(side_effect=[[WLAN[-1]], []]))
        s["time"].monotonic.return_value = 1
        with self.assertRaises(s["Refused"]):
            s["reconnect"]()
        s["ctl"].assert_called_once_with(b"DISCONNECT")

    def test_sanitized_traffic(self):
        self.owned()
        result = {"end": {"sum_received": {"bytes": 2000, "bits_per_second": 4000.9}},
                  "start": {"connected": ["private"]}}
        self.use(active=lambda: True, mine=lambda: [WLAN[-1]], associated=lambda: True,
                 run=Mock(return_value=json.dumps(result).encode()))
        for peer in (b"192.0.2.11", b"198.51.100.17", b"198.51.100.255", b"other"):
            with self.assertRaises((s["Refused"], ValueError)):
                s["traffic"](peer)
        s["run"].assert_not_called()
        report = s["traffic"](b"198.51.100.7\n")
        self.assertEqual(report, dict(tx_bytes=2000, rx_bytes=2000,
                                      tx_bits_per_second=4000, rx_bits_per_second=4000))
        for rev, call in enumerate(s["run"].call_args_list):
            self.assertIn("198.51.100.17%wlan0", call.args)
            self.assertIn("-4", call.args)
            self.assertEqual("-R" in call.args, bool(rev))

    def test_rejection(self):
        self.use(main=Mock(side_effect=ValueError(TEST)))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(s["entrypoint"](), 1)
        self.assertEqual(json.loads(out.getvalue()), {"ok": False})
        self.assertEqual(err.getvalue(), "")
        with self.assertRaises(s["Refused"]):
            s["execute"]("launch", io.BytesIO(b"x"*512))


if __name__ == "__main__":
    unittest.main(argv=[__file__])

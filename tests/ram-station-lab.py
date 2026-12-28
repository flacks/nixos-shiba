#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A disposable isolated station must not accept a production supplicant file."""

import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from unittest.mock import patch


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Expected refusal")


def fields(data):
    return dict(line.strip().split(b"=", 1) for line in data.splitlines() if b"=" in line)


os.umask(0o077)
tools = Path(__file__).resolve().parents[1] / "tools"
lab = runpy.run_path(str(tools / "shiba_ram_lab.py"))
radio = lab["radio"]
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp).resolve()
    key, other, ap = root / "session", root / "other", root / "ap.conf"
    for path in (key, other):
        lab["create"](path)
        reject(lab["create"], path)
    lab["access_point"](key, ap)
    reject(lab["access_point"], key, ap)
    assert (key.stat().st_mode & 0o777) == (ap.stat().st_mode & 0o777) == 0o400
    conf = lab["client"](key)
    client, access = fields(conf), fields(ap.read_bytes())
    assert client[b"psk"] == access[b"wpa_psk"] != fields(lab["client"](other))[b"psk"]
    assert len(client[b"psk"]) == 64
    assert client[b"ssid"] == b'"' + access[b"ssid"] + b'"'
    assert client[b"freq_list"] == client[b"scan_freq"] == b"2437"
    assert access[b"channel"] == b"6" and access[b"ap_isolate"] == b"1"
    assert client[b"proto"] == b"RSN" and access[b"wpa"] == b"2"
    assert client[b"group"] == client[b"pairwise"] == access[b"rsn_pairwise"] == b"CCMP"
    # The faster AP changes neither the disposable pair nor the station.
    cli = [sys.executable, "-IB", tools / "shiba_ram_lab.py"]
    assert access[b"hw_mode"] == b"g" and access[b"max_num_sta"] == b"1"
    assert not set(access).intersection({b"wmm_enabled", b"ieee80211n", b"ieee80211ax",
                                         b"ht_capab", b"he_oper_chwidth"})
    ht = b"wmm_enabled=1\nieee80211n=1\n"
    he = b"ieee80211ax=1\nhe_oper_chwidth=0\n"
    for name, flags, expected in (("he", [], ht + he), ("ht", ["--no-he"], ht)):
        target = root / (name + ".conf")
        cmd = [*cli, key, "--ap-config", target, "--ht20", *flags]
        result = subprocess.run(cmd, capture_output=True, check=True)
        assert not result.stdout and not result.stderr
        assert target.stat().st_mode & 0o777 == 0o400
        assert target.read_bytes() == ap.read_bytes() + expected
        assert lab["client"](key) == conf
        reject(lab["client"], target)
    unused = root / "unused"
    for args in ([unused, "--ht20"], [key, "--ap-config", unused, "--no-he"]):
        assert subprocess.run([*cli, *args], capture_output=True).returncode == 2
        assert not unused.exists()
    reject(lab["client"], ap)
    link = root / "link"
    link.symlink_to(key)
    reject(lab["client"], link)
    key.chmod(0o600)
    reject(lab["client"], key)
    key.chmod(0o400)
    (root / ".git").mkdir()
    reject(lab["client"], key)
    (root / ".git").rmdir()
    entries = radio["station_files"](Path(sys.argv[1]), key)
    assert entries["/station.conf"] == (0o400, conf)
    assert {path for path in entries if path.startswith("/bin/")} == {
        "/bin/iw", "/bin/ip", "/bin/wpa_supplicant"}
    assert all(entries[d] == (0o700, None) for d in ("/tmp", "/run", "/proc", "/bin"))


# Exercise the limits without binding a host socket. Resends get an echo but
# only distinct, full-sized requests from the one station count as evidence.
serve = runpy.run_path(str(tools / "shiba-ram-echo.py"))["serve"]


def check_echo(repeat, excess):
    count = 64 if repeat else 16
    peer = ("192.0.2.2", 1234)
    messages = [(bytes([i]) * 1024, peer) for i in range(count)]
    queue = [(b"short", peer), (bytes(1025), peer), (bytes(1024), ("192.0.2.1", 1234))]
    queue.extend(messages + [messages[-1]])
    if excess:
        queue.append((bytes([count]) * 1024, peer))
    with patch.dict(serve.__globals__, check_ap=lambda dev: None), patch("socket.socket") as factory:
        sock = factory.return_value.__enter__.return_value
        sock.recvfrom.side_effect = lambda size: queue.pop(0)
        times = []
        def record(cycle, timestamp):
            times.append((cycle, timestamp))

        with patch("time.monotonic_ns", side_effect=range(1, 9)):
            result = serve("lab", lambda: None, lambda: not queue, repeat=repeat,
                           on_batch=record if repeat else None)
        assert times == ([(i, i) for i in range(1, 9)] if repeat else [])
        sock.bind.assert_called_once_with(("192.0.2.1", 45454))
        assert result == count
        assert [call.args for call in sock.sendto.call_args_list] == messages + [messages[-1]]


for repeat in (False, True):
    check_echo(repeat, False)
    reject(check_echo, repeat, True)
for options in ({}, {"repeat": True, "compare": True}, {"compare": True}):
    try:
        serve("lab", None, None, on_batch=lambda *a: None, **options)
    except ValueError:
        continue
    raise AssertionError("Timing accepted outside repeated UDP test")
print("Verified isolated test pair, HT20/HE20 configs, private files, archive and both echo limits.")

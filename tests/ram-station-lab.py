#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""A disposable isolated station must not accept a production supplicant file."""

import os
from pathlib import Path
import runpy
import sys
import tempfile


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
print("Verified isolated test pair, private file checks and station archive selection.")

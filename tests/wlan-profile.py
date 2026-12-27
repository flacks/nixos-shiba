#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Use synthetic network inputs only. The optional test needs systemd-creds."""
import os
from pathlib import Path
import pty
import runpy
import select
import stat
import subprocess
import sys
import tempfile
import time

tool = Path(__file__).resolve().parents[1] / "tools/shiba-wifi.py"
api = runpy.run_path(str(tool))
station = api["station"]
name = 'test#"{}'
secret = 'example $ pass#'
for wpa3 in (False, True):
    text = station(name, secret, wpa3).decode()
    assert "ssid=" + name.encode().hex() in text and name not in text
    assert text.count("network={") == 1 and ('psk="' + secret + '"') in text
    assert ("key_mgmt=SAE" in text) == wpa3 and ("ieee80211w=2" in text) == wpa3
for network, password in [("", secret), ("a"*33, secret), ("a\x00", secret),
                          (name, "short"), (name, "p"*64), (name, "abcdefgh\n}")]:
    try:
        station(network, password, False)
    except ValueError as e:
        assert secret not in str(e) and name not in str(e)
    else:
        raise AssertionError("Invalid input accepted")


def enroll(home, repeated):
    pid, fd = pty.fork()
    if not pid:
        os.environ["HOME"] = str(home)
        os.execl(sys.executable, sys.executable, "-B", str(tool), "save")
    transcript = b""
    try:
        for field in (name, secret, repeated):
            while not transcript.endswith(b"(hidden) "):
                assert select.select([fd], [], [], 5)[0]
                transcript += os.read(fd, 4096)
            os.write(fd, field.encode() + b"\n")
            transcript += b"|"
        end = time.monotonic() + 35
        while time.monotonic() < end:
            if select.select([fd], [], [], 1)[0]:
                try:
                    part = os.read(fd, 4096)
                except OSError:
                    break
                if not part:
                    break
                transcript += part
        else:
            raise TimeoutError("Timed out waiting for terminal")
    finally:
        os.close(fd)
        status = os.waitpid(pid, 0)[1]
    assert all(value.encode() not in transcript for value in (name, secret, repeated))
    return status


with tempfile.TemporaryDirectory() as work:
    home = Path(work)
    root = home / ".local/share/pixel8-shiba-usb"
    root.mkdir(mode=0o700, parents=True)
    path = api["profile"](home, True)
    env = dict(os.environ, HOME=work)
    result = subprocess.run([sys.executable, "-B", str(tool), "save"], env=env,
                            input=b"invalid", capture_output=True)
    assert result.returncode and not path.exists()
    assert enroll(home, secret + "!") and not path.exists()
    path.symlink_to(home)
    result = subprocess.run([sys.executable, "-B", str(tool), "forget"], env=env, capture_output=True)
    assert result.returncode and path.is_symlink()
    path.unlink()
    if sys.argv[1:] == ["--systemd"]:
        assert not enroll(home, secret)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        cipher = path.read_bytes()
        assert secret.encode() not in cipher and name.encode() not in cipher
        assert api["credential"]("decrypt", cipher) == station(name, secret, False)
        try:
            api["save"](path, b"different test input")
        except FileExistsError:
            pass
        else:
            raise AssertionError("Replaced an existing profile")
        assert path.read_bytes() == cipher
        for command in ("status", "forget"):
            out = subprocess.check_output([sys.executable, "-B", str(tool), command], env=env)
            assert secret.encode() not in out and name.encode() not in out
        assert b"workstation copy" in out and b"provisioned profile" in out
        assert not list(path.parent.iterdir())
print("Private Wi-Fi profile tests passed.")

# SPDX-License-Identifier: GPL-2.0-only
"""Own the optional Wi-Fi installation on an existing encrypted Shiba root."""

import fcntl
import hashlib
import os
from pathlib import Path
import resource
import runpy
import stat
import subprocess
import sys
import tempfile


BASE = Path(__file__).resolve().parents[1]
REGDB = Path("@regdb@")
CLIENT = BASE / "bin/shiba-station"
STATE = Path("/var/lib/shiba-wifi")
FILES = ("kernel", "firmware", "station.cred")
UNIT = "shiba-wifi-boot.service"
UNITS = Path("/usr/local/lib/systemd/system")
GC = Path("/nix/var/nix/gcroots/shiba-wifi-boot")
NAME = "shiba-wifi-station"
ENV = {"PATH": "/run/current-system/sw/bin", "LC_ALL": "C"}
NOTES = Path("/sys/kernel/notes")


def require(test):
    if not test:
        raise ValueError


def digest(data):
    return hashlib.sha256(data).hexdigest().encode()


def run(*argv, data=b"", timeout=25):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=ENV, check=True,
                          timeout=timeout).stdout


def crypt(operation, data):
    # No battery-backed real-time clock is available on this kernel.
    opts = ("--with-key=host", "--timestamp=@1") if operation == "encrypt" else ("--refuse-null",)
    return run("systemd-creds", operation, "--name=" + NAME, "--no-ask-password",
               *opts, "-", "-", data=data)


def links():
    unit = UNITS / UNIT
    return {GC: BASE, unit: BASE / "lib/systemd/system" / UNIT,
            UNITS / "multi-user.target.wants" / UNIT: unit}


def validate_frames(data, layout):
    # Check the same fixed-length frames as the USB activation script.
    pos = 0
    for size in layout.values():
        end = pos + 64 + size
        require(end <= len(data) and data[pos:pos+64] == digest(data[pos+64:end]))
        pos = end
    for name in ("regulatory.db", "regulatory.db.p7s"):
        require(data[pos:pos+64] == digest((REGDB / "lib/firmware" / name).read_bytes()))
        pos += 64
    require(pos == len(data))


def check_empty():
    require(not any(os.path.lexists(p) for p in [STATE, *links()]))
    require(str(UNITS) in run("systemctl", "show", "--value", "-p", "UnitPath").decode().split())
    require((BASE / "lib/systemd/system" / UNIT).is_file())
    require((REGDB / "lib/firmware/regulatory.db").is_file())
    require(GC.parent.is_dir())


def provision(frames, profile, kernel):
    check_empty()
    sealed = crypt("encrypt", profile)
    require(sealed and profile not in sealed and crypt("decrypt", sealed) == profile)
    published = []
    created = False
    try:
        with tempfile.TemporaryDirectory(dir=STATE.parent, prefix=".shiba-wifi-") as tmp:
            for name, data in zip(FILES, (kernel, frames, sealed), strict=True):
                path = Path(tmp) / name
                with path.open("xb") as stream:
                    os.fchmod(stream.fileno(), 0o400)
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                require(path.read_bytes() == data)
            os.rename(tmp, STATE)
            created = True
        for path, target in links().items():
            # Standard public unit directories may be absent on NixOS.
            mask = os.umask(0o022)
            try:
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            finally:
                os.umask(mask)
            path.symlink_to(target)
            published.append(path)
        run("systemctl", "daemon-reload")
        require(run("systemctl", "show", "-p", "LoadState", "--value", UNIT).strip() == b"loaded")
    except BaseException:
        for path in reversed(published):
            path.unlink()
        if created:
            for name in FILES:
                (STATE / name).unlink(missing_ok=True)
            STATE.rmdir()
        raise


def check_installed(wifi):
    for path, target in links().items():
        require(path.readlink() == target)
    wifi["private"](STATE, 0o700, True)
    require(set(os.listdir(STATE)) == set(FILES))
    for name in FILES:
        wifi["private"](STATE / name, 0o400)


def unprovision():
    require(run("systemctl", "show", "-p", "ActiveState", "--value",
                "shiba-station.service").strip() in (b"inactive", b"failed"))
    for path in reversed(links()):
        path.unlink()
    for name in FILES:
        (STATE / name).unlink()
    STATE.rmdir()
    run("systemctl", "daemon-reload")


def operate(action, wifi, station):
    require(STATE.parent.stat().st_dev == Path("/").stat().st_dev ==
            Path("/dev/mapper/mobile-root").stat().st_rdev)
    notes = NOTES.read_bytes()
    require(len(notes) == 84)
    if action == "check":
        check_empty()
        return
    if action == "unprovision":
        check_installed(wifi)
        unprovision()
        return
    layout = wifi["layout"]()
    size = sum(layout.values()) + 64 * (len(layout) + 2)
    if action == "provision":
        require(not sys.stdin.isatty())
        stream = sys.stdin.buffer
        frames = stream.read(size)
        validate_frames(frames, layout)
        profile = stream.read(512)
        require(0 < len(profile) < 512)
        station["validate"](profile)
        provision(frames, profile, digest(notes))
        return

    require(action == "start" and os.environ.get("INVOCATION_ID"))
    check_installed(wifi)
    require((STATE / "kernel").read_bytes() == digest(notes))
    frames = (STATE / "firmware").read_bytes()
    validate_frames(frames, layout)
    profile = crypt("decrypt", (STATE / "station.cred").read_bytes())
    station["validate"](profile)
    script = "set -eu\n" + wifi["RADIO_GUARD"] + wifi["activation_script"](REGDB, CLIENT)
    run("bash", "-c", script, data=frames, timeout=65)
    run(CLIENT, "_boot", data=profile, timeout=85)


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    require(len(sys.argv) == 2)
    station = runpy.run_path(str(CLIENT))
    station["runtime"]()
    wifi = runpy.run_path(str(BASE / "libexec/shiba-wifi.py"))
    with (station["RUN"] / "provision.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        operate(sys.argv[1], wifi, station)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)

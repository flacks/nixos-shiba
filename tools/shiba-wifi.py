#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Manage one private workstation profile for Shiba Wi-Fi tests."""
import argparse
import getpass
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
import tempfile
import warnings


NAME = "shiba-wifi-test"
SAVED = "station.cred"


def station(ssid, password, wpa3):
    name = ssid.encode("utf-8")
    secret = password.encode("utf-8")
    if not 1 <= len(name) <= 32 or b"\x00" in name:
        raise ValueError("Use a network name of 1 to 32 bytes.")
    if not 8 <= len(secret) <= 63 or any(c < 32 or c == 127 for c in secret):
        raise ValueError("Use a Personal passphrase of 8 to 63 bytes without control characters.")
    # The quoted PSK field in wpa_supplicant.conf is a literal. An SSID
    # uses the hex representation so punctuation has no special meaning.
    mode = "key_mgmt=SAE\n    ieee80211w=2" if wpa3 else "key_mgmt=WPA-PSK\n    ieee80211w=1"
    return (f"update_config=0\nnetwork={{\n    ssid={name.hex()}\n    proto=RSN\n"
            f'    {mode}\n    psk="{password}"\n}}\n').encode("utf-8")


def credential(action, data):
    result = subprocess.run(
        ["systemd-creds", action, "--user", "--name=" + NAME, "--no-ask-password", "-", "-"],
        input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=25)
    if result.returncode or not result.stdout:
        raise ValueError("The workstation could not process the user credential.")
    return result.stdout


def private(path, mode, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or stat.S_IMODE(info.st_mode) != mode or
            info.st_uid != os.geteuid() or (not directory and info.st_nlink != 1)):
        raise ValueError("Unexpected owner, type or mode in private Wi-Fi storage.")


def profile(home, create=False):
    root = home / ".local/share/pixel8-shiba-usb"
    private(root, 0o700, True)
    directory = root / "wifi-test-1"
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    private(directory, 0o700, True)
    return directory / SAVED


def save(path, data):
    encrypted = credential("encrypt", data)
    if data in encrypted or credential("decrypt", encrypted) != data:
        raise ValueError("Credential verification failed.")
    with tempfile.NamedTemporaryFile(dir=path.parent) as out:
        out.write(encrypted)
        out.flush()
        os.fsync(out.fileno())
        # Never overwrite an existing profile, even on concurrent enrollment.
        os.link(out.name, path)


def enroll(wpa3):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("Run this command in a private interactive terminal.")
    path = profile(Path.home(), create=True)
    if os.path.lexists(path):
        raise ValueError("A profile already exists. To replace it run shiba-wifi forget first.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        ssid = getpass.getpass("Wi-Fi network name (hidden) ")
        password = getpass.getpass("Wi-Fi passphrase (hidden) ")
        data = station(ssid, password, wpa3)
        if getpass.getpass("Repeat passphrase (hidden) ") != password:
            raise ValueError("Passphrases did not match.")
    save(path, data)
    print("Encrypted test profile saved and verified on this workstation.")


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("save", help="save one WPA2 Personal profile for testing")
    add.add_argument("--wpa3", action="store_true", help="require WPA3 Personal instead")
    commands.add_parser("status", help="check for the saved file without decrypting it")
    commands.add_parser("forget", help="remove the saved copy on this workstation")
    args = parser.parse_args()
    if args.action == "save":
        enroll(args.wpa3)
        return
    try:
        path = profile(Path.home())
        private(path, 0o600)
    except FileNotFoundError:
        print("No saved Wi-Fi test profile.")
        return
    if args.action == "forget":
        path.unlink()
        print("Removed the workstation copy. Reboot the Pixel to clear any active session.")
    else:
        print("A private Wi-Fi test profile is present.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        sys.exit("Wi-Fi input cancelled.")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        sys.exit("Could not process the private Wi-Fi profile.")
    except ValueError as error:
        sys.exit(str(error))

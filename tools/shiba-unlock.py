#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Open Shiba's interactive LUKS prompt over a UART-verified USB SSH connection."""

import argparse
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import tempfile

uart = runpy.run_path(str(Path(__file__).resolve().with_name("shiba-handheld-uart.py")))
HOST = "172.16.88.2"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", dest="capture", type=Path, help="verify this boot's private UART capture")
    action.add_argument("--enroll-keymint", action="store_true",
                        help="add development slot 1 and token 0 on the verified USB image")
    action.add_argument("--forget", action="store_true", help="remove the temporary public host key")
    parser.add_argument("--trial", choices=uart["TRIALS"], default="usb-reconnect-2")
    parser.add_argument("--installed-known-hosts", type=Path,
                        default=os.environ.get("SHIBA_KNOWN_HOSTS"))
    args = parser.parse_args()
    path = os.environ.get("XDG_RUNTIME_DIR", "")
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", path):
        parser.error("a private XDG_RUNTIME_DIR is required")
    directory = Path(path)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        parser.error("expected a private runtime directory owned by the current user")
    pin = directory / "shiba-stage1.known_hosts"
    if args.forget or args.capture:
        pin.unlink(missing_ok=True)
        if args.forget:
            return
        if not args.installed_known_hosts:
            parser.error("set SHIBA_KNOWN_HOSTS to the independently pinned installed host entry")
        scan = subprocess.run(["ssh-keyscan", "-T", "3", "-t", "ed25519", HOST],
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=8)
        if scan.returncode:
            parser.error("no early SSH key on the USB link")
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            candidate = Path(tmp) / "candidate"
            candidate.write_bytes(b"".join(line for line in scan.stdout.splitlines(True)
                                           if not line.startswith(b"#")))
            args.locked_known_hosts = candidate
            args.boot_record = None
            uart["check"](args)
            candidate.replace(pin)
        print("Stage 1 SSH key matches UART. Run shiba-unlock in your own terminal.")
        return

    if not pin.exists():
        parser.error("no verified stage 1 key. Prepare it from this boot's UART capture first")
    uart["known"](pin)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("run in an interactive terminal without pipes or redirection")
    # Hand the terminal directly to OpenSSH. Only the phone prompts for LUKS.
    command = (["/bin/sh", "/etc/boot/shiba-keymint-root.sh", "enroll"] if args.enroll_keymint else
               ["/bin/mobile-luks-unlock", "mobile-root"])
    os.execvp("ssh", ["ssh", "-F", "/dev/null", "-t", "-e", "none", "-b", "172.16.88.1",
                      "-i", str(Path.home() / ".ssh/id_ed25519"), "-o", "IdentitiesOnly=yes",
                      "-o", "PreferredAuthentications=publickey", "-o", "ConnectTimeout=5",
                      "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlgorithms=ssh-ed25519",
                      "-o", "GlobalKnownHostsFile=/dev/null", "-o", f"UserKnownHostsFile={pin}",
                      f"root@{HOST}", *command])


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"shiba-unlock failed ({error})")

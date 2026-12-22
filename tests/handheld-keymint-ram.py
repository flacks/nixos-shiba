#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual test transaction with private files and fake providers."""
from pathlib import Path
import os
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[1]
script = repo / "tools/shiba-keymint-ram.sh"
subprocess.run(["sh", "-n", script], check=True)
src = script.read_text()
transaction = src[src.index("close_volume() {"):src.index("main() {")]
assert 'luksFormat' not in transaction
assert '--key-file "$rc_work/recovery" "$rc_backing"' in src
assert '/dev/' not in transaction.replace('2>/dev/null', '')

fixture = r'''
set -eu
rc_work="$PWD"
rc_mapper="$PWD/mapper"
rc_name=shiba-km-ram
rc_loop=/model/loop
locked() { test "$fault" != unlocked; }
ramcrypto_loop_ok() { test "$fault" != backing; }
ramcrypto_map_absent() { test ! -e mapped; }
ramcrypto_map_ok() { test "$fault" != slave && test -f mapped; }
timeout() {
    test "$2" = cryptsetup
    case "$3" in
        close) test -f mapped; rm mapped ;;
        open)
            test "$*" = "12 cryptsetup open --type luks2 --key-slot 0 --key-file $PWD/recovery $rc_loop $rc_name"
            test ! -e mapped
            touch fallback mapped
            if test "$fault" = contents; then : >mapper; fi
            ;;
        *) exit 44 ;;
    esac
}
'''

client = r'''#!/bin/sh
set -eu
case "$1" in
    --ram-enroll)
        test "$#" = 1
        touch called altered
        test "$fault" != enroll
        ;;
    --ram-open)
        test "$*" = "--ram-open /model/loop shiba-km-ram"
        if test -e envelope; then
            if test "$fault" = accepted; then exit 0; fi
            if test "$fault" = stale; then touch mapped; fi
            if test "$fault" = timeout; then exit 124; fi
            echo 'KeyMint op=0x33 status=-30 expected=0' >&2
            exit 1
        fi
        test "$fault" != open
        if test "$fault" != missing; then touch mapped; fi
        ;;
    *) exit 45 ;;
esac
'''

for fault in ("none", "unlocked", "backing", "enroll", "open", "missing", "slave",
              "accepted", "timeout", "stale", "contents"):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        fake = root / "shiba-keymint-test"
        fake.write_text(client)
        fake.chmod(0o700)
        result = subprocess.run(["sh", "-c", fixture + transaction + "\nexercise_volume\n"],
                                cwd=root, env={**os.environ, "fault": fault},
                                capture_output=True, timeout=5)
        assert (result.returncode == 0) == (fault == "none"), (fault, result)
        assert (root / "called").exists() == (fault not in ("unlocked", "backing"))
        assert (root / "fallback").exists() == (fault in ("none", "contents"))
        if fault == "none":
            assert not (root / "mapped").exists()
            assert result.stdout.splitlines() == [
                b"enroll=passed", b"provider=passed", b"altered=refused", b"fallback=passed"]

print("RAM provider, recovery and ten negative transaction cases passed (simulated)")

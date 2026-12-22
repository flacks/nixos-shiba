#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Simulate the provider across independent shells. No real block or TEE access."""
import os
from pathlib import Path
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[1]
source = repo / "tools/shiba-keymint-stage.sh"
subprocess.run(["sh", "-n", source], check=True)
src = source.read_text()
functions = src[src.index("open_stage() {"):src.index("grep -Fqw shiba.storage_follow=")]
functions = (functions.replace("/dev/trusty-ipc-dev0", "channel")
             .replace("/sys/block/loop0/loop/backing_file", "attachment")
             .replace("/bin/mobile-luks-open-locked", "recovery_wrapper"))

model = r'''
set -eu
umask 077
control=state rc_work=volume client=./client rc_loop=/model/loop rc_name=shiba-km-ram
ufs=state ready=state/ready rc_mapper=payload
locked() { test "$fault" != unlocked; }
ramcrypto_loop_ok() { test "$fault" != identity && test -e attachment; }
ramcrypto_map_ok() { ramcrypto_loop_ok && test -f mapped; }
ramcrypto_map_absent() { test ! -e mapped; }
ramcrypto_work_mount_ok() { test -d volume; }
ramcrypto_path_mount_absent() { test -f unmounted; }
wait_control() { test -f "$control/$1"; locked; }
start_storage() { (echo closed >state/shiba_storage_ready) & worker=$!; }
timeout() { test "$1" = 15; shift; "$@"; }
stat() {
    if test "$3" = volume/recovery; then echo 0:600:1:32; else command stat "$@"; fi
}
recovery_wrapper() {
    test "$*" = "shiba-km-ram cryptsetup luksOpen /model/loop shiba-km-ram --key-file=-"
    test "$(cat)" = "synthetic"
    touch mapped
}
close_volume() { ramcrypto_map_ok; rm mapped; }
losetup() { test "$*" = "-d /model/loop"; rm attachment; }
umount() {
    test "$1" = volume
    test ! -e volume/recovery
    mv volume retired
    mkdir volume
    touch unmounted
}
'''

client = r'''#!/bin/sh
set -eu
touch called
case "$1" in
    --ram-enroll)
        echo intact >volume/envelope
        echo changed >volume/altered ;;
    --ram-open)
        test "$(cat volume/envelope)" = changed
        case "$fault" in
            accepted) exit 0 ;;
            timeout) exit 124 ;;
            stale) touch mapped ;;
        esac
        echo 'KeyMint op=0x33 status=-30 expected=0' >&2
        exit 1 ;;
    --ram-reopen)
        test "$*" = "--ram-reopen /model/loop shiba-km-ram"
        test "$(cat volume/envelope)" = intact
        if test "$fault" != missing; then touch mapped; fi ;;
    *) exit 33 ;;
esac
'''


def run(command, success=True):
    r = subprocess.run(["sh", "-c", model + functions + "\nlocked\n" + command],
                       cwd=root, env={**os.environ, "fault": fault}, timeout=5,
                       capture_output=True)
    assert (r.returncode == 0) == success, (command, fault, r.returncode, r.stderr)


for fault in ("target", "args", "identity", "accepted", "timeout", "stale",
              "no-prompt", "no-ack", "missing", "content", "unlocked", "none"):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "client").write_text(client)
        (root / "client").chmod(0o700)
        state = root / "state"
        state.mkdir()
        volume = root / "volume"
        volume.mkdir()
        (state / "attached").touch()
        (root / "attachment").touch()
        (state / "mode").write_text("create")
        (volume / "recovery").write_text("synthetic")
        action = "open_stage /model/loop shiba-km-ram"
        bad = {"target": "open_stage /dev/sda35 mobile-root", "args": action + " --allow-discards"}
        run(bad.get(fault, action), False)
        if fault in (*bad, "identity", "accepted", "timeout", "stale", "unlocked"):
            assert not (state / "refused").exists()
            assert (root / "called").exists() == (fault in ("accepted", "timeout", "stale"))
            continue
        assert (state / "refused").is_file()
        if fault == "no-prompt":
            run("recover_stage", False)
            assert not (state / "recovered").exists()
            continue
        (state / "ready").touch()
        run("recover_stage")
        (state / "ready").unlink()
        if fault != "no-ack":
            (state / "exported").touch()
        run("finish_stage", fault != "no-ack")
        assert (state / "export").exists()
        if fault == "no-ack":
            assert not (state / "done").exists()
            continue
        assert (state / "done").exists() and not volume.exists()
        state.rename(root / "old")
        state.mkdir()
        volume.mkdir()
        (state / "mode").write_text("restore")
        (state / "attached").touch()
        (root / "attachment").touch()
        (root / "retired/envelope").rename(volume / "envelope")
        run(action, fault != "missing")
        if fault == "missing":
            assert not (state / "opened").exists()
            continue
        if fault == "content":
            (root / "payload").write_bytes(b"wrong")
        run("finish_stage", fault != "content")
        assert (state / "done").exists() == (fault == "none")

print("Disposable stage provider, fallback, reopen and 11 failure cases passed (simulated)")

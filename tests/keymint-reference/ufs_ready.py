#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run discovery with a fresh one-shot guard per synthetic SCSI outcome."""
from pathlib import Path
import subprocess
import sys
import tempfile

import ufs_queue


def outcome(log):
    """Require one controller completion and one matching result per request."""
    prefix = b"shiba-ufs-ready: "
    lines = [line.partition(prefix)[2].strip() for line in log.splitlines() if prefix in line]
    ok = b" result=0 resid=0 sense=00/00/00/00"
    if len(lines) != 6 or lines[0] != b"begin=1" or lines[3:] != [
            b"begin=2", b"completion result=0", b"end=2" + ok]:
        return "inconclusive"
    if lines[1:3] == [b"completion result=0", b"end=1" + ok]:
        return "ready twice without startup attention"
    if lines[1] == b"completion result=2" and lines[2] in (
            b"end=1 result=2 resid=0 sense=70/06/29/00",
            b"end=1 result=2 resid=0 sense=72/06/29/00"):
        return "startup attention followed by ready"
    return "inconclusive"


def test_outcome():
    def check(lines):
        return outcome(b"\n".join(b"[ 0.1] shiba-ufs-ready: " + line for line in lines))

    clean = [b"begin=1", b"completion result=0", b"end=1 result=0 resid=0 sense=00/00/00/00",
             b"begin=2", b"completion result=0", b"end=2 result=0 resid=0 sense=00/00/00/00"]
    assert check(clean) == "ready twice without startup attention"
    for sense in (b"70", b"72"):
        sample = [clean[0], b"completion result=2",
                  b"end=1 result=2 resid=0 sense=" + sense + b"/06/29/00", *clean[3:]]
        assert check(sample) == "startup attention followed by ready"
        for i in range(len(sample)):
            assert check(sample[:i] + sample[i+1:]) == "inconclusive"
            assert check(sample[:i+1] + sample[i:]) == "inconclusive"
        for i in (1, 2):
            assert check(sample[:i] + [clean[i]] + sample[i+1:]) == "inconclusive"
        assert check(sample[:3] + [clean[3], sample[1], sample[2]]) == "inconclusive"
        sample[2] = sample[2][:-1] + b"1"
        assert check(sample) == "inconclusive"


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index("\n}", start) + 2] + "\n"


def main(kernel):
    core = (kernel / "drivers/ufs/core/ufshcd.c").read_text()
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        ufs_queue.prepare(tmp, kernel)
        (tmp / "ready-ops.h").write_text(
            function(core, "static inline u16 ufshcd_upiu_wlun_to_scsi_wlun(")
            + function(core, "static noinline void shiba_ufs_ready_test("))
        exe = tmp / "ready"
        subprocess.run([
            "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
            "-O2", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
            Path(__file__).with_name("ufs-ready.c"), "-o", exe,
        ], check=True)
        count = int(subprocess.check_output([exe], timeout=5))
        assert count >= 13
        for case in range(count):
            subprocess.run([exe, str(case)], check=True, timeout=5)
        print(f"Shiba no-data readiness passed {count} outcomes, wrong LUN and reprobe")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-log"]:
        result = outcome(sys.stdin.buffer.read())
        print(result)
        sys.exit(int(result == "inconclusive"))
    if len(sys.argv) != 2:
        sys.exit("usage: ufs_ready.py linux-shiba-tree | --check-log")
    test_outcome()
    main(Path(sys.argv[1]))

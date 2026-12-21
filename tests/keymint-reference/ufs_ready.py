#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the diagnostic UFS queue, completion and one-shot probe in memory."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ufs_queue


def outcome(log):
    """Require one controller completion and one matching result per request."""
    prefix = b"shiba-ufs-ready: "
    lines = [line.partition(prefix)[2].strip() for line in log.splitlines() if prefix in line]
    ok = b" result=0 resid=0 sense=00/00/00/00"
    if len(lines) != 7 or lines[-1] != b"closed" or lines[0] != b"begin=1" or lines[3:6] != [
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
             b"begin=2", b"completion result=0", b"end=2 result=0 resid=0 sense=00/00/00/00",
             b"closed"]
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
        ufs_queue.prepare(tmp, kernel, ready=True)
        # Keep the real callback branch and require recovery to invalidate
        # ownership before each reset, abort or teardown primitive.
        for entry, action in (
                ("ufshcd_device_reset", "ufshcd_vops_device_reset("),
                ("ufshcd_schedule_eh_work", "queue_work("),
                ("ufshcd_hba_stop", "ufshcd_disable_irq("),
                ("ufshcd_eh_device_reset_handler", "ufshcd_issue_tm_cmd("),
                ("ufshcd_eh_host_reset_handler", "ufshcd_link_recovery("),
                ("ufshcd_abort", "ufshcd_hold("),
                ("ufshcd_sdev_destroy", "hba->ufs_device_wlun = NULL"),
                ("ufshcd_wl_shutdown", "down(&hba->host_sem)"),
                ("ufshcd_remove", "ufs_rpmb_remove(")):
            signature = re.search(rf"\b{entry}\([^;{{}}]*\)\n{{", core)[0]
            body = function(core, signature)
            assert body.index("shiba_ready_revoke(hba);") < body.index(action), entry
        completion = ufs_queue.between(core, "cmd->result = ufshcd_transfer_rsp_status(",
                                       "ufshcd_release_scsi_cmd(")
        (tmp / "ready-completion.h").write_text(completion[completion.index("#if"):])
        (tmp / "ready-ops.h").write_text(
            function(core, "static int shiba_ready_execute(")
            + function(core, "static noinline void shiba_ufs_ready_test("))
        exe = tmp / "ready"
        subprocess.run([
            "cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
            "-O2", "-pthread", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
            Path(__file__).with_name("ufs-ready.c"), "-o", exe,
        ], check=True)
        count = int(subprocess.check_output([exe], timeout=5))
        assert count >= 26
        expected = {0: "ready twice without startup attention",
                    1: "startup attention followed by ready",
                    2: "startup attention followed by ready"}
        for case in range(count):
            log = subprocess.check_output([exe, str(case)], timeout=5)
            assert log.count(b"shiba-ufs-ready: closed\n") == 1
            assert outcome(log) == expected.get(case, "inconclusive"), case
        print(f"Shiba readiness passed {count} cases and 100 concurrent claim/reset trials")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-log"]:
        result = outcome(sys.stdin.buffer.read())
        print(result)
        sys.exit(int(result == "inconclusive"))
    if len(sys.argv) != 2:
        sys.exit("usage: ufs_ready.py linux-shiba-tree | --check-log")
    test_outcome()
    main(Path(sys.argv[1]))

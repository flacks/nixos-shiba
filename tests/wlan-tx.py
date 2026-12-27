#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Reproduce the DHD enqueue vs completion race on the host before and after the fix."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import shutil
import subprocess
import tempfile


TESTS = Path(__file__).resolve().parent
MODEL = TESTS / "wlan-reference/tx-model.c"
PATCH = TESTS.parent / "pkgs/bcm4398/dhd-tx.patch"


def extract(path, begin, end):
    text = path.read_text()
    start = text.index(begin)
    return text[start:text.index(end, start)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path, help="unpatched pinned bcm4398 source directory")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        flow = args.driver / "dhd_flowring.c"
        queue = extract(flow, "static INLINE int\ndhd_flow_queue_throttle", "\nflow_ring_node_t *")
        queue += extract(flow, "int\nBCMFASTPATH(dhd_flow_queue_enqueue)", "/** Fetch the backup")
        pcie = work / "dhd_pcie.c"
        shutil.copyfile(args.driver / pcie.name, pcie)
        for fixed in (0, 1):
            if fixed:
                subprocess.run(["patch", "-p1", "--batch", "--forward", "--fuzz=0",
                                "-i", PATCH], cwd=work, check=True)
            tx = extract(pcie, "extern bool agg_h2d_db_enab;\n", "\nvoid\ndhd_bus_stop_queue(")
            (work / "tx-path.h").write_text(queue + tx)
            exe = work / "tx"
            subprocess.run([*cc, *flags, f"-DFIXED={fixed}", "-I", work,
                            MODEL, "-o", exe], check=True)
            subprocess.run([exe], check=True, timeout=10)


if __name__ == "__main__":
    main()

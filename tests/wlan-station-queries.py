#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check DHD station query dispatch before and after the interface ownership fix."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import shutil
import subprocess
import tempfile


TESTS = Path(__file__).resolve().parent
MODEL = TESTS / "wlan-reference/station-queries.c"
PATCHES = TESTS.parent / "pkgs/bcm4398"


def extract(path, begin, end):
    text = path.read_text()
    start = text.index(begin)
    return text[start:text.index(end, start)]


def apply(work, patch):
    subprocess.run(["patch", "-s", "-p1", "--batch", "--forward", "--fuzz=0",
                    "-i", patch], cwd=work, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path, help="unpatched pinned bcm4398 source directory")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        compat = PATCHES / "compat.patch"
        for line in compat.read_text().splitlines():
            if line.startswith("--- a/"):
                name = line.removeprefix("--- a/")
                (work / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(args.driver / name, work / name)
        apply(work, compat)
        lookup = extract(work / "dhd_linux.c", "int\ndhd_net2idx(",
                         "\nstruct net_device * dhd_idx2net(")
        for fixed in (0, 1):
            if fixed:
                apply(work, PATCHES / "dhd-station.patch")
            start = "static bool dhd_station_netdev(" if fixed else "static int dhd_op_get_station("
            ops = extract(work / "wl_cfg80211.c", start, "static int dhd_op_del_station(")
            (work / "station-ops.h").write_text(lookup + ops)
            exe = work / "station-queries"
            subprocess.run([*cc, *flags, f"-DFIXED={fixed}", "-I", work,
                            MODEL, "-o", exe], check=True)
            subprocess.run([exe], check=True, timeout=10)


if __name__ == "__main__":
    main()

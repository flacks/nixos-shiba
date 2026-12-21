#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the unlinked Shiba RPMB read transaction with in-memory callbacks."""
from pathlib import Path
import subprocess
import sys
import tempfile


def build(tmp, kernel, standalone=False):
    fixture = tmp / "reader"
    headers = fixture / "linux"
    headers.mkdir(parents=True)
    # Use the kernel frame layout and operation numbers verbatim. The
    # host fixture supplies allocation, locking and byte-order helpers.
    rpmb = (kernel / "include/linux/rpmb.h").read_text()
    start = rpmb.index("struct rpmb_frame {")
    stop = rpmb.index("#if IS_ENABLED(CONFIG_RPMB)", start)
    (headers / "rpmb.h").write_text(rpmb[start:stop])
    for header in ("slab.h", "string.h", "mutex.h"):
        (headers / header).touch()
    output = fixture / ("test" if standalone else "reader.o")
    subprocess.run([
        "cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread",
        "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", fixture,
        "-I", kernel / "drivers/ufs/core", "-DREADER_TEST" if standalone else "-c",
        Path(__file__).with_name("rpmb-reader.c"), "-o", output,
    ], check=True)
    return output


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([build(Path(work), Path(sys.argv[1]), True)], timeout=10, check=True)

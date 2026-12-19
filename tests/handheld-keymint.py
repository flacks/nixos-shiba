#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile the diagnostic driver's service and packet checks against a fake channel."""
from pathlib import Path
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / "drivers/trusty/trusty-ipc.c").read_text()


def extract(start, end):
    offset = source.index(start)
    return source[offset:source.index(end, offset)]


assert "capable(CAP_SYS_ADMIN)" in extract("static int tipc_open(", "static int dn_connect_ioctl(")
assert "TIPC_IOC_SEND_MSG" not in source and "TIPC_IOC32_SEND_MSG" not in source
with tempfile.TemporaryDirectory() as tmp:
    header = Path(tmp) / "driver.h"
    header.write_text(extract("static int dn_connect_ioctl(", "static long tipc_ioctl(")
                      + extract("static ssize_t tipc_write_iter(", "static __poll_t tipc_poll("))
    exe = Path(tmp) / "keymint"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp,
                    Path(__file__).with_suffix(".c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)
    # Exercise the separate AES test filter with messages from the actual
    # diagnostic client. Keep the hardware-info profile tests above unchanged.
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-DFILTER_TEST", "-I", Path(sys.argv[1]) / "drivers/trusty",
                    Path(__file__).with_name("shiba-keymint-test.c"), "-o", exe], check=True)
    subprocess.run([exe], cwd=tmp, timeout=12, check=True)
    trusty = Path(sys.argv[1]) / "drivers/trusty"
    reader = (trusty / "shiba-keymint-log.c").read_text()
    assert "DEVICE_ATTR(keymint_counts, 0400" in reader and "capable(CAP_SYS_ADMIN)" in reader
    assert "misc_register" not in reader and "tipc_chan_connect" not in reader
    (Path(tmp) / "sample.h").write_text(
        reader[reader.index("#define SHIBA_LOG_BYTES"):reader.index("struct shiba_log {")])
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I", tmp, "-I", trusty,
                    Path(__file__).with_name("handheld-keymint-log.c"), "-o", exe], check=True)
    subprocess.run([exe], timeout=10, check=True)

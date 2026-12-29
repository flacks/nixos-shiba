#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM image's forced echo command without starting SSH."""
from pathlib import Path
import stat
import subprocess
import tempfile


header = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep/usb-ssh.h"
# Include the command and its constants only. No socket or key setup is needed.
command, boundary, _ = header.read_text().partition("static bool rndis_wait(")
assert boundary and "static int rndis_command(" in command
model = r"""
#include <assert.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int marker(const char *path, int flags, mode_t mode)
{
    assert(!strcmp(path, "/run/echo-ok"));
    assert(flags == (O_WRONLY | O_CREAT | O_EXCL) && mode == 0600);
    return open("echo-ok", flags, mode);
}

/* Make the command handle short reads and writes even on large pipes. */
static ssize_t receive(int fd, void *buf, size_t size)
{
    assert(fd == STDIN_FILENO);
    if (size == 1 && getenv("FAIL_EOF"))
        return -1;
    return read(fd, buf, size > 1023 ? 1023 : size);
}

static ssize_t transmit(int fd, const void *buf, size_t size)
{
    assert(fd == STDOUT_FILENO);
    if (getenv("FAIL_WRITE"))
        return -1;
    return write(fd, buf, size > 731 ? 731 : size);
}

#define open marker
#define read receive
#define write transmit
/* COMMAND */

int main(int argc, char **argv)
{
    return rndis_command(argc, argv);
}
"""

payload = bytes((i + i // 256) % 256 for i in range(65536))
args = ("-c", "shiba-rndis-echo")
with tempfile.TemporaryDirectory(prefix="shiba-rndis-command-") as directory:
    root = Path(directory)
    exe = root / "command"
    marker = root / "echo-ok"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    "-x", "c", "-", "-o", exe], cwd=root, check=True,
                   input=model.replace("/* COMMAND */", command), text=True)

    def invoke(status, argv=args, data=payload, *, fault=None, echo=False):
        result = subprocess.run([exe, *argv], cwd=root, input=data, capture_output=True,
                                env={fault: "1"} if fault else {}, timeout=5)
        assert result.returncode == status, (argv, result.returncode, result.stderr)
        assert not result.stderr and result.stdout == (payload if echo else b"")
        if not echo:
            assert not marker.exists() and not marker.is_symlink()

    for invalid in ((), ("-c",), (*args, "extra"), ("-i", args[1]),
                    ("-c", ""), ("-c", "other"), ("-c", args[1] + " ")):
        invoke(2, invalid)
    for size in (0, 1, 65535):
        invoke(3, data=payload[:size])
    invoke(4, data=payload + b"\x00")
    invoke(4, fault="FAIL_EOF")
    invoke(5, fault="FAIL_WRITE")

    invoke(0, echo=True)
    info = marker.lstat()
    assert stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
    assert info.st_size == 0
    # The command writes the echo before claiming the completion marker.
    invoke(1, echo=True)
    assert marker.lstat().st_ino == info.st_ino
    marker.write_bytes(b"stale")
    invoke(1, echo=True)
    assert marker.read_bytes() == b"stale"
    marker.unlink()
    marker.symlink_to("missing")
    invoke(1, echo=True)
    assert marker.is_symlink() and not (root / "missing").exists()
    marker.unlink()
    invoke(0, echo=True)

print("Passed RNDIS forced command, binary echo, I/O faults and exclusive marker checks.")

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise PID 1's actual stdio and watchdog ordering on private files."""
from pathlib import Path
import subprocess
import tempfile


source = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
init = (source / "init.c").read_text()
ssh = (source / "usb-ssh.h").read_text()
acquire = init[init.index("#define WDT "):init.index("static int time_left(")]
stdio = ssh[ssh.index("static bool rndis_stdio("):ssh.index("static bool rndis_host_key(")]
assert init.count("rndis_stdio()") == 1 and "rndis_stdio()" not in ssh
model = r"""
#include <assert.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

static int logfd;
static bool mounted, reserved;
enum { SUCCESS, FAIL_OPEN, FAIL_SAVE };
static int fault;

static int devtmpfs(const char *src, const char *dir, const char *type,
                    unsigned long flags, const void *data)
{
    assert(!mounted && !strcmp(src, "devtmpfs") && !strcmp(type, src));
    assert(!strcmp(dir, "/dev") && flags == (MS_NOSUID | MS_NOEXEC) && !data);
    mounted = true;
    return 0;
}

static int device(const char *path, int flags)
{
    assert(mounted);
    if (!strcmp(path, "/dev/null")) {
        assert(!reserved && flags == O_RDWR);
        reserved = true;
        return fault == FAIL_OPEN ? -1 : open("null", flags);
    }
    assert(!strcmp(path, "/dev/watchdog0") && flags == (O_WRONLY | O_CLOEXEC));
    assert(reserved && !fault && logfd > STDERR_FILENO);
    struct stat target, current;
    assert(!stat("null", &target));
    for (int fd = 0; fd <= STDERR_FILENO; fd++) {
        assert(!fstat(fd, &current));
        assert(target.st_dev == current.st_dev && target.st_ino == current.st_ino);
    }
    return open("watchdog", flags | O_EXCL | O_CREAT, 0600);
}

static bool read_attr(const char *path, const char *expected)
{
    assert(reserved && !fault && !strncmp(path, "/sys/class/watchdog/", 20) && *expected);
    return true;
}

static int save_log(int fd, int op, int first)
{
    assert(fd == logfd && op == F_DUPFD_CLOEXEC && first > STDERR_FILENO);
    return fault == FAIL_SAVE ? -1 : fcntl(fd, op, first);
}

#define SHIBA_RAM_USB_RNDIS 1
#define open device
#define fcntl save_log
#define access(path, mode) (assert(!strcmp(path, "/dev/watchdog1") && mode == F_OK), -1)
#define mount devtmpfs
/* ACQUIRE */
/* STDIO */
#undef open
#undef fcntl

int main(int argc, char **argv)
{
    assert(argc == 3);
    int mask = atoi(argv[1]);
    fault = atoi(argv[2]);
    for (int fd = 0; fd <= STDERR_FILENO; fd++)
        if (mask & (1 << fd))
            assert(!close(fd));
    /* As in main(), kmsg takes the first available descriptor before run(). */
    logfd = open("log", O_WRONLY | O_CREAT | O_TRUNC, 0600);
    assert(logfd >= 0 && write(logfd, "before", 6) == 6);
    int watchdog = acquire_watchdog();
    assert(mounted && reserved && write(logfd, "after", 5) == 5);
    if (fault)
        return watchdog != -1;
    assert(watchdog > STDERR_FILENO && watchdog != logfd);
    assert(fcntl(watchdog, F_GETFD) & FD_CLOEXEC);
    for (int fd = 0; fd <= STDERR_FILENO; fd++)
        assert(write(fd, "s", 1) == 1);
    assert(write(watchdog, ".", 1) == 1);
    assert(write(logfd, "done", 4) == 4);
    assert(write(watchdog, ".", 1) == 1);
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix="shiba-rndis-stdio-") as folder:
    root = Path(folder)
    exe = root / "probe"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-x", "c", "-", "-o", exe],
                   input=model.replace("/* ACQUIRE */", acquire).replace("/* STDIO */", stdio),
                   text=True, check=True, cwd=root)
    for mask in range(8):
        # Only a partial or absent console forces relocation of the log.
        for failure in range(3 if mask else 2):
            case = root / f"{mask}-{failure}"
            case.mkdir()
            (case / "null").touch()
            subprocess.run([exe, str(mask), str(failure)], cwd=case, input=b"", capture_output=True,
                           check=True, timeout=3)
            assert (case / "log").read_bytes() == (b"beforeafter" if failure else b"beforeafterdone")
            if failure:
                assert not (case / "watchdog").exists()
            else:
                assert (case / "watchdog").read_bytes() == b".."
                assert (case / "null").read_bytes() == b"sss"
print("Passed RNDIS stdio ordering and watchdog/log separation for all eight console states.")

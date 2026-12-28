#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run RAM init's UFS checks on synthetic sysfs and a direct-read scratch file."""

from pathlib import Path
import subprocess
import tempfile


header = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"

# Redirect absolute paths into the model. Only the device type, device number
# and block counters are simulated. Use the actual open flags and pread.
harness = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

static int logfd = STDERR_FILENO;
static unsigned int calls;
static const char *scenario;
#define IS(s) (!strcmp(scenario, (s)))

static const char *relative(const char *path)
{
    assert(!strncmp(path, "/sys/", 5) || !strcmp(path, "/dev/sdc"));
    return path + 1;
}

static int fake_block(int rc, struct stat *st, bool opened)
{
    if (rc)
        return rc;
    assert(S_ISREG(st->st_mode));
    if (!IS("regular"))
        st->st_mode = S_IFBLK;
    st->st_rdev = makedev(8, opened && IS("wrong-fd") ? 16 : 32);
    return 0;
}

static int discover(unsigned int usec)
{
    assert(usec && !calls);
    if (IS("async"))
        assert(rename("sys/hidden", "sys/block/sda") == 0);
    return 0;
}

static ssize_t direct_read(int fd, void *buf, size_t n, off_t off)
{
    int flags = fcntl(fd, F_GETFL);
    assert((flags & O_ACCMODE) == O_RDONLY && (flags & O_DIRECT));
    assert(n == 4096 && off == 4096 && (unsigned long)buf % 4096 == 0);
    calls++;
    ssize_t len = pread(fd, buf, n, off);
    if ((IS("changed") && calls == 4) || (IS("wake-changed") && calls == 3))
        ((char *)buf)[100]++;
    if (!IS("no-advance")) {
        FILE *f = fopen("sys/block/sdc/stat", "w");
        assert(f);
        fprintf(f, " %u 0 %u 0 0 0 0 0 0 0 0 0 0 0 0 %d 0\n",
                calls, 8 * calls + IS("sectors"), IS("flush-after"));
        assert(!fclose(f));
    }
    return len;
}

#define stat(p, s) stat(relative(p), s)
#define lstat(p, s) fake_block(lstat(relative(p), s), s, false)
#define fstat(fd, s) fake_block(fstat(fd, s), s, true)
#define open(p, flags) open(relative(p), flags)
#define openat(d, p, flags) openat(d, (d) == AT_FDCWD ? relative(p) : (p), flags)
#define opendir(p) opendir(relative(p))
#define pread direct_read
#define usleep discover
#include "ufs.h"

#ifdef SHIBA_UFS_HIBERN8
static void cycles(unsigned int step)
{
    const char *path = relative(UFS_HOST "/shiba_h8_cycles");
#ifdef SHIBA_RAM_KEY_WAKE
    const char *counts[] = {"0\n", "1\n", "2\n"};
    if (IS("wake-stale") && step == 2)
        counts[step] = "1\n";
    if (IS("wake-freezer") && step == 1)
        counts[step] = "0\n";
#else
    const char *counts[] = {"0\n", "0\n", "1\n", "2\n", "3\n", "4\n", "5\n"};
#endif
    if (IS("h8-missing"))
        return;
    if (IS("h8-unreadable") && step == 3) {
        assert(!unlink(path) && !mkdir(path, 0700));
        return;
    }
    FILE *f = fopen(path, "w");
    assert(f);
    if (IS("h8-early") && step == 1)
        counts[step] = "1\n";
    if (IS("h8-stale") && step == 2)
        counts[step] = "0\n";
    if (IS("h8-extra") && step == 4)
        counts[step] = "4\n";
    if (IS("h8-malformed") && step == 6)
        counts[step] = "5";
    fputs(counts[step], f);
    assert(!fclose(f));
}
#endif

#ifdef SHIBA_UFS_DEVICE_SLEEP
static void power(unsigned int step)
{
    const char *path = relative(UFS_HOST "/attributes/current_power_mode");
    if (IS("power-missing"))
        return;
    if (IS("power-unreadable") && step == 3) {
        assert(!unlink(path) && !mkdir(path, 0700));
        return;
    }
    FILE *f = fopen(path, "w");
    assert(f);
    const char *value = "0x00000011\n";
    if ((IS("power-wrong") || IS("wake-asleep")) && step == 2)
        value = "0x00000022\n";
    if (IS("power-short") && step == 4)
        value = "0x11\n";
    if (IS("power-malformed") && step == 6)
        value = "0x00000011";
    fputs(value, f);
    assert(!fclose(f));
}
#endif

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = argv[1];
#ifdef SHIBA_RAM_KEY_WAKE
    const unsigned int steps = 3;
#else
    const unsigned int steps = 7;
#endif
    for (unsigned int i = 0; i < steps; ++i) {
#ifdef SHIBA_UFS_HIBERN8
        cycles(i);
#endif
#ifdef SHIBA_UFS_DEVICE_SLEEP
        power(i);
#endif
        if (!check_ufs(i)) {
            printf("%u\n", calls);
            return 1;
        }
    }
    assert(calls == steps);
    return 0;
}
"""


def model(root, case):
    host = root / "sys/devices/platform/shiba-ufs-handoff/13200000.ufs"
    driver = root / "sys/bus/platform/drivers/exynos-ufshc/13200000.ufs"
    driver.parent.mkdir(parents=True)
    driver.symlink_to(root if case == "wrong-host" else host)
    (root / "dev").mkdir()
    magic = b"BAD PART" if case == "bad-magic" else b"EFI PART"
    (root / "dev/sdc").write_bytes(bytes(4096) + magic + bytes(1 if case == "short" else 4088))

    for lun, suffix in enumerate("cdab"):
        path = host / f"host0/target0:0:0/0:0:0:{lun}"
        path.mkdir(parents=True)
        if lun == 3 and case == "missing":
            continue
        disk = root / ("sys/hidden" if suffix == "a" and case == "async" else f"sys/block/sd{suffix}")
        (disk / "queue").mkdir(parents=True)
        if lun == 2 and case == "duplicate":
            path = path.with_name("0:0:0:1")
        (disk / "device").symlink_to(path)
        (disk / "dev").write_text("9:32\n" if case == "wrong-major" else "8:32\n")
        size = (499490816, 65536, 65536, 8192)[lun]
        (disk / "size").write_text("99\n" if lun == 3 and case == "bad-size" else f"{size}\n")
        (disk / "ro").write_text("0\n" if lun == 1 and case == "writable" else "1\n")
        logical = 512 if lun == 2 and case == "bad-block" else 4096
        (disk / "queue/logical_block_size").write_text(f"{logical}\n")
        counters = ["0"] * 17
        if lun == 3:
            bad = {"write": 4, "discard": 11, "flush": 15, "in-flight": 8}
            if case in bad:
                counters[bad[case]] = "1"
            elif case == "stat-short":
                counters.pop()
            elif case == "stat-bad":
                counters[9] = "-1"
            elif case == "stat-extra":
                counters.append("0")
        (disk / "stat").write_text(" ".join(counters) + "\n")
    if case == "extra":
        (root / "sys/block/sde").symlink_to(root / "sys/block/sdb")
    if case.startswith(("power-", "wake-")):
        (host / "attributes").mkdir()


with tempfile.TemporaryDirectory() as directory:
    exe = Path(directory) / "check-ufs"
    h8 = Path(directory) / "check-h8"
    power = Path(directory) / "check-power"
    wake = Path(directory) / "check-wake"
    h8_flags = ["-DSHIBA_UFS_HIBERN8=1"]
    power_flags = [*h8_flags, "-DSHIBA_UFS_DEVICE_SLEEP=1"]
    for binary, flags in ((exe, []), (h8, h8_flags), (power, power_flags),
                          (wake, [*power_flags, "-DSHIBA_RAM_KEY_WAKE=1"])):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Os", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-DSHIBA_UFS", *flags, "-I", header,
                        "-x", "c", "-", "-o", binary], input=harness, text=True, check=True)

    def check(case, failure=None, reads=0):
        binary = {"power": power, "h8": h8, "wake": wake}.get(case.partition("-")[0], exe)

        def h8_line(step):
            cycles = step if binary == wake else max(0, step - 1)
            return f"<5>shiba-ram-init: h8 step={step} cycles={cycles}"
        with tempfile.TemporaryDirectory(dir=directory) as folder:
            model(Path(folder), case)
            result = subprocess.run([binary, case], cwd=folder, capture_output=True,
                                    text=True, timeout=5)
        assert result.returncode == int(bool(failure)), (case, result)
        steps = (3 if binary == wake else 7) if not failure else 0
        if case in ("changed", "wake-changed"):
            steps = reads - 1
        if failure in ("hibern8", "power"):
            steps = reads
        expected = []
        for i in range(steps):
            if binary in (h8, power, wake):
                expected.append(h8_line(i))
            if binary in (power, wake):
                expected.append(f"<5>shiba-ram-init: power step={i} mode=0x11")
            expected.append(f"<5>shiba-ram-init: ufs step={i} disks=4 ro=4 read=4096")
        if failure:
            assert result.stdout == f"{reads}\n", (case, result)
            if failure == "power" or case == "wake-changed":
                expected.append(h8_line(steps))
            if case == "wake-changed":
                expected.append(f"<5>shiba-ram-init: power step={steps} mode=0x11")
            expected.append(f"<5>shiba-ram-init: ufs failed step={steps} stage={failure}")
        assert result.stderr.splitlines() == expected, (case, result)

    check("ok")
    check("async")
    check("wrong-host", "host")
    check("missing", "inventory")
    check("extra", "lun")
    check("duplicate", "lun")
    check("bad-size", "geometry")
    check("bad-block", "geometry")
    check("writable", "ro")
    check("wrong-fd", "open")
    check("regular", "node")
    check("wrong-major", "dev")
    for bad in ("write", "discard", "flush", "in-flight", "stat-short", "stat-bad", "stat-extra"):
        check(bad, "stats")
    check("bad-magic", "header", 1)
    check("short", "read", 1)
    check("changed", "header", 4)
    check("no-advance", "delta", 1)
    check("sectors", "delta", 1)
    check("flush-after", "stats", 1)
    check("h8-ok")
    check("h8-missing", "hibern8")
    check("h8-early", "hibern8", 1)
    check("h8-stale", "hibern8", 2)
    check("h8-unreadable", "hibern8", 3)
    check("h8-extra", "hibern8", 4)
    check("h8-malformed", "hibern8", 6)
    check("power-ok")
    check("power-missing", "power")
    check("power-wrong", "power", 2)
    check("power-unreadable", "power", 3)
    check("power-short", "power", 4)
    check("power-malformed", "power", 6)
    check("wake-ok")
    check("wake-freezer", "hibern8", 1)
    check("wake-stale", "hibern8", 2)
    check("wake-asleep", "power", 2)
    check("wake-changed", "header", 3)

print("RAM UFS checks passed four seven-read runs and one three-read run, rejected 38 invalid cases.")

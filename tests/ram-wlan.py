#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM init's PCIe checks against a synthetic sysfs."""

from pathlib import Path
import subprocess
import tempfile


src = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"

# Redirect every sysfs lookup. Simulate successful link writes by exposing
# or hiding the two PCI functions. Keep the real RAM init attribute helpers.
harness = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *scenario, *target;
static unsigned int starts;
#define IS(s) (!strcmp(scenario, (s)))

static const char *relative(const char *path)
{
    assert(!strncmp(path, "/sys/", 5));
    return path + 1;
}

static int model_open(const char *path, int flags)
{
    if (flags == O_RDONLY)
        return open(relative(path), flags);
    assert(flags == O_WRONLY);
    target = relative(path);
    return 1000;
}

static ssize_t model_write(int fd, const void *buf, size_t len);
#define open model_open
#define write model_write
#define close(fd) ((fd) == 1000 ? 0 : close(fd))
#define opendir(p) opendir(relative(p))
#define stat(p, s) stat(relative(p), s)
#define lstat(p, s) lstat(relative(p), s)
#define main ram_main
#include "init.c"
#undef main

static ssize_t model_write(int fd, const void *buf, size_t len)
{
    const char *pci = relative(WLAN_PCI);
    const char *value = buf;
    assert(fd == 1000 && len == strlen(value));
    puts(value);
    if (!strcmp(target, relative(WLAN_PORT "/driver_override"))) {
        assert(!strcmp(value, "shiba-wlan-host"));
        if (IS("override"))
            return len - 1;
    } else if (!strcmp(target, "sys/bus/platform/drivers_probe")) {
        assert(!strcmp(value, "13120000.pcie"));
        if (IS("probe"))
            return -1;
        assert(!symlink(IS("wrong-driver") ? "." : "../../drivers/shiba-wlan-host",
                        relative(WLAN_PORT "/driver")));
    } else {
        assert(!strcmp(target, relative(WLAN_PORT "/link")));
        if (!strcmp(value, "stop")) {
            if (IS("stop"))
                return -1;
            if (!IS("residual")) {
                assert(!rename(pci, "online"));
                assert(!mkdir(pci, 0700));
            }
            FILE *f = fopen(relative(WLAN_PORT "/ram_idle"), "w");
            assert(f);
            fprintf(f, "%u\n", IS("stale") ? 1 : IS("bad-idle") ? 0 : starts);
            assert(!fclose(f));
        } else {
            assert(!strcmp(value, starts ? "restart" : "start"));
            assert(!rename("online", pci));
            starts++;
            if (IS("start") || (IS("restart") && starts == 2))
                return -1;
        }
    }
    return len;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = argv[1];
    logfd = STDERR_FILENO;
    if (!check_wlan(1))
        return 1;
#ifdef SHIBA_WLAN_RESTART
    if (IS("lost-binding"))
        assert(!unlink(relative(WLAN_PORT "/driver")));
    if (!check_wlan(2))
        return 2;
#endif
    return 0;
}
"""


def model(root, case):
    port = root / "sys/bus/platform/devices/13120000.pcie"
    port.mkdir(parents=True)
    (port / "chip_id").write_text("60034399\n" if case == "chip" else "60034398\n")
    (root / "sys/bus/platform/drivers/shiba-wlan-host").mkdir(parents=True)
    if case == "bound":
        (port / "driver").symlink_to("dangling")
    pci = root / "sys/bus/pci/devices"
    pci.mkdir(parents=True)
    if case == "occupied":
        (pci / "0000:00:00.0").mkdir()
    for bus, vendor, device in ((0, "144d", "a5a5"), (1, "14e4", "4444")):
        if case == "missing" and not bus:
            continue
        domain = int(case == "domain")
        fn = root / "online" / f"{domain:04x}:{bus:02x}:00.0"
        fn.mkdir(parents=True)
        (fn / "vendor").write_text("0xffff\n" if case == "vendor" and bus else f"0x{vendor}\n")
        (fn / "device").write_text("0xffff\n" if case == "device" and bus else f"0x{device}\n")
        cmd = 6 if case == f"master-{bus}" else 2
        (fn / "config").write_bytes(bytes(4) + cmd.to_bytes(2, "little"))
        if case == "client" and bus:
            (fn / "driver").symlink_to("dangling")
    if case == "extra":
        (root / "online/0000:02:00.0").mkdir()


with tempfile.TemporaryDirectory() as directory:
    once = Path(directory) / "once"
    twice = Path(directory) / "twice"
    for binary, flags in ((once, []), (twice, ["-DSHIBA_WLAN_RESTART=1"])):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Os", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-DSHIBA_WLAN_TEST=1", *flags, "-I", src,
                        "-x", "c", "-", "-o", binary], input=harness, text=True, check=True)

    writes = ["shiba-wlan-host", "13120000.pcie", "start", "stop", "restart", "stop"]

    def check(case, count, failed=0, binary=twice):
        with tempfile.TemporaryDirectory(dir=directory) as folder:
            model(Path(folder), case)
            result = subprocess.run([binary, case], cwd=folder, capture_output=True,
                                    text=True, timeout=5)
        assert result.returncode == failed, (case, result)
        assert result.stdout.splitlines() == writes[:count], (case, result)
        passed = failed - 1 if failed else 1 if binary == once else 2
        markers = [f"<5>shiba-ram-init: wlan cycle={i} chip=60034398 idle=1"
                   for i in range(1, passed + 1)]
        lines = result.stderr.splitlines()
        if failed:
            assert lines[-1].startswith(f"<5>shiba-ram-init: wlan failed cycle={failed} "), result
            lines = [line for line in lines if "wlan cycle=" in line]
        assert lines == markers, (case, result)

    check("ok", 4, binary=once)
    check("ok", 6)
    check("occupied", 0, 1)
    check("bound", 0, 1)
    check("override", 1, 1)
    check("probe", 2, 1)
    check("wrong-driver", 2, 1)
    for failure in ("start", "chip", "extra", "missing", "domain", "vendor", "device",
                    "master-0", "master-1", "client", "stop", "residual", "bad-idle"):
        check(failure, 4, 1)
    check("lost-binding", 4, 2)
    check("restart", 6, 2)
    check("stale", 6, 2)

print("RAM WLAN checks passed single and repeated cycles and rejected 21 invalid cases.")

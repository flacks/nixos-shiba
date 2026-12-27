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

#if defined(SHIBA_WLAN_RESOURCES) || defined(SHIBA_WLAN_ATTACH) || defined(SHIBA_WLAN_RADIO)
static void replace(const char *path, const char *value, size_t len)
{
    FILE *file = fopen(relative(path), "w");
    assert(file && fwrite(value, 1, len, file) == len);
    assert(!fclose(file));
}

#endif

#ifdef SHIBA_WLAN_RESOURCES
static ssize_t dma_write(const char *value, size_t len)
{
    const char *driver = relative(WLAN_EP "/driver");
    if (!strcmp(target, relative(WLAN_OVERRIDE))) {
        if (!strcmp(value, "\n")) {
            puts("clear");
            if (!IS("sticky"))
                replace(WLAN_OVERRIDE, "(null)\n", 7);
            return IS("clear") ? 0 : (ssize_t)len;
        }
        assert(!strcmp(value, "shiba-wlan-dma"));
        puts(value);
        if (!IS("lost-override"))
            replace(WLAN_OVERRIDE, "shiba-wlan-dma\n", 15);
        return IS("short-override") ? (ssize_t)len - 1 : (ssize_t)len;
    }
    assert(!strcmp(value, "0000:01:00.0"));
    if (!strcmp(target, relative(WLAN_DMA "/bind"))) {
        puts("bind");
        if (IS("no-bind"))
            return len;
        if (IS("probe-error") || (IS("second-probe") && starts == 2))
            return -1;
        assert(!symlink(IS("wrong-binding") ? "." : "../../drivers/shiba-wlan-dma", driver));
        if (IS("bound-root"))
            assert(!symlink(".", relative(WLAN_ROOT "/driver")));
        if (IS("bound-extra"))
            assert(!mkdir(relative(WLAN_PCI "/0000:02:00.0"), 0700));
        if (IS("bound-master-0"))
            replace(WLAN_ROOT "/config", "\0\0\0\0\6\0", 6);
        if (IS("bound-master-1"))
            replace(WLAN_EP "/config", "\0\0\0\0\6\0", 6);
        if (IS("short-bind"))
            return len - 1;
        if (IS("bound-chip"))
            replace(WLAN_PORT "/chip_id", "bad\n", 4);
    } else {
        assert(!strcmp(target, relative(WLAN_DMA "/unbind")));
        puts("unbind");
        if (IS("unbind"))
            return -1;
        if (!IS("still-bound"))
            assert(!unlink(driver));
        if (IS("bound-root"))
            assert(!unlink(relative(WLAN_ROOT "/driver")));
        if (IS("bound-extra"))
            assert(!rmdir(relative(WLAN_PCI "/0000:02:00.0")));
        replace(WLAN_ROOT "/config", IS("after-master-0") ? "\0\0\0\0\6\0" : "\0\0\0\0\2\0", 6);
        replace(WLAN_EP "/config", IS("after-master-1") ? "\0\0\0\0\6\0" : "\0\0\0\0\2\0", 6);
        if (IS("bound-chip"))
            replace(WLAN_PORT "/chip_id", "60034398\n", 9);
        if (IS("after-chip"))
            replace(WLAN_PORT "/chip_id", "bad\n", 4);
    }
    return len;
}
#endif

static ssize_t model_write(int fd, const void *buf, size_t len)
{
    const char *pci = relative(WLAN_PCI);
    const char *value = buf;
    assert(fd == 1000 && len == strlen(value));
#ifdef SHIBA_WLAN_RESOURCES
    if (!strncmp(target, "sys/bus/pci/", 12))
        return dma_write(value, len);
#endif
    puts(value);
#ifdef SHIBA_WLAN_RADIO
    if (!strcmp(target, "sys/kernel/shiba_wifi_activate")) {
        const char *driver = relative(WLAN_EP "/driver");
        if (!strcmp(value, "US")) {
            if (IS("denied") || (starts == 2 && IS("second-denied")))
                return -1;
            if (IS("short-start"))
                return len - 1;
            assert(!mkdir("sys/bus/pci/drivers/pcieh", 0700));
            assert(!symlink(IS("wrong-binding") ? "." : "../../drivers/pcieh", driver));
            assert(!mkdir("sys/class/net/wlan0", 0700));
            if (!IS("no-phy"))
                assert(!mkdir("sys/class/net/wlan0/phy80211", 0700));
            const char *flags = IS("bad-flags") ? "0x2\nX" :
                IS("up") || (starts == 2 && IS("second-up")) ? "0x1003\n" : "0x1002\n";
            if (!IS("no-flags"))
                replace("/sys/class/net/wlan0/flags", flags, strlen(flags));
        } else {
            assert(!strcmp(value, "stop"));
            if (IS("stop-error") || (starts == 2 && IS("second-stop")) ||
                (starts == 8 && IS("last-release")))
                return -1;
            unlink("sys/class/net/wlan0/flags");
            rmdir("sys/class/net/wlan0/phy80211");
            if (!IS("station"))
                assert(!rmdir("sys/class/net/wlan0"));
            if (!IS("kept-client"))
                assert(!unlink(driver));
            if (!IS("kept-driver"))
                assert(!rmdir("sys/bus/pci/drivers/pcieh"));
            if (IS("endpoint-master"))
                replace(WLAN_EP "/config", "\0\0\0\0\6\0", 6);
            if (IS("short-stop"))
                return len - 1;
        }
        return len;
    }
#elif defined(SHIBA_WLAN_ATTACH)
    if (!strcmp(target, "sys/kernel/shiba_wifi_activate")) {
        assert(!strcmp(value, "preflight"));
        if (IS("denied") || (starts == 2 && IS("second-denied")))
            return -1;
        if (IS("short-attach"))
            return len - 1;
        if (IS("kept-client"))
            assert(!symlink(".", relative(WLAN_EP "/driver")));
        if (IS("kept-root"))
            assert(!symlink(".", relative(WLAN_ROOT "/driver")));
        if (IS("kept-driver"))
            assert(!mkdir("sys/bus/pci/drivers/pcieh", 0700));
        if (!IS("no-msi-dir"))
            assert(!mkdir(relative(WLAN_EP "/msi_irqs"), 0700));
        if (IS("live-msi") || (starts == 2 && IS("second-msi")))
            replace(WLAN_EP "/msi_irqs/1", "msi\n", 4);
        if (IS("phy") || (starts == 2 && IS("second-phy")))
            assert(!mkdir("sys/class/ieee80211/phy0", 0700));
        if (IS("station"))
            assert(!mkdir("sys/class/net/wlan0", 0700));
        if (IS("bridge-master"))
            replace(WLAN_ROOT "/config", "\0\0\0\0\6\0", 6);
        if (IS("endpoint-master"))
            replace(WLAN_EP "/config", "\0\0\0\0\6\0", 6);
        return len;
    }
#endif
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
            if (IS("stop") || (starts == 6 && IS("late-stop")))
                return -1;
            if (!IS("residual")) {
#ifdef SHIBA_WLAN_ATTACH
                /* A restarted link gets a new endpoint. */
                rmdir(relative(WLAN_EP "/msi_irqs"));
#endif
                assert(!rename(pci, "online"));
                assert(!mkdir(pci, 0700));
            }
            FILE *f = fopen(relative(WLAN_PORT "/ram_idle"), "w");
            assert(f);
            fprintf(f, "%u\n", IS("stale") ? 1 : IS("bad-idle") ? 0 :
                    IS("late-stale") && starts == 7 ? 6 : starts);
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
#ifdef SHIBA_WLAN_REPEAT
    for (unsigned int i = 3; i <= 8; i++)
        if (!check_wlan(i))
            return i;
    if (IS("excess"))
        return check_wlan(9) ? 0 : 9;
#endif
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
    (root / "sys/class/net").mkdir(parents=True)
    if case != "no-lo":
        (root / "sys/class/net/lo").mkdir()
    if case != "no-phy-class":
        (root / "sys/class/ieee80211").mkdir()
    if case == "already-up":
        (root / "sys/class/net/wlan0").mkdir()
    pci = root / "sys/bus/pci/devices"
    pci.mkdir(parents=True)
    if case != "missing-dma":
        (pci.parent / "drivers/shiba-wlan-dma").mkdir(parents=True)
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
        if bus:
            (fn / "driver_override").write_text("other\n" if case == "busy" else "(null)\n")
    if case == "extra":
        (root / "online/0000:02:00.0").mkdir()


with tempfile.TemporaryDirectory() as directory:
    once = Path(directory) / "once"
    twice = Path(directory) / "twice"
    resources = Path(directory) / "resources"
    attach = Path(directory) / "attach"
    radio = Path(directory) / "radio"
    repeat = Path(directory) / "repeat"
    for binary, flags in ((once, []), (twice, ["-DSHIBA_WLAN_RESTART=1"]),
                          (radio, ["-DSHIBA_WLAN_RESTART=1", "-DSHIBA_WLAN_RADIO=1"]),
                          (repeat, ["-DSHIBA_WLAN_RESTART=1", "-DSHIBA_WLAN_RADIO=1",
                                    "-DSHIBA_WLAN_REPEAT=1", "-DSHIBA_CORE_WATCHDOG=1"]),
                          (attach, ["-DSHIBA_WLAN_RESTART=1", "-DSHIBA_WLAN_ATTACH=1"]),
                          (resources, ["-DSHIBA_WLAN_RESOURCES=1"])):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Os", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-DSHIBA_WLAN_TEST=1", *flags, "-I", src,
                        "-x", "c", "-", "-o", binary], input=harness, text=True, check=True)

    writes = ["shiba-wlan-host", "13120000.pcie", "start", "stop", "restart", "stop"]

    def check(case, count, failed=0, binary=twice, expected=writes, probes=0):
        with tempfile.TemporaryDirectory(dir=directory) as folder:
            model(Path(folder), case)
            result = subprocess.run([binary, case], cwd=folder, capture_output=True,
                                    text=True, timeout=5)
        assert result.returncode == failed, (case, result)
        assert result.stdout.splitlines() == expected[:count], (case, result)
        passed = failed - 1 if failed else 1 if binary == once else 8 if binary == repeat else 2
        markers = []
        for i in range(1, max(passed, probes) + 1):
            if i <= probes and binary in (radio, repeat):
                markers.append(f"<5>shiba-ram-init: radio cycle={i} down=1 released=1")
            elif i <= probes:
                event = "attach cycle={i} released=1" if binary == attach else "resources cycle={i} unbound=1"
                markers.append(f"<5>shiba-ram-init: {event.format(i=i)} master=0")
            if i <= passed:
                markers.append(f"<5>shiba-ram-init: wlan cycle={i} chip=60034398 idle=1")
        lines = result.stderr.splitlines()
        if failed:
            assert lines[-1].startswith(f"<5>shiba-ram-init: wlan failed cycle={failed} "), result
            lines = [line for line in lines if "cycle=" in line and "failed" not in line]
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

    # Verify cleanup order even after a write partly applied or a live check
    # failed. A foreign binding must never be unbound by this test.
    probe = ["shiba-wlan-dma", "bind", "unbind", "clear"]
    first = writes[:3] + probe + ["stop"]
    second = first + ["restart"] + probe + ["stop"]
    for case in ("ok", "bound-chip"):
        check(case, len(second), binary=resources, expected=second, probes=2)
    for case in ("chip", "client", "master-0", "master-1", "extra", "busy", "missing-dma"):
        check(case, 4, 1, resources)
    for case in ("short-override", "lost-override"):
        check(case, 6, 1, resources, writes[:3] + probe[:1] + ["clear", "stop"])
    for case in ("probe-error", "no-bind", "wrong-binding"):
        check(case, 7, 1, resources, writes[:3] + probe[:2] + ["clear", "stop"])
    for case in ("short-bind", "bound-root", "bound-extra", "bound-master-0",
                 "bound-master-1", "unbind", "still-bound", "clear", "sticky",
                 "after-master-0", "after-master-1", "after-chip"):
        check(case, len(first), 1, resources, first)
    check("stop", len(first), 1, resources, first, probes=1)
    partial = first + ["restart"] + probe[:2] + ["clear", "stop"]
    check("second-probe", len(partial), 2, resources, partial, probes=1)

    first = writes[:3] + ["preflight", "stop"]
    second = first + ["restart", "preflight", "stop"]
    for case in ("ok", "no-msi-dir"):
        check(case, len(second), binary=attach, expected=second, probes=2)
    for case in ("no-lo", "no-phy-class", "already-up", "master-0", "master-1", "client"):
        check(case, 4, 1, attach)
    for case in ("denied", "short-attach", "kept-client", "kept-root", "kept-driver",
                 "live-msi", "phy", "station", "bridge-master", "endpoint-master"):
        check(case, len(first), 1, attach, first)
    for case in ("second-denied", "second-msi", "second-phy"):
        check(case, len(second), 2, attach, second, probes=1)
    check("stop", len(first), 1, attach, first, probes=1)

    first = writes[:3] + ["US", "stop", "stop"]
    second = first + ["restart", "US", "stop", "stop"]
    check("ok", len(second), binary=radio, expected=second, probes=2)
    for case in ("no-lo", "no-phy-class", "already-up", "client"):
        check(case, 4, 1, radio)
    for case in ("denied", "short-start"):
        check(case, len(first) - 1, 1, radio, first)
    for case in ("up", "wrong-binding", "no-phy", "bad-flags", "no-flags", "stop-error",
                 "short-stop", "kept-client", "kept-driver", "station", "endpoint-master"):
        check(case, len(first), 1, radio, first)
    for case in ("second-stop", "second-up", "second-denied"):
        check(case, len(second) - (case == "second-denied"), 2, radio, second, probes=1)
    check("stop", len(first), 1, radio, first, probes=1)

    repeated = first + 7 * ["restart", "US", "stop", "stop"]
    check("ok", len(repeated), binary=repeat, expected=repeated, probes=8)
    check("late-stop", len(first) + 5 * 4, 6, repeat, repeated, probes=6)
    check("late-stale", len(first) + 6 * 4, 7, repeat, repeated, probes=7)
    check("last-release", len(repeated), 8, repeat, repeated, probes=7)
    check("excess", len(repeated), 9, repeat, repeated, probes=8)

print("RAM WLAN checks passed link, DMA, attachment, eight radio cycles and failed cleanup.")

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay evdev taps and exercise the RAM profile against a private sysfs tree."""
from pathlib import Path
import subprocess
import tempfile


SOURCE = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
PROGRAM = r"""
#include <assert.h>
#include <fcntl.h>
#include <linux/input.h>
#include <poll.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>
#include <dirent.h>

static int logfd = STDOUT_FILENO;
static const char *fault, *stream;
static long clock_ms = 7000;
static bool armed, unbound;
#define is(s) (!strcmp(fault, (s)))
static long now_ms(void) { return clock_ms; }
static int time_left(void) { return is("watchdog") ? 44 : 56; }
static bool read_attr(const char *, const char *);
static bool write_attr(const char *, const char *);
static int input_ioctl(int, unsigned long, void *);
static int input_poll(struct pollfd *, int, int);
static ssize_t input_read(int, void *, size_t);

/* Regular files each contain one minor number. Never open host devices. */
static int input_stat(int fd, struct stat *st)
{
    unsigned char number;
    assert(pread(fd, &number, 1, 0) == 1);
    st->st_mode = S_IFCHR;
    st->st_rdev = makedev(13, number);
    return 0;
}
static const char *relative(const char *path)
{
    return path[0] == '/' ? path + 1 : path;
}
#define opendir(p) opendir(relative(p))
#define open(p, f) open(relative(p), f)
#define access(p, m) access(relative(p), m)
#define lstat(p, st) lstat(relative(p), st)
#define stat(p, st) stat(relative(p), st)
#define fstatat(d, p, st, f) fstatat(d, relative(p), st, f)
#define fstat input_stat
#define ioctl input_ioctl
#define read input_read
#define poll input_poll
#define usleep(n) ((void)0)
#define SHIBA_RAM_DISPLAY 1
#define SHIBA_RAM_SPI_HOST 1
#define SHIBA_RAM_ACPM_READ 1
#define SHIBA_RAM_ACPM_MFD 1
#define SHIBA_RAM_TOUCH_RAILS 1
#define SHIBA_RAM_TOUCH_PROVIDER 1
#define SHIBA_RAM_TOUCH_CONSUMER 1
#define SHIBA_RAM_TOUCH_RELEASE 1
#define SHIBA_RAM_TOUCH_IDENTITY 1
#define SHIBA_RAM_TOUCH_IRQ 1
#define SHIBA_RAM_TOUCH_INPUT 1
#define SHIBA_RAM_KEY_WAKE 1
#define SHIBA_PINCTRL 1
#define SHIBA_CORE_WATCHDOG 1
#define WDT ""
#define WAKES ""
#define TEST ""
#define check_pins(driver, n) true
#define check_display(n) true
#include "spi-host.h"
#include "side-keys.h"

static bool read_attr(const char *path, const char *value)
{
    assert(!strcmp(path, ACPM_ID));
    assert(!strcmp(value, unbound ? "off\n" : "match rails\n"));
    return unbound ? !is("rails-on") : !is("rails-off");
}
static bool write_attr(const char *path, const char *value)
{
    assert(!unbound && !strcmp(path, SPI_DRIVER "/unbind") && !strcmp(value, "spi23.0"));
    assert(fcntl(input_touch, F_GETFD) == -1 && fcntl(input_keys, F_GETFD) == -1);
    assert(!unlink(relative(SPI_DRIVER "/spi23.0")));
    if (!is("still-bound"))
        assert(!unlink("sys/bus/spi/devices/spi23.0/driver"));
    unbound = true;
    return true;
}
static void bit(unsigned char *bits, int code)
{
    bits[code / 8] |= 1U << (code % 8);
}
static int input_ioctl(int fd, unsigned long request, void *buf)
{
    unsigned int size = _IOC_SIZE(request);
    if (request == EVIOCGMTSLOTS(sizeof(int) * 11)) {
        int *slot = buf;
        assert(fd == input_touch && slot[0] == ABS_MT_TRACKING_ID);
        for (int i = 1; i <= 10; ++i)
            slot[i] = -1;
        if (is("held"))
            slot[10] = 20;
        return 0;
    }
    memset(buf, 0, size);
    if (request == EVIOCGABS(ABS_MT_SLOT)) {
        ((struct input_absinfo *)buf)->maximum = is("slots") ? 8 : 9;
        return 0;
    }
    if (request == EVIOCGBIT(EV_KEY, KEY_CNT / 8)) {
        if (fd == input_keys) {
            bit(buf, KEY_POWER);
            bit(buf, KEY_VOLUMEDOWN);
            if (!is("missing-key"))
                bit(buf, KEY_VOLUMEUP);
        } else if (!is("button"))
            bit(buf, BTN_TOUCH);
    } else if (request == EVIOCGBIT(EV_ABS, ABS_CNT / 8)) {
        bit(buf, ABS_MT_SLOT);
        bit(buf, ABS_MT_POSITION_X);
        bit(buf, ABS_MT_POSITION_Y);
        if (!is("axis"))
            bit(buf, ABS_MT_TRACKING_ID);
    } else if (request == EVIOCGNAME(sizeof(TOUCH_NAME) + 1)) {
        strcpy(buf, is("name") ? "goodix Berlin Capacitive TouchScreen" : TOUCH_NAME);
        return sizeof(TOUCH_NAME);
    } else {
        assert(request == EVIOCGKEY(KEY_CNT / 8));
        if (fd == input_touch && is("down"))
            bit(buf, BTN_TOUCH);
    }
    return size;
}
static int input_poll(struct pollfd *p, int count, int timeout)
{
    assert(count == 1 && p->events == POLLIN);
    if (timeout > 100) {
        assert(p->fd == input_touch && timeout <= 35000);
        armed = true;
    }
    p->revents = POLLIN;
    if (armed)
        return !!*stream;
    return p->fd == input_keys ? is("key-pending") : is("stale");
}
static ssize_t input_read(int fd, void *buf, size_t size)
{
    struct input_event *e = buf;
    assert(armed && fd == input_touch && size == sizeof(*e));
    e->type = EV_ABS;
    e->value = 1;
    switch (*stream++) {
    case 's': e->code = ABS_MT_SLOT; e->value = 9; break;
    case 'S': e->code = ABS_MT_SLOT; e->value = 10; break;
    case '+': e->code = ABS_MT_TRACKING_ID; e->value = 0; break;
    case '-': e->code = ABS_MT_TRACKING_ID; e->value = -1; break;
    case 'x': e->code = ABS_MT_POSITION_X; e->value = 12345; break;
    case 'y': e->code = ABS_MT_POSITION_Y; break;
    case 'X': e->code = ABS_X; break;
    case 'Y': e->code = ABS_Y; break;
    case 'p': e->type = EV_KEY; e->code = BTN_TOUCH; break;
    case 'r': e->type = EV_KEY; e->code = BTN_TOUCH; e->value = 0; break;
    case '!': e->type = EV_SYN; e->code = SYN_DROPPED; break;
    case '.': e->type = EV_SYN; e->code = SYN_REPORT; e->value = 0; break;
    default: assert(false);
    }
    if (is("late") && !*stream)
        clock_ms += 35000;
    return size;
}
int main(int argc, char **argv)
{
    assert(argc == 3);
    (void)check_side_keys;
    fault = argv[1];
    stream = argv[2];
    bool ok = !is("early");
    for (unsigned int step = 0; ok && step < 3; ++step)
        ok = check_spi_host(step);
    if (!touch_unbind())
        return 2;
    return ok ? 0 : 1;
}
"""


def check(exe, stream="+p.-r.", *, fault="", touch=0, reports=0):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        platform = root / "sys/bus/platform/drivers"
        host = platform / "exynos-usi/111d00c0.usi/111d0000.spi"
        bound = platform / "s3c64xx-spi/111d0000.spi"
        driver = root / "sys/bus/spi/drivers/goodix-berlin-spi"
        bus = root / "sys/bus/spi/devices"
        master = root / "sys/class/spi_master/spi23"
        target = master / "spi23.0"
        keys = platform / "gpio-keys/gpio_keys"
        events = root / "sys/class/input"
        chars = root / "sys/dev/char"
        dev = root / "dev/input"
        for path in (host, bound.parent, driver, bus, target, keys, events, chars, dev):
            path.mkdir(parents=True)
        bound.symlink_to(host)
        (master / "device").symlink_to(host)
        (driver / target.name).symlink_to(target)
        (bus / target.name).symlink_to(target)
        (target / "driver").symlink_to(driver)
        for number, parent in ((touch, target), (17 - touch, keys)):
            name = f"event{number}"
            event = parent / "input/input4" / name
            event.mkdir(parents=True)
            (event / "device").symlink_to(event.parent)
            wrong = fault == "wrong-parent" and parent == target
            (event.parent / "device").symlink_to(master if wrong else parent)
            (events / name).symlink_to(event)
            if fault == "extra" and parent == keys:
                (events / "event5").symlink_to(event)
            (chars / f"13:{64 + number}").symlink_to(event)
            (dev / name).write_bytes(bytes([64 + (17 - number if fault == "swapped" else number)]))
        result = subprocess.run([exe, fault, stream], cwd=root, capture_output=True,
                                text=True, timeout=5)
        cleanup = fault not in ("rails-on", "still-bound")
        assert result.returncode == (int(not reports) if cleanup else 2), (fault, result)
        assert ("input unbound\n" in result.stdout) == cleanup, result
        assert "12345" not in result.stdout
        if reports:
            assert "input ready step=2\n" in result.stdout
            assert f"input tap reports={reports} press=1 release=1\n" in result.stdout


with tempfile.TemporaryDirectory() as folder:
    executable = Path(folder) / "probe"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", SOURCE, "-x", "c", "-", "-o", executable],
                   input=PROGRAM, text=True, check=True)
    check(executable, reports=2)
    check(executable, "s+xypXY.x.-r.", touch=17, reports=3)
    check(executable, "+p." + "x." * 254 + "-r.", reports=256)
    for invalid in ("", "!", "S+p.-r.", "s+s+p.-r.", "+p!.-r.", "+p.", "+p.-r",
                    "+p.-r.+p.", "+p.s-r.", "+p.+.-r.", "+p.-.", "+.-r.", "-r.",
                    "+p." + "x." * 255 + "-r.", "+p." + "x" * 4096 + ".-r."):
        check(executable, invalid)
    for fault in ("early", "wrong-parent", "extra", "swapped", "name", "slots", "missing-key",
                  "button", "axis", "down", "held", "key-pending", "stale", "late", "watchdog",
                  "rails-off", "rails-on", "still-bound"):
        check(executable, fault=fault)
print("Passed Goodix evdev pairing, single-finger tap, deadline and unbind checks.")

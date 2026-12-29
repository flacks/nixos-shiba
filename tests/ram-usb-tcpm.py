#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the inherited TCPM handoff against private sysfs stand-ins."""
from pathlib import Path
import subprocess
import tempfile


source = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep"
init = (source / "init.c").read_text()
reader = init[init.index("static bool read_attr("):init.index("static bool write_attr(")]
model = r"""
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int logfd = STDOUT_FILENO;
static unsigned int writes, step;

static const char *local(const char *path)
{
    assert(!strncmp(path, "/sys/", 5) && !strstr(path, ".."));
    return path + 1;
}

/* The only two permitted writes, in order, both before the first sleep. */
static bool write_attr(const char *path, const char *value)
{
    assert(!step);
    if (!writes) {
        assert(!strcmp(path, "/sys/bus/i2c/devices/i2c-20/new_device"));
        assert(!strcmp(value, "shiba-tcpm 0x25\n"));
        if (rename("pending", "sys/bus/i2c/devices/20-0025"))
            return false;
    } else {
        assert(writes == 1 && !strcmp(path, "/sys/bus/i2c/devices/20-0025/arm"));
        assert(!strcmp(value, "arm\n"));
        if (rename("armed", "sys/bus/i2c/devices/20-0025/link"))
            return false;
    }
    writes++;
    return true;
}

#define SHIBA_RAM_USB_UDC 1
#define SHIBA_RAM_USB_RNDIS 1
#define SHIBA_RAM_USB_TCPM 1
#define UDC "/sys/class/udc/11210000.usb"
#define open(p, f) (assert((f) == O_RDONLY), open(local(p), f))
#define lstat(p, st) lstat(local(p), st)
""" + reader + r"""
#include "usb-tcpm.h"
int main(int argc, char **argv)
{
    for (step = 0; step < 7; ++step) {
        if (step == 3 && argc == 2)
            assert(!rename("replacement", local(argv[1])));
        if (!check_tcpm(step))
            return 1 + writes;
        assert(writes == 2);
    }
    return 0;
}
"""

bus = "/sys/bus/i2c/devices/i2c-20"
device = "/sys/bus/i2c/devices/20-0025"
udc = "/sys/class/udc/11210000.usb"
carrier = "/sys/class/net/usb0/carrier"
data = b"switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01\n"
new = b"new irq=96 enabled=0 threads=0 cc=0 power=0 errors=0 faulted=0\n"
armed = new.replace(b"new", b"armed").replace(b"enabled=0", b"enabled=1")
status = b"cc=0x13 power=0x0d detect=1 present=1\n"


def replay(*, irq=96, cc="13", change=None, after=None, prebound=False, writes=None):
    attrs = {
        carrier: b"1\n", udc + "/state": b"configured\n", udc + "/current_speed": b"high-speed\n",
        bus + "/name": b"zuma-hsi2c-adapter-only\n", "pending/name": b"shiba-tcpm\n",
        "pending/status": status.replace(b"13", cc.encode()), "pending/data_path": data,
        "pending/link": new.replace(b"96", str(irq).encode()), "armed": armed.replace(b"96", str(irq).encode()),
    }
    # A different IRQ with an otherwise indistinguishable owner must not pass.
    for number in (irq, irq + 1):
        prefix = f"/sys/kernel/irq/{number}/"
        attrs.update({prefix + "chip_name": b"gpa8\n", prefix + "hwirq": b"3\n",
                      prefix + "actions": b"shiba-max77759-alert\n"})
    if change:
        path, value = change
        assert path in attrs
        attrs[path] = value
    if after:
        attrs["replacement"] = after[1]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, value in attrs.items():
            if value is not None:
                path = root / name.lstrip("/")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value)
        if prebound:
            (root / device.lstrip("/")).symlink_to("missing")
        result = subprocess.run([exe, *([after[0]] if after else [])], cwd=root,
                                capture_output=True, text=True, timeout=3)
        assert result.returncode == (0 if writes is None else 1 + writes), result
        passed = 7 if writes is None else 3 if after else 0
        assert [line for line in result.stdout.splitlines() if "tcpm step=" in line] == [
            f"<5>shiba-ram-init: tcpm step={step} armed=1 irq={irq} cc=0x{cc}" for step in range(passed)
        ], result


with tempfile.TemporaryDirectory() as folder:
    exe = Path(folder) / "probe"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", source, "-x", "c", "-", "-o", exe],
                   input=model, text=True, check=True)
    replay()
    replay(irq=113, cc="1c")
    replay(prebound=True, writes=0)
    for path in (carrier, udc + "/state", udc + "/current_speed", bus + "/name"):
        replay(change=(path, b"wrong\n"), writes=0)
        replay(after=(path, b"wrong\n"), writes=2)
    for path in ("pending/name", "pending/link", "pending/status", "pending/data_path",
                 "/sys/kernel/irq/96/hwirq", "/sys/kernel/irq/96/chip_name", "/sys/kernel/irq/96/actions"):
        replay(change=(path, None), writes=1)
        replay(after=(path.replace("pending", device), b"wrong\n"), writes=2)
    for invalid in (b"0", b"-1", b"+96", b"096", b"2147483648", b"9" * 40, b"96a"):
        replay(change=("pending/link", new.replace(b"96", invalid)), writes=1)
    for invalid in (armed, new.rstrip(), new + b"\0", new.replace(b"enabled=0", b"enabled=1")):
        replay(change=("pending/link", invalid), writes=1)
    for invalid in (None, new, armed.replace(b"96", b"97"), armed.replace(b"armed", b"managing")):
        replay(change=("armed", invalid), writes=1 if invalid is None else 2)
    for name in (b"threads", b"cc", b"power", b"errors", b"faulted"):
        replay(change=("pending/link", new.replace(name + b"=0", name + b"=1")), writes=1)
        replay(after=(device + "/link", armed.replace(name + b"=0", name + b"=1")), writes=2)
    for name, good, fields in (("status", status, (b"0x13", b"0x0d", b"detect=1", b"present=1")),
                               ("data_path", data, (b"0x09", b"0x0a", b"0x81", b"0x01"))):
        for field in fields:
            bad = good.replace(field, field[:-1] + b"0")
            replay(change=("pending/" + name, bad), writes=1)
            replay(after=(device + "/" + name, bad), writes=2)
    replay(after=(device + "/status", status.replace(b"13", b"1c")), writes=2)
    replay(after=(device + "/link", armed.replace(b"96", b"97")), writes=2)
print("Passed simulated TCPM creation, guarded arming and inherited CC/IRQ checks across six sleeps.")

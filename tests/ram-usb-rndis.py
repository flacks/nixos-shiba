#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Test RAM RNDIS enumeration with private files and simulated network ioctls."""
from pathlib import Path
import runpy
import subprocess
import tempfile


udc = runpy.run_path(str(Path(__file__).with_name("ram-usb-udc.py")))
program = udc["headers"] + r"""
#include <arpa/inet.h>
#include <net/if.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/socket.h>

static const char *fault;
static bool mounted, bound, up;
static int echoes;
static long clock_ms;
static struct sockaddr_in address, mask;
static bool test(const char *name) { return !strcmp(fault, name); }
static long now_ms(void) { return clock_ms; }

static void put(const char *path, const char *value)
{
    FILE *file = fopen(local(path), "w");
    assert(file && fputs(value, file) >= 0 && !fclose(file));
}
static int delay(unsigned int us)
{
    assert(us == 10000 && ++waits <= 600);
    clock_ms += 10;
    if (deferred && waits == 599) {
        if (test("late"))
            clock_ms += 10;
        put("/sys/class/udc/11210000.usb/state", "configured\n");
    }
    return 0;
}
static int config_mount(const char *src, const char *dst, const char *fs,
                        unsigned long flags, const void *data)
{
    assert(!mounted && !strcmp(src, "configfs") && !strcmp(fs, src));
    assert(!strcmp(dst, "/config") && !data && flags == (MS_NODEV|MS_NOEXEC|MS_NOSUID));
    mounted = true;
    return test("mount") ? -1 : 0;
}
static int config_link(const char *src, const char *dst)
{
    char *function = realpath(local(src), NULL);
    assert(function && mounted && !bound);
    int rc = symlink(function, local(dst));
    free(function);
    return rc;
}
static bool write_attr(const char *path, const char *value)
{
    assert(mounted && !bound && !strncmp(path, "/config/usb_gadget/g1/", 22));
    put(path, value);
    if (!strcmp(path, "/config/usb_gadget/g1/UDC")) {
        assert(!strcmp(value, "11210000.usb\n"));
        if (test("bind"))
            return false;
        bound = true;
        assert(!rename("ready", "sys/class/udc/11210000.usb/gadget/driver"));
        put("/sys/class/udc/11210000.usb/function", "g1\n");
        put("/sys/class/udc/11210000.usb/current_speed", "high-speed\n");
        put("/sys/class/udc/11210000.usb/state", "configured\n");
    }
    return true;
}

static int net_socket(int family, int type, int protocol)
{
    assert(bound && family == AF_INET && type == (SOCK_DGRAM | SOCK_CLOEXEC) && !protocol);
    return dup(STDOUT_FILENO);
}
static int net_ioctl(int fd, unsigned long op, struct ifreq *req)
{
    assert(bound && fd >= 0 && !strcmp(req->ifr_name, "usb0"));
    switch (op) {
    case SIOCGIFFLAGS:
        req->ifr_flags = IFF_BROADCAST | (up && !(step == 3 && test("down")) ? IFF_UP : 0);
        break;
    case SIOCSIFFLAGS:
        assert(!up && req->ifr_flags == (IFF_BROADCAST | IFF_UP));
        assert(ntohl(address.sin_addr.s_addr) == 0xac105802 && ntohl(mask.sin_addr.s_addr) == 0xfffffffc);
        up = true;
        break;
    case SIOCSIFADDR:
    case SIOCSIFNETMASK:
        assert(!up && req->ifr_addr.sa_family == AF_INET);
        if (test("ioctl"))
            return -1;
        memcpy(op == SIOCSIFADDR ? &address : &mask, &req->ifr_addr, sizeof(address));
        break;
    case SIOCGIFADDR:
    case SIOCGIFNETMASK:
        memcpy(&req->ifr_addr, op == SIOCGIFADDR ? &address : &mask, sizeof(address));
        break;
    default:
        abort();
    }
    return 0;
}
#define mount config_mount
#define mkdir(p, mode) (assert(mounted && !bound && mode == 0700), access(p, F_OK))
#define symlink config_link
#define socket net_socket
#define ioctl net_ioctl
""" + udc["probe_source"] + r"""
static bool rndis_echo(unsigned int stage)
{
    assert(up && stage == (unsigned int)echoes && echoes++ == step);
    if (step == 3 && test("unplug"))
        put(UDC "/state", "not attached\n");
    if (step == 3 && test("carrier"))
        put("/sys/class/net/usb0/carrier", "0\n");
    return !(step == 3 && test("echo"));
}
int main(int argc, char **argv)
{
    assert(argc == 2);
    fault = argv[1];
    if (!rndis_start()) {
        assert(!test("prebound") || !mounted);
        return 1;
    }
    for (step = 0; step <= 6; step++) {
        waits = clock_ms = 0;
        deferred = test("slow") || (test("late") && step == 3);
        if (deferred)
            put(UDC "/state", "addressed\n");
        if (step == 3) {
            if (test("address")) address.sin_addr.s_addr = 0;
            if (test("mask")) mask.sin_addr.s_addr = 0;
            if (test("mac")) put(RNDIS_FUNCTION "/host_addr", RNDIS_DEVICE);
            if (test("function")) put(UDC "/function", "wrong\n");
            if (test("parent")) assert(!unlink("sys/class/net/usb0/device"));
            if (test("driver")) assert(!unlink("sys/class/udc/11210000.usb/gadget/driver"));
            if (test("net")) {
                assert(!rename("sys/class/net/usb0", "old"));
                assert(!rename("replacement", "sys/class/net/usb0"));
            }
        }
        if (!check_udc(step)) {
            if (deferred) assert(clock_ms == 6000);
            return 2;
        }
        assert(clock_ms == (deferred ? 5990 : 0));
    }
    assert(echoes == 7);
    return 0;
}
"""


def exercise(probe, root, fault, rc, count):
    _, _, _, _, gadget, *_ = udc["topology"](root)
    driver = root / "sys/bus/gadget/drivers/configfs-gadget.g1"
    driver.mkdir(parents=True)
    (root / "ready").symlink_to(driver)
    if fault == "prebound":
        (gadget / "driver").symlink_to(driver)
    for name in ("sys/class/net/usb0", "replacement"):
        net = root / name
        net.mkdir(parents=True)
        (net / "device").symlink_to(gadget)
        (net / "address").write_text("02:68:00:00:00:02\n")
        (net / "carrier").write_text("1\n")
    config = root / "config/usb_gadget/g1"
    for name in ("strings/0x409", "configs/c.1/strings/0x409", "functions/rndis.usb0", "os_desc"):
        (config / name).mkdir(parents=True)
    (config / "os_desc/use").write_text("1\n" if fault == "os_desc" else "0\n")
    (config / "functions/rndis.usb0/ifname").write_text("usb0\n")
    result = subprocess.run([probe, fault], cwd=root, capture_output=True, text=True, timeout=4)
    assert result.returncode == rc, result
    assert [s for s in result.stdout.splitlines() if "udc step=" in s] == [
        f"<5>shiba-ram-init: udc step={i} devices=1 bound=1 active=1" for i in range(count)
    ], result
    if not rc:
        assert (config / "idVendor").read_text() == "0x1d6b\n"
        assert (config / "idProduct").read_text() == "0x0104\n"
        assert (config / "functions/rndis.usb0/host_addr").read_text() == "02:68:00:00:00:01\n"
        assert (config / "functions/rndis.usb0/dev_addr").read_text() == "02:68:00:00:00:02\n"


with tempfile.TemporaryDirectory() as folder:
    executable = Path(folder) / "probe"
    udc["compile_probe"](executable, program, "-DSHIBA_RAM_USB_RNDIS=1")
    for status, markers, faults in (
        (0, 7, "normal slow"),
        (1, 0, "prebound mount os_desc bind ioctl"),
        (2, 3, "late down address mask mac function parent driver net"),
        (2, 4, "echo unplug carrier"),
    ):
        for name in faults.split():
            exercise(executable, Path(folder) / name, name, status, markers)
print("Passed RNDIS setup, identity, enumeration, address and echo checks at all seven checkpoints.")

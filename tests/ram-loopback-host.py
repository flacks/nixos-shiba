#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay the host UART follower and bulk helper without a USB device."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path, PurePosixPath
import runpy
import subprocess
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


tools = Path(__file__).resolve().parents[1] / "tools"
follow = runpy.run_path(str(tools / "shiba-ram-loopback.py"))["follow"]
port = "3-1.2"
command = ["sudo", "-n", "--", "/mock/echo"]
checkpoints = [f"shiba-ram-init: udc step={step} devices=1 bound=1 active=1\r\n".encode()
               for step in range(7)]
addresses = [b"42\n", b"42\n", b"43\n", b"44\n", b"45\n", b"46\n", b"47\n"]


def replay(lines=checkpoints, replies=addresses, *, appears=0, calls=7, passed=7, error=None):
    now = attempts = 0
    records = iter(lines)
    output = StringIO()

    class Interface(PurePosixPath):
        def is_dir(self):
            assert str(self) == f"/sys/bus/usb/devices/{port}/{port}:2.0"
            return now >= appears

    def sleep(seconds):
        nonlocal now
        assert seconds in (0.01, 0.08)
        now += seconds
        assert now < 241

    def invoke(argv, *, stdout, check, timeout):
        nonlocal attempts
        assert argv == [*command, port] and stdout == subprocess.PIPE and check
        assert timeout == 0.85 and now >= appears + 0.08
        reply = replies[attempts]
        attempts += 1
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(stdout=reply)

    fake = dict(Path=Interface, time=SimpleNamespace(monotonic=lambda: now, sleep=sleep),
                subprocess=SimpleNamespace(run=invoke, PIPE=subprocess.PIPE))
    with patch.dict(follow.__globals__, fake), redirect_stdout(output):
        try:
            follow(SimpleNamespace(readline=lambda: next(records, b"")), command, port)
        except SystemExit as exc:
            assert str(exc) == error, exc
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            assert type(exc) is error, exc
        else:
            assert error is None, error
    assert attempts == calls
    assert output.getvalue() == "".join(f"step={i} bytes=65536\n" for i in range(passed))


# Split a CRLF line across a temporary EOF, as can happen on a live capture.
replay([b"startup\n", checkpoints[0][:12], b"", checkpoints[0][12:], *checkpoints[1:]], appears=0.43)
for step in range(1, 7):
    invalid = addresses.copy()
    invalid[step] = b"43\n" if step == 1 else addresses[step - 1]
    replay(replies=invalid, calls=step + 1, passed=step, error="Unexpected USB enumeration sequence")
for wrong in (b"", b"0\n", b"001\n", b"1000\n", b"42", b"42\n43\n", b"42\nx"):
    replay(replies=[wrong], calls=1, passed=0, error="Invalid USB device number")
for failure in (subprocess.CalledProcessError(1, command), subprocess.TimeoutExpired(command, 0.85)):
    replay(replies=addresses[:3] + [failure], calls=4, passed=3, error=type(failure))
for wrong in (checkpoints[1], checkpoints[3], checkpoints[2].replace(b"bound=1", b"bound=0")):
    replay(checkpoints[:2] + [wrong], calls=2, passed=2, error="Unexpected USB checkpoint")
for last in (b"shiba-ram-init: result=fail\n", checkpoints[6].rstrip()):
    replay(checkpoints[:6] + [last], calls=6, passed=6, error="Missing loopback checkpoint")
replay(appears=0.45, calls=0, passed=0, error="Late loopback interface")
replay(appears=float("inf"), calls=0, passed=0, error="Loopback interface did not appear")


# Interpose on the real C helper. Every absolute path is checked and redirected
# into the private fixture, and no ioctl or entropy request reaches the host.
model = r"""
#include <assert.h>
#include <fcntl.h>
#include <linux/usbdevice_fs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

static int usb = -1, claims, blocks, transfers, released, addresses;
static unsigned char echo[4096];
#define fault(s) (!strcmp(getenv("FAULT"), (s)))

static int enter(const char *path)
{
    if (usb < 0) {
        assert(!strcmp(path, "/sys/bus/usb/devices/3-1.2"));
        return chdir("port");
    }
    assert(!strcmp(path, "3-1.2:2.0"));
    return chdir(path);
}

static int local_open(const char *path, int flags)
{
    if (*path == '/') {
        assert(!strcmp(path, "/dev/bus/usb/003/042") && flags == (O_RDWR | O_NOFOLLOW));
        assert(usb < 0);
        return usb = open("mock-device", flags);
    }
    assert(flags == O_RDONLY && !strstr(path, ".."));
    return open(path, flags);
}

static FILE *local_number(const char *path, const char *mode)
{
    assert(!strcmp(mode, "r") && (!strcmp(path, "devnum") || !strcmp(path, "busnum")));
    if (!strcmp(path, "devnum") && ++addresses == 2 && fault("replaced"))
        return fopen("changed", mode);
    return fopen(path, mode);
}

static int device_stat(int fd, struct stat *st)
{
    assert(fd == usb && fd >= 0);
    st->st_mode = fault("regular") ? S_IFREG : S_IFCHR;
    st->st_rdev = makedev(189, 297);
    return 0;
}

static ssize_t payload(void *data, size_t size, unsigned int flags)
{
    assert(claims == 1 && blocks * 2 == transfers && size == sizeof(echo) && !flags);
    memset(data, ++blocks, size);
    return fault("entropy") ? size - 1 : size;
}

static int mock_ioctl(int fd, unsigned long request, void *arg)
{
    assert(fd == usb && fd >= 0 && !released);
    if (request == USBDEVFS_DISCONNECT_CLAIM) {
        struct usbdevfs_disconnect_claim *claim = arg;
        assert(!claims++ && !claim->interface && addresses == 2);
        assert(claim->flags == USBDEVFS_DISCONNECT_CLAIM_IF_DRIVER);
        assert(!strcmp(claim->driver, "usbtest"));
        return fault("busy") ? -1 : 0;
    }
    assert(claims == 1);
    if (request == USBDEVFS_RELEASEINTERFACE) {
        assert(!*(unsigned int *)arg && blocks == 16 && transfers == 32);
        released++;
        return fault("release") ? -1 : 0;
    }
    assert(request == USBDEVFS_BULK);
    struct usbdevfs_bulktransfer *t = arg;
    assert(t->len == sizeof(echo) && t->timeout == 350 && t->data);
    if (transfers++ % 2 == 0) {
        assert(t->ep == 3 && blocks == (transfers + 1) / 2);
        memcpy(echo, t->data, sizeof(echo));
        if (fault("short-out"))
            return sizeof(echo) - 1;
    } else {
        assert(t->ep == 0x85);
        if (blocks == 16 && fault("wrong"))
            echo[4095] ^= 1;
        memcpy(t->data, echo, sizeof(echo));
        if (fault("short-in"))
            return sizeof(echo) - 1;
    }
    return sizeof(echo);
}

#define chdir enter
#define open local_open
#define fopen local_number
#define fstat device_stat
#define getrandom payload
#define ioctl mock_ioctl
#define main loopback
#include "shiba-ram-loopback.c"
#undef main
int main(int argc, char **argv)
{
    int result = loopback(argc, argv);
    assert(!result && released == 1);
    return result;
}
"""

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    exe = root / "probe"
    subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tools, "-x", "c", "-", "-o", exe],
                   input=model, text=True, check=True)

    def probe(fault="", expected="", args=(port,)):
        result = subprocess.run([exe, *args], cwd=root, env={**os.environ, "FAULT": fault},
                                text=True, capture_output=True, timeout=3)
        assert result.returncode == int(bool(expected)), result
        assert result.stdout == ("" if expected else "42\n"), result
        assert result.stderr == (f"loopback check failed at {expected}\n" if expected else ""), result

    for args in ((), ("../",), ("0-1",), ("3-1/2",), (port, port)):
        probe(expected="USB port", args=args)
    device = root / "port"
    interface = device / (port + ":2.0")
    interface.mkdir(parents=True)
    (device / "mock-device").touch()
    for name, value in dict(idVendor="0525", idProduct="a4a0", product="Gadget Zero",
                            serial="0123456789.0123456789.0123456789", speed="480",
                            bConfigurationValue="2", busnum="3", devnum="42", changed="43",
                            dev="189:297").items():
        (device / name).write_text(value + "\n")
    for name, value in dict(bInterfaceNumber="00", bInterfaceClass="ff", bNumEndpoints="02").items():
        (interface / name).write_text(value + "\n")
    for ep in ("03", "85"):
        endpoint = interface / ("ep_" + ep)
        endpoint.mkdir()
        (endpoint / "bEndpointAddress").write_text(ep + "\n")
        (endpoint / "type").write_text("Bulk\n")
        (endpoint / "wMaxPacketSize").write_text("0200\n")
    probe()
    for fault, expected in (("regular", "USB device"), ("replaced", "device identity"),
                            ("busy", "claim usbtest"), ("entropy", "payload"),
                            ("short-out", "bulk transfer"), ("short-in", "bulk transfer"),
                            ("wrong", "echo"), ("release", "release")):
        probe(fault, expected)
    for base, name in ((device, "idProduct"), (device, "bConfigurationValue"), (device, "dev"),
                       (interface, "bInterfaceClass"), (interface, "ep_85/type"),
                       (interface, "ep_03/wMaxPacketSize")):
        path = base / name
        good = path.read_bytes()
        path.write_text("bad\n")
        probe(expected=name)
        path.write_bytes(good)
    (interface / "ep_84").symlink_to(interface / "ep_85")
    probe(expected="ep_84/bEndpointAddress")
    (interface / "ep_84").unlink()
    (interface / "ep_86").symlink_to(interface / "ep_85")
    probe(expected="duplicate endpoint")
    (interface / "ep_86").unlink()
    (interface / "ep_85/bEndpointAddress").unlink()
    probe(expected="missing endpoint")
print("Passed UART timing, USB re-enumeration and simulated 64 KiB Gadget Zero echo checks.")

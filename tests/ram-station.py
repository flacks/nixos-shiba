#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the RAM station logic with fake tools and local datagram sockets only."""

from pathlib import Path
import subprocess
import sys
import tempfile


HEADER = Path(__file__).resolve().parents[1] / "pkgs/kernel-ram-sleep/station.h"

# Exercise real fork, exec, deadlines, datagram control, and process cleanup.
# Replace the network path with a socketpair that checks the selected endpoints.
MODEL = r"""
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static int logfd = STDERR_FILENO;
static int udp = -1, echo = -1;
static unsigned int count;
static const char *test;
#define IS(s) (!strcmp(test, s))

static long now_ms(void)
{
    struct timespec ts;
    assert(!clock_gettime(CLOCK_BOOTTIME, &ts));
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000;
}

static int test_socket(int family, int type, int proto)
{
    if (family == AF_INET) {
        int pair[2];
        assert(udp == -1 && !socketpair(AF_UNIX, type, proto, pair));
        echo = pair[1];
        return udp = pair[0];
    }
    assert(family == AF_UNIX);
    return socket(family, type, proto);
}

static int test_close(int fd)
{
    if (fd >= 0 && fd == udp) {
        assert(!close(echo));
        udp = echo = -1;
    }
    return close(fd);
}

static int device(int fd, int level, int opt, const char *name, size_t size)
{
    assert(fd == udp && level == SOL_SOCKET && opt == SO_BINDTODEVICE);
    assert(!strcmp(name, "wlan0") && size == 6);
    return IS("bind-failed") ? -1 : 0;
}

static int address(int fd, const void *addr, socklen_t len, bool peer)
{
    if (fd != udp) {
        const struct sockaddr *local = addr;
        assert(local->sa_family == AF_UNIX);
        return peer ? connect(fd, addr, len) : bind(fd, addr, len);
    }
    const struct sockaddr_in *ip = addr;
    assert(len == sizeof(*ip) && ip->sin_family == AF_INET);
    assert(ip->sin_addr.s_addr == inet_addr(peer ? "192.0.2.1" : "192.0.2.2"));
    assert(ip->sin_port == htons(peer ? 45454 : 0));
    return 0;
}

static ssize_t transmit(int fd, const void *data, size_t len, int flags)
{
    static unsigned char previous[1024];
    unsigned char reply[1025] = {0};
    if (fd != udp)
        return send(fd, data, len, flags);
    assert(len == 1024);
    if (IS("ok"))
        assert(memcmp(previous, data, len));
    memcpy(previous, data, len);
    memcpy(reply, data, len);
    if (IS("corrupt") || (IS("retry") && !count))
        reply[1023] ^= 1;
    len += IS("long-datagram");
    assert(send(echo, reply, len, flags) == (ssize_t)len);
    count++;
    return 1024;
}

#define socket test_socket
#define setsockopt device
#define connect(fd, addr, size) address(fd, addr, size, true)
#define bind(fd, addr, size) address(fd, addr, size, false)
#define send transmit
#define close test_close
#include "station.h"

int main(int argc, char **argv)
{
    assert(argc == 2);
    test = argv[1];
    /* Detect any helper inheriting a supervisor descriptor. */
    assert(dup2(STDERR_FILENO, 71) == 71);
    bool success = IS("ok") || IS("retry");
    assert(wlan_station(1) == success);
    if (success) {
        unsigned int cycles = IS("ok") ? 8 : 2;
        for (unsigned int i = 2; i <= cycles; i++)
            assert(wlan_station(i));
        assert(count == cycles * 8 + (unsigned int)IS("retry"));
    }
    assert(udp < 0 && echo < 0);
    assert(waitpid(-1, NULL, WNOHANG) == -1 && errno == ECHILD);
    return 0;
}
"""

TOOL = r"""
from pathlib import Path
import os
import signal
import socket
import sys

try:
    os.fstat(71)
except OSError:
    pass
else:
    raise AssertionError("Leaked supervisor fd")
test = Path("case").read_text()
tool = Path(sys.argv[0]).name
args = sys.argv[1:]
phy = Path("sys/class/net/wlan0/phy80211/index")
carrier = phy.parent.parent / "carrier"

def event(value):
    with open("events", "a") as log:
        print(value, file=log)

if tool == "ip":
    if args[:4] == ["link", "set", "dev", "wlan0"]:
        event(args[4])
        if args[4] == "down":
            phy.write_text(str(int(phy.read_text()) + 9) + "\n")
        elif test == "stale-carrier":
            carrier.write_text("1\n")
        elif test == "up-failed":
            sys.exit(1)
    else:
        assert args[0] == "addr" and args[2:] == ["192.0.2.2/30", "dev", "wlan0"]
        event(args[1])
        if test == "addr-failed" and args[1] == "add":
            sys.exit(1)
elif tool == "iw":
    assert args == ["reg", "get"]
    idx = phy.read_text().strip()
    event("country" + idx)
    print("global\ncountry US: DFS-FCC\n\nphy#100 (self-managed)\ncountry US: DFS-UNSET")
    print("phy#" + idx + ("" if test == "unmanaged" else " (self-managed)"))
    print("country CA: DFS-FCC" if test == "wrong" else "country US: DFS-FCC")
    if test == "duplicate":
        print("phy#" + idx)
    if test == "stale":
        phy.write_text("8\n")
else:
    assert tool == "wpa_supplicant"
    assert args == ["-qq", "-Dnl80211", "-i", "wlan0", "-c", "/station.conf"]
    event("start")

    def terminate(*_):
        event("exit")
        sys.exit(0)

    signal.signal(signal.SIGTERM, signal.SIG_IGN if test == "stuck" else terminate)
    control = Path("run/wpa/wlan0")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(str(control))
        try:
            carrier.write_text("1\n")
            disconnected = False
            while True:
                data, path = sock.recvfrom(4096)
                if data == b"STATUS" and disconnected:
                    event("status")
                    reply = {
                        "retry": b"wpa_state=INACTIVE\n",
                        "old-bssid": b"bssid=stale\nwpa_state=DISCONNECTED\n",
                        "connected": b"wpa_state=COMPLETED\n",
                        "ambiguous": b"wpa_state=DISCONNECTED\nwpa_state=COMPLETED\n",
                        "transient": b"wpa_state=SCANNING\n",
                    }.get(test, b"wpa_state=DISCONNECTED\n")
                elif data == b"STATUS":
                    state = b"SCANNING" if test == "incomplete" else b"COMPLETED"
                    freq = b"2412" if test == "freq" else b"2437"
                    reply = b"mode=station\nfreq=" + freq + b"\nwpa_state=" + state + b"\n"
                    if test == "two-freq":
                        reply += b"freq=2412\n"
                else:
                    assert data == b"DISCONNECT"
                    event("disconnect")
                    disconnected = True
                    if test != "sticky":
                        carrier.write_text("0\n")
                    reply = b"FAIL\n" if test == "rejected" else b"OK\n"
                try:
                    sock.sendto(reply, path)
                except FileNotFoundError:
                    # A client at its deadline may already have unlinked.
                    pass
        finally:
            control.unlink()
"""

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    (root / "run/wpa").mkdir(parents=True)
    (root / "bin").mkdir()
    for name in ("ip", "iw", "wpa_supplicant"):
        path = root / "bin" / name
        path.write_text(f"#!{sys.executable}\n" + TOOL)
        path.chmod(0o700)

    phy = root / "sys/class/net/wlan0/phy80211"
    phy.mkdir(parents=True)
    code = HEADER.read_text()
    for prefix in ("/sys/", "/bin/", "/run/"):
        code = code.replace('"' + prefix, '"' + prefix[1:])
    # Shorten timeouts that are deliberately hit during the negative tests.
    code = code.replace("+ 23000", "+ 1350").replace("+ 5000", "+ 500").replace(", 2200", ", 500")
    (root / "station.h").write_text(code)
    subprocess.run(["cc", "-Os", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", "model"], cwd=root,
                   text=True, input=MODEL, check=True)
    for case in ("ok", "retry", "up-failed", "stale-carrier", "duplicate", "wrong", "stale", "unmanaged",
                 "freq", "two-freq", "incomplete", "addr-failed", "bind-failed", "corrupt", "long-datagram",
                 "rejected", "sticky", "stuck", "old-bssid", "connected", "ambiguous", "transient"):
        # Each case models a fresh boot. SIGKILL can leave a socket inode.
        (root / "run/wpa/wlan0").unlink(missing_ok=True)
        (root / "case").write_text(case)
        (root / "events").write_text("")
        (phy / "index").write_text("1\n")
        (phy.parent / "carrier").write_text("0\n")
        result = subprocess.run(["./model", case], text=True, capture_output=True, timeout=15, cwd=root)
        events = (root / "events").read_text().splitlines()
        assert not result.returncode and not result.stdout, (case, events, result)
        assert events[-1] == "down" and not (root / "run/client").exists()
        if case in ("ok", "retry"):
            expected = ["up", "country1", "start", "add", "disconnect", "status", "del", "exit", "down"]
            cycles = 8 if case == "ok" else 2
            assert events == [x if x != "country1" else f"country{1 + 9 * n}"
                              for n in range(cycles) for x in expected]
            assert not result.stderr
        else:
            assert result.stderr.startswith("<5>shiba-ram-init: station failed cycle=1 stage=")
            if case == "rejected":
                assert result.stderr.endswith("stage=disconnect-command\n"), (case, result, events[-8:])
            if case in ("old-bssid", "connected", "ambiguous", "transient"):
                assert result.stderr.endswith("stage=disconnect-status\n"), (case, result, events[-8:])
            if case == "sticky":
                assert result.stderr.endswith("stage=disconnect-carrier\n"), (case, result, events[-8:])
            if case in ("up-failed", "stale-carrier", "duplicate", "wrong", "stale", "unmanaged"):
                assert "start" not in events
            elif case != "stuck":
                assert "exit" in events, (case, events, result)
            if "add" in events and case != "addr-failed":
                assert "del" in events

    # Profile 18 alone waits for the firmware's join completion. Use a
    # separate model to check cleanup on failure before DISCONNECT.
    subprocess.run(["cc", "-Os", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-DSHIBA_WLAN_INTERLEAVE", "-DSHIBA_WLAN_JOINED",
                    "-x", "c", "-", "-o", "joined"], cwd=root, text=True, input=MODEL, check=True)
    joined = root / "sys/kernel/shiba_wifi_joined"
    joined.parent.mkdir()
    for value in (None, "0\n", "2\n", "11\n", "1", "1\n"):
        if value is not None:
            joined.write_text(value)
        good = value == "1\n"
        case = "ok" if good else "pending"
        (root / "case").write_text(case)
        (root / "events").write_text("")
        (phy / "index").write_text("1\n")
        (phy.parent / "carrier").write_text("0\n")
        result = subprocess.run(["./joined", case], text=True, capture_output=True, timeout=15, cwd=root)
        events = (root / "events").read_text().splitlines()
        assert not result.returncode and not result.stdout, (value, events, result)
        assert events[-3:] == ["del", "exit", "down"] and not (root / "run/client").exists()
        if good:
            assert events.count("disconnect") == 8
            assert result.stderr.count("shiba-ram-init: joined cycle=") == 8
        else:
            assert "disconnect" not in events and "add" in events
            assert result.stderr.endswith("stage=firmware-join\n")

print("RAM station passed eight associations, echo validation, regulatory checks and failure cleanup.")

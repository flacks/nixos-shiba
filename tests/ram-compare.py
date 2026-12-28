#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the RAM client against the real echo service on loopback only."""

import contextlib
import io
from pathlib import Path
import re
import runpy
import socket
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PID1 = ROOT / "pkgs/kernel-ram-sleep"

MODEL = r"""
#define _GNU_SOURCE
#define SHIBA_WLAN_COMPARE
#define SHIBA_WLAN_REPEAT
#define SHIBA_WLAN_SPARE
#include <assert.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

static int logfd = STDERR_FILENO;
static int udp, tcp;
static unsigned int sent, total;
static bool initial, spare;
static const char *failure = "";
#define IS(s) (!strcmp(failure, s))

static long now_ms(void)
{
    struct timespec ts;
    assert(!clock_gettime(CLOCK_BOOTTIME, &ts));
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000;
}

static int device(int fd, int level, int opt, const char *name, size_t size)
{
    assert(fd >= 0 && level == SOL_SOCKET && opt == SO_BINDTODEVICE);
    assert(!strcmp(name, "wlan0") && size == 6);
    return 0;
}

static int observer(const char *path, int flags)
{
    spare = !strcmp(path, "/proc/shiba_spare");
    assert(spare || !strcmp(path, "/proc/shiba_skb_path"));
    assert(flags == (O_RDONLY | O_CLOEXEC | O_NOFOLLOW));
    if (spare)
        return open("/dev/null", flags);
    initial = true;
    sent = 0;
    return open("/dev/null", flags);
}

static ssize_t snapshot(int fd, void *buf, size_t size)
{
    if (spare) {
        unsigned int n = total / 16384;
        return snprintf(buf, size, "saved=%u checked=%u flush=%u objects=%u bad=%d\n",
                        3*n, 2*n, IS("missed") ? 4*n : n,
                        IS("short") ? n-1 : 12*n, IS("mismatch"));
    }
    assert(fd >= 0 && sent == (initial ? 0U : 8192U));
    unsigned int direct = sent / 2, empty = sent / 4;
    if (initial && IS("dirty"))
        direct++;
    if (!initial && IS("lost"))
        direct--;
    unsigned int all_direct = total / 2;
    if (!initial && IS("global"))
        all_direct--;
    initial = false;
    return snprintf(buf, size,
                    "all direct=%u empty=%u fallback=%u other=0 miss=0 bad=%d\n"
                    "task direct=%u empty=%u fallback=%u other=0 miss=0 bad=0\n",
                    all_direct, total / 4, total / 4, IS("bad"), direct, empty, sent / 4);
}

static ssize_t check_send(int fd, const struct msghdr *msg, int flags)
{
    assert(msg->msg_iovlen == 1 && msg->msg_iov[0].iov_len == 1500);
    unsigned char *data = msg->msg_iov[0].iov_base;
    assert(sent < 8192);
    for (int i = 0; i < 1500; i += 260) {
        assert(!data[i] && !data[i+1] && data[i+2] == (sent >> 8) && data[i+3] == (sent & 255));
        assert(data[i+4] == 0 && data[i+5] == 1);
    }
    sent++;
    total++;
    ssize_t n = sendmsg(fd, msg, flags);
    if (IS("corrupt"))
        data[1499] ^= 1;
    return n;
}

#define setsockopt device
#include "station.h"

int main(int argc, char **argv)
{
    (void)wlan_station;
    assert(argc == 3);
    udp = atoi(argv[1]);
    tcp = atoi(argv[2]);
    assert(compare_sockets(0));
    for (unsigned int cycle = 1; cycle <= 8; cycle++) {
        long end = now_ms() + 5000;
        assert(station_echo(end));
        assert(compare_sockets(cycle));
        assert(compare_tcp(cycle, end));
    }
    assert(compare_sockets(9) && total == 20 * 8192);
    failure = "mismatch";
    assert(!compare_spare(1));
    failure = "missed";
    assert(!compare_spare(1));
    failure = "short";
    assert(!compare_spare(1));
    failure = "";
    logfd = open("/dev/null", O_WRONLY);
    assert(logfd >= 0 && compare_spare(0) && !compare_spare(9));

    const char *cases[] = { "dirty", "lost", "global", "bad", "corrupt", NULL };
    for (int i = 0; cases[i]; i++) {
        failure = cases[i];
        assert(!compare_sockets(0));
    }
    int pair[2];
    unsigned long long bytes;
    unsigned char data[TCP_BLOCK] = { 0 };
    assert(!socketpair(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK, 0, pair));
    assert(!compare_stream(pair[0], false, &bytes, now_ms() + 10));
    data[TCP_BLOCK-1] = 1;
    assert(send(pair[1], data, sizeof(data), 0) == sizeof(data));
    assert(!compare_stream(pair[0], false, &bytes, now_ms() + 100));
    return 0;
}
"""


ports = {}
send_limits = []


class Loopback(socket.socket):
    def setsockopt(self, level, option, value):
        if option == socket.SO_BINDTODEVICE:
            assert level == socket.SOL_SOCKET and value == b"lab\0"
        else:
            if option == socket.SO_SNDBUF:
                assert level == socket.SOL_SOCKET and self.getpeername()[0] == "127.0.0.1"
                send_limits.append(value)
            super().setsockopt(level, option, value)

    def bind(self, address):
        ip, port = address
        assert ip == "192.0.2.1" and port in (45454, 45455)
        super().bind(("127.0.0.1", 0))
        ports[port] = self.getsockname()[1]


# Preserve the wire format and byte counts but shorten the timed intervals.
service = (ROOT / "tools/shiba-ram-echo.py").read_text()
ap = {"__name__": "simulation"}
exec(service.replace('"192.0.2.2"', '"127.0.0.1"').replace("start + 4", "start + 0.05"), ap)
ap["check_ap"] = lambda dev: None

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    station = (PID1 / "station.h").read_text()
    station = station.replace('"192.0.2.1"', '"127.0.0.1"').replace('"192.0.2.2"', '"127.0.0.1"')
    (root / "station.h").write_text(station.replace("htons(45454)", "htons(udp)"))
    compare = (PID1 / "compare.h").read_text()
    compare = compare.replace("htons(45455)", "htons(tcp)")
    compare = compare.replace("+ 4000", "+ 50").replace("< 4000", "< 50").replace("< 3900", "< 20")
    compare = compare.replace("open(", "observer(").replace("read(", "snapshot(")
    (root / "compare.h").write_text(compare.replace("sendmsg(", "check_send("))
    subprocess.run(["cc", "-Os", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", "model"],
                   input=MODEL, text=True, cwd=root, check=True)
    ready = threading.Event()
    stop = threading.Event()
    counts = []
    log = io.StringIO()

    def serve():
        counts.append(ap["serve"]("lab", ready.set, stop.is_set, compare=True))

    with patch("socket.socket", Loopback), contextlib.redirect_stdout(log):
        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            assert ready.wait(2)
            result = subprocess.run(["./model", str(ports[45454]), str(ports[45455])],
                                    cwd=root, text=True, capture_output=True, timeout=25)
        finally:
            stop.set()
            thread.join(2)
    assert result.returncode == 0 and not result.stdout, result
    assert counts == [64]
    assert send_limits == [4 * 32768] * 8
    lines = result.stderr.splitlines()
    expected = []
    rows = []
    for cycle in range(10):
        for depth in (1, 32):
            n = 2 * cycle + (1 if depth == 1 else 2)
            assert lines.pop(0) == (
                f"<5>shiba-ram-init: unix cycle={cycle} depth={depth} sendmsg=8192 "
                f"direct=4096 empty=2048 fallback=2048 all_direct={4096*n} "
                f"all_empty={2048*n} all_fallback={2048*n}")
        n = cycle + 1
        assert lines.pop(0) == (f"<5>shiba-ram-init: spare cycle={cycle} saved={3*n} "
                                f"checked={2*n} flush={n} objects={12*n} bad=0")
        if 1 <= cycle <= 8:
            match = re.fullmatch(
                rf"<5>shiba-ram-init: tcp cycle={cycle} out_bytes=(\d+) out_kbps=[1-9]\d* "
                r"in_bytes=(\d+) in_kbps=[1-9]\d*", lines.pop(0))
            assert match
            out, incoming = map(int, match.groups())
            assert out and incoming and out % 32768 == incoming % 32768 == 0
            expected.append(f"TCP cycle={cycle} out_bytes={out} in_bytes={incoming}")
            rows.append(dict(cycle=cycle, out_bytes=out, in_bytes=incoming))
    assert not lines and log.getvalue().splitlines() == expected
    check_peer = runpy.run_path(str(ROOT / "tests/ram-sleep.py"))["check_peer"]
    report = {"tcp_samples": rows}
    peer = "Ready\n" + log.getvalue() + "Unique UDP requests 64\n"
    check_peer(report, peer)
    for bad in (peer.replace("requests 64", "requests 63"), peer.replace("out_bytes=", "out_bytes=9"),
                peer.replace("cycle=2", "cycle=1"), peer + "extra\n"):
        try:
            check_peer(report, bad)
        except ValueError:
            continue
        raise AssertionError("Invalid AP report accepted")

for block in [bytes(32768), b"\x00\x00\x00\x02" * 8192, bytes(32767) + b"x", b""]:
    tx, rx = socket.socketpair()
    with tx, rx:
        tx.sendall(block)
        tx.shutdown(socket.SHUT_WR)
        try:
            ap["stream"](rx, False, time.monotonic() + 1)
        except ValueError:
            continue
        raise AssertionError("Invalid client data accepted")

print("RAM comparison passed 20 local workloads, 10 spare samples, eight UDP/TCP cycles and negative controls.")

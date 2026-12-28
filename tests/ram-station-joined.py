#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the read-only SET_SSID gate on top of the RAM departure patch."""

import os
from pathlib import Path
import resource
import runpy
import shlex
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
DEPART = runpy.run_path(str(HERE / "ram-station-depart.py"))
PATCH = HERE.parent / "pkgs/bcm4398/shiba-ram-joined.patch"

MODEL = r"""
struct kobject;
struct kobj_attribute;
static struct net_device *station;
static int refs, claim;
static bool admin, teardown;
#define SHIBA_RADIO_LIVE 2
#define capable(cap) admin
#define atomic_read_acquire(p) (teardown && refs ? 1 : claim)
#define dev_get_by_name(ns, name) get_netdev(name)
#define sysfs_emit(buf, ...) snprintf(buf, 8, __VA_ARGS__)

static struct net_device *get_netdev(const char *name)
{
    assert(!strcmp(name, "wlan0") && !refs);
    if (station)
        refs++;
    return station;
}

static void dev_put(struct net_device *dev)
{
    assert(refs == 1 && dev == station);
    refs--;
}

#include "show.h"

static int read_joined(void)
{
    char buf[8] = "private";
    ssize_t n = shiba_joined_show(NULL, NULL, buf);
    assert(!refs);
    if (n < 0) {
        assert(!strcmp(buf, "private"));
        return n;
    }
    assert(n == 2 && (!strcmp(buf, "1\n") || !strcmp(buf, "0\n")));
    return buf[0] - '0';
}

static void *join(void *dev)
{
    set_ssid(dev, 0);
    return NULL;
}

int main(void)
{
    /* Validate that the original recorder and its protocol are intact. */
    assert(!prior_checks());

    assert(read_joined() == -EPERM);
    admin = true;
    station = &sta;
    assert(read_joined() == -EIO);
    claim = 1;
    assert(read_joined() == -EIO);
    claim = SHIBA_RADIO_LIVE;
    station = NULL;
    assert(read_joined() == -EIO);
    station = &sta;

    for (int i = 0; i < 8; i++) {
        pthread_t thread;
        assert(read_joined() == 0);
        assert(!pthread_create(&thread, NULL, join, &sta));
        int snapshot = read_joined();
        assert(snapshot == 0 || snapshot == 1);
        assert(!pthread_join(thread, NULL));
        assert(read_joined() == 1);
        station = &other;
        assert(read_joined() == -EIO);
        station = &sta;
        teardown = true;
        assert(read_joined() == -EIO);
        teardown = false;
        assert(read_joined() == 1);
        shiba_depart_closing();
        assert(read_joined() == -EIO);
        begin(); returned(); indication(&sta);
        assert(read_joined() == -EIO);
        claim = 1;
        finish();
        assert(read_joined() == -EIO);
        claim = SHIBA_RADIO_LIVE;
    }
    /* A failed, duplicate, foreign or late SET_SSID must not open the gate. */
    set_ssid(&sta, 4);
    assert(read_joined() == -EIO);
    shiba_depart_report();
    set_ssid(&sta, 0); set_ssid(&sta, 0);
    assert(read_joined() == -EIO);
    shiba_depart_report();
    set_ssid(&other, 0);
    assert(read_joined() == -EIO);
    shiba_depart_report();
    begin(); set_ssid(&sta, 0);
    assert(read_joined() == -EIO);
    shiba_depart_report();
    assert(read_joined() == 0);
    return 0;
}
"""


def main(driver):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ("wl_cfg80211.c", "wl_cfg80211.h", "dhd_linux.c"):
            (work / name).write_bytes((driver / name).read_bytes())
        for patch in (DEPART["PATCH"], PATCH):
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1"], cwd=work, check=True,
                           input=patch.read_bytes(), stdout=subprocess.DEVNULL)
        (work / "recorder.h").write_text(DEPART["recorder"](work))
        cfg = (work / "wl_cfg80211.c").read_text()
        disconnect = cfg.split("\nwl_cfg80211_disconnect(", 1)[1].split("\n}", 1)[0]
        assert disconnect.index("shiba_depart_closing();") < disconnect.index(
            "wl_set_drv_status(cfg, DISCONNECTING, dev);") < disconnect.index("DEPART_CALL")
        linux = (work / "dhd_linux.c").read_text()
        assert "__ATTR(shiba_wifi_joined, 0400, shiba_joined_show, NULL)" in linux
        assert "return sysfs_create_files(kernel_kobj, shiba_wifi_attrs);" in linux
        assert "&shiba_joined_attr.attr,\n\t&shiba_activate_attr.attr,\n\tNULL," in linux
        start = linux.index("static ssize_t shiba_joined_show(")
        (work / "show.h").write_text(linux[start:linux.index("\n}", start) + 2])
        program = "#include <errno.h>\n" + DEPART["MODEL"].replace("int main(void)", "static int prior_checks(void)")
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run(cc + ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2", "-pthread",
                             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=all",
                             "-x", "c", "-", "-o", "model"], cwd=work, input=program + MODEL,
                       text=True, check=True)
        result = subprocess.run(["./model"], cwd=work, text=True, capture_output=True, timeout=5, check=True)
        assert not result.stderr
        lines = result.stdout.splitlines()
        DEPART["verify"](lines[:-12])
        assert all(line.endswith(" rc=0 bad=0") for line in lines[-12:-4])
        assert all(line.endswith(" bad=1") for line in lines[-4:])
    print("RAM station SET_SSID gate passed eight radio lifetimes, races, refusals and prior recorder checks.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

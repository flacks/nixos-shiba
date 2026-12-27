#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the station carrier helper and the actual disconnect macro on a host."""

from pathlib import Path
import subprocess
import sys
import tempfile


source = Path(sys.argv[1])
header = (source / "wl_cfg80211.h").read_text()
start = header.index("static inline void shiba_sta_carrier(")
end = header.index("#elif", start)
linux = (source / "dhd_linux.c").read_text()
connect = (source / "wl_cfg80211.c").read_text()
assert "if (ifidx == 0)\n\t\tnetif_carrier_off(net);\n\terr = dhd_register_net(" in linux
assert "ifidx = dhd_net2idx(dhd, net);\n\tif (ifidx == 0)\n\t\tnetif_carrier_off(net);" in linux
assert ("shiba_sta_carrier(ndev, status == WLAN_STATUS_SUCCESS);\n"
        "\tcfg80211_connect_done(ndev," in connect)
model = """
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#define NL80211_IFTYPE_STATION 2
struct wireless_dev { int iftype; };
struct net_device { struct wireless_dev *ieee80211_ptr; bool up; bool carrier; };
static bool netif_running(struct net_device *d) { return d->up; }
static void netif_carrier_on(struct net_device *d) { d->carrier = true; }
static void netif_carrier_off(struct net_device *d) { d->carrier = false; }
static int disconnects;
#define cfg80211_disconnected(d, r, i, l, g, f) do { assert(!(d)->carrier); disconnects++; } while (0)
""" + header[start:end] + """
int main(void)
{
    struct wireless_dev w = { NL80211_IFTYPE_STATION };
    struct net_device dev = { &w, false, false };
    shiba_sta_carrier(&dev, true);
    assert(!dev.carrier);
    dev.up = true;
    for (int cycle = 0; cycle < 2; cycle++) {
        shiba_sta_carrier(&dev, true);
        assert(dev.carrier);
        CFG80211_DISCONNECTED(&dev, 0, NULL, 0, true, 0);
        assert(!dev.carrier && disconnects == cycle + 1);
    }
    shiba_sta_carrier(&dev, false);
    assert(!dev.carrier);
    w.iftype = 3;
    shiba_sta_carrier(&dev, true);
    assert(!dev.carrier);
    dev.ieee80211_ptr = NULL;
    shiba_sta_carrier(&dev, true);
    assert(!dev.carrier);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "carrier"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", binary],
                   input=model, text=True, check=True)
    subprocess.run([binary], check=True)
print("Station carrier tracking passed connect, disconnect, failure and interface guards.")

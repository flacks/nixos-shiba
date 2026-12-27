#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the patched DHD preflight sysfs handler on the host."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT 1
#define BUILD_BUG_ON(c) _Static_assert(!(c), #c)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define ARRAY_SIZE(x) ((int)(sizeof(x) / sizeof(*(x))))
#define capable(x) authorized
#define sysfs_streq(x, y) (!strcmp((x), (y)))
#define shiba_country_input(x, y) false

typedef int atomic_t;
#define ATOMIC_INIT(x) (x)
#define atomic_set(p, v) (*(p) = (v))
#define atomic_set_release(p, v) atomic_set(p, v)

static int atomic_cmpxchg(int *p, int from, int to)
{
    int old = *p;
    if (old == from)
        *p = to;
    return old;
}

struct firmware;
struct kobject;
struct kobj_attribute;
struct pci_bus { bool self; };
struct pci_dev {
    bool dev, driver, msi_cap, enabled, drvdata;
    struct pci_bus *bus;
};
static struct pci_bus bus = { .self = true };
static struct pci_dev ep = { .dev = true, .msi_cap = true, .bus = &bus };
static struct { char country_abbrev[2], ccode[2]; int rev; } shiba_requested_country;
static struct { const char *name; } shiba_files[] = {{"never"}};
static void *g_dhd_pub;
static int dhd_found, attempts, references;
static bool authorized, released, dhd_pm_notifier_registered, cfg;

#define pci_get_device(x, y, z) (references++, &ep)
#define pci_dev_put(x) (references--)
#define pci_get_drvdata(p) ((p)->drvdata)
#define pci_is_enabled(p) ((p)->enabled)
#define device_is_registered(d) (*(d))
#define pci_is_pcie(x) true
#define pci_msi_enabled() true
#define pci_device_is_present(x) true
#define shiba_get_file(x, y, z) ((void)(z), assert(!"firmware requested"), -1)
#define release_firmware(x) assert(!"firmware released")
#define shiba_failure(m) ((void)0)
#define shiba_status(m) ((void)0)
#define shiba_wlan_client_released() released
#define wl_cfg80211_get_bcmcfg() cfg

static int _dhd_module_init(void);
#include "activation.h"

enum fault {
    CLEAN, NO_RELEASE, DRIVER_BOUND, ENABLED, DRVDATA, STALE_PUB,
    RETAINED_UNIT, NOTIFIER, WIPHY, UNEXPECTED_BIND,
};
static enum fault fault;

static int _dhd_module_init(void)
{
    attempts++;
    assert(dhd_shiba_can_probe(&ep));
    assert(shiba_activate(NULL, NULL, "preflight", 9) == -EALREADY);
    released = fault != NO_RELEASE;
    ep.driver = fault == DRIVER_BOUND;
    ep.enabled = fault == ENABLED;
    ep.drvdata = fault == DRVDATA;
    g_dhd_pub = fault == STALE_PUB ? &ep : NULL;
    dhd_found = fault == RETAINED_UNIT;
    dhd_pm_notifier_registered = fault == NOTIFIER;
    cfg = fault == WIPHY;
    return fault == UNEXPECTED_BIND ? 0 : -ENODEV;
}

static ssize_t trigger(const char *s)
{
    ssize_t result = shiba_activate(NULL, NULL, s, strlen(s));
    assert(!references && !dhd_shiba_can_probe(&ep));
    return result;
}

#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH
static void test_free(void)
{
    enum { DHD_ATTACH_STATE_DONE = 1 };
    static struct instance { unsigned int dhd_state; } instance, *dhd = &instance;
    void *dhdp = dhd;

    for (int done = 0; done <= 1; done++) {
        dhd->dhd_state = done;
        dhd_found = done;
        g_dhd_pub = dhdp;
        #include "release.h"
        assert(!g_dhd_pub && !dhd_found);
    }
}
#endif

int main(void)
{
    assert(trigger("preflight") == -EPERM);
    authorized = true;
    assert(trigger("US") == -EINVAL);
    assert(trigger("1") == -EINVAL);
    ep.dev = false;
    assert(trigger("preflight") == -ENODEV);
    ep.dev = true;
    assert(trigger("preflight") == 9 && attempts == 1);
    assert(trigger("preflight") == -EALREADY && attempts == 1);
    released = false; /* Only the host can clear this at re-enumeration. */
#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH
    assert(trigger("preflight") == 9 && attempts == 2);
    assert(trigger("preflight") == -EALREADY && attempts == 2);
    test_free();
    for (fault = NO_RELEASE; fault <= UNEXPECTED_BIND; fault++) {
        released = false;
        attempts = 0;
        shiba_claimed = 0;
        ep.driver = false;
        assert(trigger("preflight") == -EIO && attempts == 1);
        released = false;
        assert(trigger("preflight") == -EALREADY && attempts == 1);
    }
    puts("RAM DHD passed two preflights, stale and recursive requests and nine failed unwinds.");
#else
    assert(trigger("preflight") == -EALREADY && attempts == 1);
    puts("Regular DHD preflight remained single-use.");
#endif
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path, help="Patched bcm4398 directory in the RAM kernel build")
    source = (parser.parse_args().driver / "dhd_linux.c").read_text()
    begin = source.index("static struct pci_dev *shiba_target;")
    end = source.index("static struct kobj_attribute shiba_activate_attr", begin)
    release = source.index("#ifdef CONFIG_SHIBA_RAM_WLAN_ATTACH", source.index("\ndhd_free("))
    released = source.index("\n#endif", release) + len("\n#endif")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "activation.h").write_text(source[begin:end])
        (work / "release.h").write_text(source[release:released] + "\n")
        (work / "model.c").write_text(MODEL)
        for defines in ([], ["-DCONFIG_SHIBA_RAM_WLAN_ATTACH=1"]):
            subprocess.run(cc + flags + defines + ["model.c", "-o", "model"], cwd=work, check=True)
            subprocess.run(["./model"], cwd=work, check=True)


if __name__ == "__main__":
    main()

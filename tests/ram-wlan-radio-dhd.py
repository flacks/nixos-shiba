#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the RAM and awake DHD activation, IRQ and stop paths against a host model."""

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

#define IS_ENABLED(x) (x##_VALUE)
#define CONFIG_SHIBA_WLAN_CLIENT_PREFLIGHT_VALUE 0
#define BUILD_BUG_ON(c) _Static_assert(!(c), #c)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define ARRAY_SIZE(x) ((int)(sizeof(x) / sizeof(*(x))))
#define capable(x) authorized
#define sysfs_streq(x, y) (!strcmp((x), (y)))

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

struct firmware { int dummy; };
struct kobject;
struct kobj_attribute;
struct net_device { bool running; };
struct pci_bus { bool self; };
struct pci_dev {
    bool dev, driver, msi_cap, enabled, drvdata;
    struct pci_bus *bus;
};
static struct pci_bus bus = { .self = true };
static struct pci_dev ep = { .dev = true, .msi_cap = true, .bus = &bus };
static struct net_device station;
static struct { char country_abbrev[2], ccode[2]; int rev; } shiba_requested_country;
static struct { const char *name; } shiba_files[] = {{"one"}, {"two"}};
static void *g_dhd_pub;
static int dhd_found, attempts, cleanups, references, files, netrefs, irqs;
static bool authorized, released, client_notifier, cfg, notifier, dispatch;
enum fault {
    CLEAN, NO_FILE, PROBE, REGISTER, NO_STATION, NO_DRIVER, NO_DATA, NO_ENABLE,
    PRE_RELEASED, UNREGISTER, NO_RELEASE, DRIVER_BOUND,
    ENABLED, DRVDATA, STALE_PUB, RETAINED_UNIT, NOTIFIER, WIPHY,
};
static enum fault fault;

#define pci_get_device(x, y, z) (references++, &ep)
#define pci_dev_put(x) (references--)
#define pci_get_drvdata(p) ((p)->drvdata)
#define pci_is_enabled(p) ((p)->enabled)
#define device_is_registered(d) (*(d))
#define pci_is_pcie(x) true
#define pci_msi_enabled() true
#define pci_device_is_present(x) true
#define dev_get_by_name(x, name) (fault == NO_STATION ? NULL : (netrefs++, &station))
#define dev_put(net) (netrefs--)
#define netif_running(net) ((net)->running)
#define shiba_failure(m) ((void)0)
#define shiba_status(m) ((void)0)
#define shiba_wlan_client_released() released
#define wl_cfg80211_get_bcmcfg() cfg
#define register_reboot_notifier(n) (fault == REGISTER ? -EIO : (notifier = true, 0))
#define unregister_reboot_notifier(n) (fault == UNREGISTER ? -EIO : (notifier = false, 0))
#define dhd_create_to_notifier_skt() assert(!"unexpected netlink setup")
#define POWERUP_MAX_RETRY 0
#define DHD_PRINT(m) ((void)0)
#define DHD_ERROR(m) ((void)0)
#define dhd_download_fw_on_driverload true
#define TRUE true
static bool dhd_driver_init_done;
static char firmware_path[1], fw_bak_path[1], nvram_path[1], nv_bak_path[1];
#define strlcpy(dst, src, n) memcpy(dst, src, n)
typedef int irqreturn_t;
typedef struct { int isr_entry_time, isr_exit_time; struct pci_dev *dev; } dhd_bus_t;
#define OSL_LOCALTIME_NS() 0
#define IRQ_HANDLED 1
#define DHD_LOG_MEM(m) ((void)0)
#define dhdpcie_bus_isr(b) dispatch
#define shiba_wlan_client_irq(p) (assert((p) == &ep), irqs++)

static int shiba_get_file(bool *dev, const char *name, const struct firmware **fw)
{
    static struct firmware blob;
    if (fault == NO_FILE && !strcmp(name, "two"))
        return -ENOENT;
    *fw = &blob;
    files++;
    return 0;
}
#define release_firmware(fw) (assert(fw), files--)

static int dhd_wifi_platform_register_drv(void);
static void dhd_module_cleanup(void);
#include "driver.h"

static void busy(void)
{
    assert(shiba_activate(NULL, NULL, "US", 2) == -EALREADY);
    assert(shiba_activate(NULL, NULL, "stop", 4) == -EALREADY);
}

static int dhd_wifi_platform_register_drv(void)
{
    attempts++;
    assert(dhd_shiba_can_probe(&ep) && !files && !notifier && !released);
    assert(!memcmp(shiba_requested_country.country_abbrev, "US", 2));
    assert(!memcmp(shiba_requested_country.ccode, "US", 2));
    assert(!shiba_requested_country.rev);
    busy();
    if (fault == PROBE)
        return -ENODEV;
    ep.driver = ep.enabled = ep.drvdata = cfg = client_notifier = true;
    g_dhd_pub = &ep;
    dhd_found = 1;
    return 0;
}

static void model_free(void *dhdp, int done)
{
    enum { DHD_ATTACH_STATE_DONE = 1 };
    struct instance { int dhd_state; } instance = { done }, *dhd = &instance;
    #include "release.h"
}

static void dhd_module_cleanup(void)
{
    cleanups++;
    assert(!netrefs && !notifier && ep.driver && !released);
    busy();
    model_free(&ep, 1);
    assert(!dhd_found && !g_dhd_pub);
    released = fault != NO_RELEASE;
    ep.driver = fault == DRIVER_BOUND;
    ep.enabled = fault == ENABLED;
    ep.drvdata = fault == DRVDATA;
    g_dhd_pub = fault == STALE_PUB ? &ep : NULL;
    dhd_found = fault == RETAINED_UNIT;
    client_notifier = fault == NOTIFIER;
    cfg = fault == WIPHY;
}

static ssize_t trigger(const char *s)
{
    ssize_t result = shiba_activate(NULL, NULL, s, strlen(s));
    assert(!references && !netrefs && !files && !dhd_shiba_can_probe(&ep));
    return result;
}

int main(void)
{
    dhd_bus_t b = { .dev = &ep };
    assert(dhdpcie_isr(1, &b) == IRQ_HANDLED && !irqs);
    dispatch = true;
    assert(dhdpcie_isr(1, &b) == IRQ_HANDLED && irqs == 1);
    g_dhd_pub = &ep;
    model_free(&station, 0);
    assert(g_dhd_pub == &ep);
    model_free(&ep, 0);
    assert(!g_dhd_pub && !dhd_found);

    assert(trigger("US") == -EPERM && trigger("stop") == -EPERM);
    authorized = true;
    assert(trigger("stop") == -EALREADY && trigger("preflight") == -EINVAL);
    assert(trigger("USA") == -EINVAL && trigger("us") == -EINVAL);
    ep.dev = false;
    assert(trigger("US") == -ENODEV);
    ep.dev = true;
    fault = NO_FILE;
    assert(trigger("US") == -ENOENT && !attempts);
    fault = CLEAN;
    for (int i = 1; i <= 2; i++) {
        released = false;  /* A new enumeration. */
        assert(trigger("US\n") == 3 && attempts == i && notifier && !dhd_driver_init_done);
        assert(trigger("US") == -EALREADY && trigger("stop!") == -EINVAL);
        assert(shiba_activate(NULL, NULL, "stop\0", 5) == -EINVAL);
        authorized = false;
        assert(trigger("stop") == -EPERM);
        authorized = true;
        assert(trigger("stop\n") == 5 && cleanups == i && !notifier && released);
        assert(trigger("stop") == -EALREADY && trigger("US") == -EALREADY);
    }

    for (fault = PROBE; fault <= WIPHY; fault++) {
#ifndef MODEL_NOTIFIER
        if (fault == NOTIFIER)
            continue;
#endif
        released = ep.driver = notifier = false;
        attempts = cleanups = shiba_claimed = 0;
        if (fault == PROBE || fault == REGISTER) {
            assert(trigger("US") == -EIO && cleanups == (fault == REGISTER));
        } else {
            assert(trigger("US") == 2);
            ep.driver = fault != NO_DRIVER;
            ep.drvdata = fault != NO_DATA;
            ep.enabled = fault != NO_ENABLE;
            released = fault == PRE_RELEASED;
            assert(trigger("stop") == -EIO);
            assert(cleanups == (fault >= NO_RELEASE));
        }
        released = false;
        assert(trigger("US") == -EALREADY && trigger("stop") == -EALREADY);
        assert(attempts == 1);
    }
    fault = CLEAN;
    shiba_claimed = 0;
    assert(trigger("US") == 2);
    station.running = true;
    assert(trigger("stop") == -EIO && notifier);
    busy();
}
"""


def driver_code(driver, guard):
    source = (driver / "dhd_linux.c").read_text()
    pci = (driver / "dhd_pcie_linux.c").read_text()
    country = source.index("static bool shiba_country_input(")
    request = source.index("static int\n_dhd_module_init(void)")
    activate = source.index("static struct pci_dev *shiba_target;")
    isr = pci.index("irqreturn_t\ndhdpcie_isr(")
    release = source.index("#ifdef " + guard, source.index("\ndhd_free("))
    released = source.index("\n#endif", release) + len("\n#endif")
    code = (source[country:source.index("static int shiba_apply_country(", country)] +
            source[request:source.index("/* Firmware comes from", request)] +
            source[activate:source.index("static struct kobj_attribute shiba_activate_attr", activate)] +
            pci[isr:pci.index("\nint\ndhdpcie_disable_irq_nosync(", isr)])
    return code, source[release:released] + "\n"


def awake_driver(driver, work):
    # The public RAM station sources already have the radio and carrier
    # patches. Apply the handheld guard and notifier changes in scratch.
    for name in ("dhd_linux.c", "dhd_pcie_linux.c"):
        data = (driver / name).read_text()
        (work / name).write_text(data.replace("CONFIG_SHIBA_RAM_WLAN_RADIO",
                                             "CONFIG_SHIBA_WLAN_AWAKE_TEST"))
    patch = Path(__file__).resolve().parents[1] / "pkgs/bcm4398/shiba-awake.patch"
    subprocess.run(["patch", "--batch", "--fuzz=0", "-p1"], input=patch.read_bytes(),
                   cwd=work, check=True)
    source = (work / "dhd_linux.c").read_text()
    assert "__ATTR(shiba_wifi_awake, 0200, NULL, shiba_activate)" in source
    assert "shiba_wifi_activate" not in source
    return driver_code(work, "CONFIG_SHIBA_WLAN_AWAKE_TEST")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", type=Path, help="Patched bcm4398 source directory")
    parser.add_argument("--awake", action="store_true",
                        help="Apply the handheld changes to the bcm4398-ram-station output")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.environ.get("HOSTCC", "cc"))
    flags = ["-std=gnu11", "-O2", "-UNDEBUG", "-Wall", "-Wextra", "-Werror",
             "-Wno-unused-parameter", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        guard = "CONFIG_SHIBA_RAM_WLAN_RADIO"
        variants = [(("CONFIG_PM_SLEEP",), "dhd_pm_notifier_registered")]
        if args.awake:
            guard = "CONFIG_SHIBA_WLAN_AWAKE_TEST"
            code, release = awake_driver(args.driver, work)
            # The handheld enables IPv6 and NDO. Require both. When no
            # notifier exists, an unguarded reference must fail to compile.
            variants += [
                (("ARP_OFFLOAD_SUPPORT",), "dhd_inetaddr_notifier_registered"),
                (("CONFIG_IPV6", "IPV6_NDO_SUPPORT"), "dhd_inet6addr_notifier_registered"),
                (("CONFIG_IPV6",), None),
                (("IPV6_NDO_SUPPORT",), None),
                ((), None),
            ]
        else:
            code, release = driver_code(args.driver, guard)
        (work / "driver.h").write_text(code)
        (work / "release.h").write_text(release)
        (work / "model.c").write_text(MODEL)
        for options, notifier in variants:
            defines = [f"-D{guard}=1", f"-D{guard}_VALUE=1"]
            defines += ["-D" + name for name in options]
            if notifier:
                # Model one active notifier at a time and inject a failure
                # to unregister it independently of every other guard.
                defines += ["-DMODEL_NOTIFIER", f"-D{notifier}=client_notifier"]
            subprocess.run(cc + flags + defines + ["model.c", "-o", "model"], cwd=work, check=True)
            subprocess.run(["./model"], cwd=work, check=True)
    print(f"DHD passed two cycles, IRQ and failed activation/release in {len(variants)} profile(s).")


if __name__ == "__main__":
    main()

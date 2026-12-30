#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Replay DHD activation before and after the Phosh firmware-cache fix."""

import argparse
import os
from pathlib import Path
import re
import resource
import shlex
import shutil
import subprocess
import tempfile


PATCHES = Path(__file__).resolve().parents[1] / "pkgs/bcm4398"
MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <string.h>
#include <sys/types.h>

#define DHD_FW_NAME "fw"
#define DHD_NVRAM_NAME "nvram"
#define DHD_CLM_NAME "clm"
#define DHD_TXCAP_NAME "txcap"
#define DHD_LINUX_STD_FW_API
#define DHD_ERROR(msg) ((void)0)
#define BCME_ERROR -1
#define BCME_NOTFOUND -2
#define ARRAY_SIZE(a) ((int)(sizeof(a) / sizeof(*(a))))
#define IS_ENABLED(option) false
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
typedef int atomic_t;
#define ATOMIC_INIT(v) (v)
#define atomic_set(p, v) (*(p) = (v))
#define atomic_cmpxchg(p, a, b) (*(p) == (a) ? (*(p) = (b), (a)) : *(p))
#define capable(x) true
#define sysfs_streq(a, b) (!strcmp(a, b))
#define shiba_country_input(buf, count) true
#define shiba_failure(msg) ((void)0)
#define shiba_status(msg) ((void)0)
#define pci_get_device(a, b, c) (&ep)
#define pci_dev_put(p) ((void)0)
#define device_is_registered(d) true
#define pci_is_pcie(p) true
#define pci_msi_enabled() true
#define pci_device_is_present(p) true
#define dhd_bus_to_dev(bus) (&ep.dev)
struct kobject;
struct kobj_attribute;
struct firmware { size_t size; };
struct device { int managed_names; };
struct pci_bus { bool self; };
struct pci_dev { struct device dev; bool driver, msi_cap; struct pci_bus *bus; };
static struct pci_bus bus = { .self = true };
static struct pci_dev ep = { .msi_cap = true, .bus = &bus };
static struct { char country_abbrev[2], ccode[2]; int rev; } shiba_requested_country;
static int request_firmware_direct(const struct firmware **, const char *, struct device *);
static void release_firmware(const struct firmware *);
static int _dhd_module_init(void);
#include "driver.h"

static struct firmware image;
static bool live, cache, short_file;
static int requests, bad, probes;
enum { FILES = 5 };
_Static_assert(ARRAY_SIZE(shiba_files) == FILES, "five required firmware inputs");

static int request_firmware_direct(const struct firmware **fw, const char *name, struct device *dev)
{
    int i = requests++ % FILES;
    assert(!live && !*fw && !strcmp(name, shiba_files[i].name));
    if (ep.driver)
        assert(dev == &ep.dev);
    if (bad == i && !short_file)
        return -ENOENT;
    /* assign_fw() records the name in devres even for a direct request. */
    if (cache && dev)
        dev->managed_names++;
    image.size = shiba_files[i].size - (bad == i);
    *fw = &image;
    live = true;
    return 0;
}

static void release_firmware(const struct firmware *fw)
{
    assert(live && fw == &image);
    live = false;  /* The device-managed name survives release_firmware(). */
}

static int _dhd_module_init(void)
{
    assert(dhd_shiba_can_probe(&ep) && !live && requests == FILES);
    probes++;
    if (ep.dev.managed_names)
        return -EBUSY;  /* really_probe() refuses pre-existing resources. */
    ep.driver = true;
    for (int i = 0; i < FILES; i++) {
        const struct firmware *fw;
        assert(!dhd_os_get_img_fwreq(&fw, shiba_files[i].name));
        dhd_os_close_img_fwreq(fw);
    }
    return 0;
}

static ssize_t activate(int missing, bool truncated)
{
    bad = missing;
    short_file = truncated;
    requests = probes = shiba_claimed = ep.dev.managed_names = 0;
    ep.driver = false;
    ssize_t ret = shiba_activate(NULL, NULL, "US", 2);
    assert(!live && !dhd_shiba_can_probe(&ep));
    if (bad >= 0) {
        assert(!probes && requests == bad + 1 && !shiba_claimed);
        if (FIXED)
            assert(!ep.dev.managed_names);
    }
    return ret;
}

int main(void)
{
    for (int enabled = 0; enabled <= 1; enabled++) {
        cache = enabled;
        for (int i = 0; i < FILES; i++) {
            assert(activate(i, false) == -ENOENT);
            assert(activate(i, true) == -EINVAL);
        }
        ssize_t ret = activate(-1, false);
        if (cache && !FIXED) {
            assert(ret == -EIO && probes == 1 && !ep.driver);
            assert(ep.dev.managed_names == FILES && requests == FILES);
        } else {
            assert(ret == 2 && probes == 1 && ep.driver && requests == FILES * 2);
            assert(ep.dev.managed_names == (cache ? FILES : 0));
        }
    }
}
"""


def apply(work, patch):
    subprocess.run(["patch", "-s", "-p1", "--batch", "--forward", "--fuzz=0", "-i", patch],
                   cwd=work, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("driver", nargs="?", type=Path, default=os.getenv("BCM4398_SOURCE"),
                        help="unpatched bcm4398 directory or pinned source archive root")
    source = parser.parse_args().driver
    if not source:
        parser.error("provide the pinned source path or set BCM4398_SOURCE")
    if not (source / "dhd_linux.c").exists():
        source /= "private/google-modules/wlan/bcm4398"
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    cc = shlex.split(os.getenv("HOSTCC", "cc"))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        # Replay the public runtime series in its build order, then the trial patch.
        for name in re.findall(r"\$\{\./([\w-]+\.patch)\}", (PATCHES / "source.nix").read_text()):
            patch = PATCHES / name
            for path in re.findall(r"^--- a/(.+)$", patch.read_text(), re.M):
                if not (work / path).exists():
                    (work / path).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source / path, work / path)
            apply(work, patch)
        for fixed in (0, 1):
            if fixed:
                apply(work, PATCHES / "shiba-firmware-preflight.patch")
            src = (work / "dhd_linux.c").read_text()
            start = src.index("#define SHIBA_CLM_CHECK")
            activation = src[start:src.index("static struct kobj_attribute shiba_activate_attr", start)]
            start = src.index("int\ndhd_os_get_img_fwreq(")
            runtime = src[start:src.index("void *\ndhd_os_open_image1(", start)]
            (work / "driver.h").write_text(activation + runtime)
            subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-Wno-unused-parameter", "-UNDEBUG", "-fsanitize=undefined",
                            "-fno-sanitize-recover=undefined", f"-DFIXED={fixed}", "-x", "c", "-", "-o", "model"],
                           input=MODEL, text=True, cwd=work, check=True)
            subprocess.run(["./model"], cwd=work, check=True, timeout=10)
    print("DHD reproduced the FW_CACHE probe refusal and passed five-file validation and runtime ownership.")


if __name__ == "__main__":
    main()

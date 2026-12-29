#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the two timer wakes and the isolated SPI host inventory."""
from pathlib import Path
import runpy
import subprocess
import tempfile

here = Path(__file__).resolve().parent
irq = runpy.run_path(str(here / 'ram-power-irq.py'))
timers = '#define CONFIG_SHIBA_RAM_SPI_HOST 1\n' + irq['callbacks'] + r"""
int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *which = argv[1];
    now = NSEC_PER_SEC;
    current = &other;
    assert(ram_begin() == -EBUSY);
    current = &pid1;
    for (unsigned int step = 1; step <= 2; ++step) {
        assert(!ram_begin());
        assert(!s3c2410wdt_zuma_sleep(&cl0, false));
        assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
        assert(!key_enabled && !ram_key_prepare_late());
        ram_check();
        assert(wake_timer.expires == 2000 && attempts == step);
        assert(!shiba_ram_key_resume());
        cl0.wdt_device.left = 44;
        assert(s3c2410wdt_zuma_sleep(&cl0, true) == -ETIME);
        cl0.wdt_device.left = 58;
        assert(!s3c2410wdt_zuma_sleep(&cl0, true));
        now += 2 * NSEC_PER_SEC;
        s2idle_state = S2IDLE_STATE_ENTER;
        if (step == 2) {
            if (!strcmp(which, "late"))
                now += NSEC_PER_SEC;
            if (!strcmp(which, "irq"))
                wakeline = irq1.irq;
            if (!strcmp(which, "awake"))
                s2idle_state = 0;
        }
        if (step == 1 || strcmp(which, "no-timer"))
            wake_timeout(&wake_timer);
        s2idle_state = 0;
        ram_end();
        assert(!owner && !armed && !wake_timer.expires && !matched_irq);
        assert(wakes == (step == 2 && !strcmp(which, "ok") ? 2 : 1));
    }
    assert(ram_begin() == -EBUSY);
    return 0;
}
"""
irq['run'](timers, ['ok', 'irq', 'late', 'awake', 'no-timer'])

source = here.parent / 'pkgs/kernel-ram-sleep'
inventory = r"""
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <dirent.h>
#include <fcntl.h>
#include <unistd.h>
static int logfd = STDOUT_FILENO;
#define opendir(path) opendir((path) + 1)
#define stat(path, st) stat((path) + 1, st)
#define SHIBA_RAM_DISPLAY 1
#include "spi-host.h"
int main(void)
{
    return check_spi_host(0) && check_spi_host(1) && check_spi_host(2) ? 0 : 1;
}
"""
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    exe = root / 'check'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I', source, '-x', 'c', '-', '-o', exe],
                   input=inventory, text=True, check=True)

    def check(valid=False):
        result = subprocess.run([exe], cwd=root, capture_output=True, text=True, timeout=5)
        assert result.returncode == (0 if valid else 1), result
        expected = [f'<5>shiba-ram-init: spi step={step} hosts=1 devices=0' for step in range(3)]
        failure = ['<5>shiba-ram-init: SPI host inventory failed step=0']
        assert result.stdout.splitlines() == (expected if valid else failure), result

    drivers = root / 'sys/bus/platform/drivers'
    child = drivers / 'exynos-usi/111d00c0.usi/111d0000.spi'
    bound = drivers / 's3c64xx-spi/111d0000.spi'
    masters = root / 'sys/class/spi_master'
    devices = root / 'sys/bus/spi/devices'
    child.mkdir(parents=True)
    bound.parent.mkdir()
    bound.symlink_to(child)
    masters.mkdir(parents=True)
    devices.mkdir(parents=True)
    check()
    master = masters / 'spi23'
    master.mkdir()
    link = master / 'device'
    check()
    link.symlink_to(child.parent)
    check()
    link.unlink()
    link.symlink_to(child)
    check(True)
    extra = masters / 'spi24'
    extra.mkdir()
    (extra / 'device').symlink_to(child)
    check()
    (extra / 'device').unlink()
    extra.rmdir()
    master.rename(masters / 'spiX')
    check()
    (masters / 'spiX').rename(masters / 'spi0')
    check(True)
    target = devices / 'spi0.0'
    target.symlink_to(root / 'absent')
    check()
    target.unlink()
    devices.rmdir()
    check()
    devices.mkdir()
    bound.unlink()
    check()
    bound.symlink_to(child.parent)
    check()
print('Passed isolated SPI host timer, topology and child exclusion checks.')

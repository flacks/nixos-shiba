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
#define access(path, mode) access((path) + 1, mode)
#define usleep(usec) ((void)0)
#define SHIBA_RAM_DISPLAY 1
#include "spi-host.h"
int main(int argc, char **argv)
{
    if (argc != 1 && argc != 5)
        return 2;
    for (unsigned step = 0; step <= 2; ++step) {
        /* Model a sysfs attribute whose reply changes on the second wake. */
        if (argc == 5) {
            FILE *file = fopen(argv[1], "w");
            if (!file || fputs(argv[step + 2], file) < 0 || fclose(file))
                return 2;
        }
        if (!check_spi_host(step))
            return 1;
    }
    return 0;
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

    # The ACPM profile adds exactly one successful ID reply per step.
    init = (source / 'init.c').read_text()
    reader = init[init.index('static bool read_attr('):init.index('static bool write_attr(')]
    acpm = inventory.replace('#include "spi-host.h"', '#define open(p, f) open((p)+1, f)\n'
                             + reader + '#include "spi-host.h"')
    probe = root / 'check-acpm'
    for mode, device in (('direct', 'shiba-ram-acpm/acpm_mfd_bus@15500000'),
                         ('mfd', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('rails', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('provider', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('consumer', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('reset', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('power', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('release', 's2mpg14-regulator/s2mpg14-regulator'),
                         ('identity', 's2mpg14-regulator/s2mpg14-regulator')):
        flags = ['-DSHIBA_RAM_ACPM_READ=1']
        if mode != 'direct':
            flags.append('-DSHIBA_RAM_ACPM_MFD=1')
        replies = {'consumer': 'match\n', 'reset': 'output-low\n', 'power': 'cycle-off\n',
                   'release': 'reset-off\n', 'identity': 'identity-off\n'}
        identity = mode == 'identity'
        count = int(identity)
        has_consumer = mode in replies
        provider = has_consumer or mode == 'provider'
        rails = provider or mode == 'rails'
        if rails:
            flags.append('-DSHIBA_RAM_TOUCH_RAILS=1')
        if provider:
            flags.append('-DSHIBA_RAM_TOUCH_PROVIDER=1')
        if identity:
            flags.append('-DSHIBA_RAM_TOUCH_IDENTITY=1')
        if mode in ('release', 'identity'):
            flags.append('-DSHIBA_RAM_TOUCH_RELEASE=1')
        if mode in ('power', 'release', 'identity'):
            flags.append('-DSHIBA_RAM_TOUCH_POWER=1')
        if mode in ('reset', 'power', 'release', 'identity'):
            flags.append('-DSHIBA_RAM_TOUCH_RESET=1')
        if has_consumer:
            flags.append('-DSHIBA_RAM_TOUCH_CONSUMER=1')
            if identity:
                spi_driver = root / 'sys/bus/spi/drivers/shiba-ram-consumer'
                spi_driver.mkdir(parents=True)
                target = master / 'spi23.0'
                target.mkdir()
                forward = spi_driver / target.name
                reverse = target / 'driver'
                peripheral = devices / target.name
                forward.symlink_to(target)
                reverse.symlink_to(spi_driver)
                peripheral.symlink_to(target)
                consumer = forward / 'shiba_ram_consumer'
                check()  # Earlier profiles still reject a correctly bound target.
            else:
                consumer = drivers / 'shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer'
                consumer.parent.mkdir(parents=True, exist_ok=True)
            consumer.write_text(replies[mode])
        subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                        '-fno-sanitize-recover=all', *flags,
                        '-I', source, '-x', 'c', '-', '-o', probe],
                       input=acpm, text=True, check=True)
        binary = probe.read_bytes()
        assert (b'/sys/bus/spi/drivers/shiba-ram-consumer/%s/shiba_ram_consumer\0' in binary) == identity
        assert (b'/sys/bus/platform/drivers/shiba-ram-consumer/' in binary) == (has_consumer and not identity)
        assert (b'reset-off\n\0' in binary) == (mode == 'release')
        assert (b'shiba-ram-init: release step=' in binary) == (mode == 'release')
        assert (b'identity-off\n\0' in binary) == identity
        assert (b'shiba-ram-init: identity step=' in binary) == identity
        assert b'tap-off\n\0' not in binary and b'shiba-ram-init: tap verified off' not in binary
        attr = drivers / device / 'shiba_ram_acpm_id'
        attr.parent.mkdir(parents=True, exist_ok=True)
        attr.unlink(missing_ok=True)
        for value in (None, '', 'match', 'match\nx', 'match\n', 'match rails', 'match rails\n'):
            if value is not None:
                attr.write_text(value)
            result = subprocess.run([probe], cwd=root, capture_output=True, text=True, timeout=5)
            valid = value == ('match rails\n' if rails else 'match\n')
            assert result.returncode == (0 if valid else 1), result
            events = result.stdout.splitlines()
            if valid:
                suffix = ' rails=match' if rails else ''
                if provider:
                    suffix += ' provider=2'
                expected = []
                for step in range(3):
                    expected.append(f'<5>shiba-ram-init: spi step={step} hosts=1 devices={count}')
                    expected.append(f'<5>shiba-ram-init: acpm step={step} id=match{suffix}')
                    if identity:
                        expected.append(f'<5>shiba-ram-init: identity step={step} match off')
                    elif mode == 'release':
                        expected.append(f'<5>shiba-ram-init: release step={step} off')
                    elif mode == 'power':
                        expected.append(f'<5>shiba-ram-init: power step={step} off')
                    elif mode == 'reset':
                        expected.append(f'<5>shiba-ram-init: reset step={step} output-low')
                    elif has_consumer:
                        expected.append(f'<5>shiba-ram-init: consumer step={step} match')
                assert events == expected
            else:
                assert events == [f'<5>shiba-ram-init: spi step=0 hosts=1 devices={count}',
                                  f'<5>shiba-ram-init: read mismatch /{attr.relative_to(root)}']
        if has_consumer:
            consumer.unlink()
            other = [value for name, value in replies.items() if name != mode]
            for value in (None, '', 'match rails\n', replies[mode].strip(), replies[mode] + 'x', *other):
                if value is not None:
                    consumer.write_text(value)
                result = subprocess.run([probe], cwd=root, capture_output=True, text=True, timeout=5)
                assert result.returncode == 1
                assert result.stdout.splitlines() == expected[:2] + [
                    f'<5>shiba-ram-init: read mismatch /{consumer.relative_to(root)}']

        if identity:
            irq_probe = root / 'check-tap'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                            '-fno-sanitize-recover=all', *flags, '-DSHIBA_RAM_TOUCH_IRQ=1',
                            '-I', source, '-x', 'c', '-', '-o', irq_probe],
                           input=acpm, text=True, check=True)
            binary = irq_probe.read_bytes()
            assert b'identity-off\n\0' in binary and b'tap-off\n\0' in binary
            sequence = [replies[mode], replies[mode], 'tap-off\n']
            mismatch = f'<5>shiba-ram-init: read mismatch /{consumer.relative_to(root)}'
            verified = '<5>shiba-ram-init: tap verified off'
            result = subprocess.run([irq_probe, consumer, *sequence], cwd=root, capture_output=True,
                                    text=True, timeout=5, check=True)
            assert result.stdout.splitlines() == expected + [verified], result
            # An early tap, a missing tap, a partial reply or a stale step
            # must stop before the identity and tap success messages.
            for step, reply in ((0, 'tap-off\n'), (1, 'tap-off\n'), (2, 'identity-off\n'),
                                (2, 'tap-off'), (2, 'tap-off\nx'), (2, '')):
                values = sequence.copy()
                values[step] = reply
                result = subprocess.run([irq_probe, consumer, *values], cwd=root, capture_output=True,
                                        text=True, timeout=5)
                assert result.returncode == 1, result
                assert result.stdout.splitlines() == expected[:3 * step + 2] + [mismatch], result
            # Profile 32 still requires a third identity reply.
            result = subprocess.run([probe, consumer, *sequence], cwd=root, capture_output=True,
                                    text=True, timeout=5)
            assert result.returncode == 1 and result.stdout.splitlines() == expected[:-1] + [mismatch], result

    def reject_inventory():
        result = subprocess.run([probe], cwd=root, capture_output=True, text=True, timeout=5)
        assert result.returncode == 1, result
        assert result.stdout.splitlines() == ['<5>shiba-ram-init: SPI host inventory failed step=0'], result

    # Do not consume the ACPM or touch checkpoint on an ambiguous topology.
    consumer.write_text('identity-off\n')
    duplicate = masters / 'spi24'
    duplicate.symlink_to(master)
    reject_inventory()
    duplicate.unlink()
    for entry, correct, wrong in ((link, child, child.parent), (bound, child, child.parent),
                                  (forward, target, master), (reverse, spi_driver, drivers),
                                  (peripheral, target, master)):
        entry.unlink()
        reject_inventory()
        entry.symlink_to(wrong)
        reject_inventory()
        entry.unlink()
        entry.symlink_to(correct)
    for name in ('spi23.1', 'spi24.0', 'spi23.00', 'spi23', 'other'):
        alias = devices / name
        alias.symlink_to(target)
        reject_inventory()
        peripheral.unlink()
        reject_inventory()
        alias.unlink()
        peripheral.symlink_to(target)
    extra = devices / 'spi23.1'
    extra.symlink_to(root / 'absent')
    reject_inventory()
    extra.unlink()
    # Both links resolve to the same device, but it is under the wrong parent.
    misplaced = child / target.name
    target.rename(misplaced)
    for entry in (forward, peripheral):
        entry.unlink()
        entry.symlink_to(misplaced)
    reject_inventory()
    forward.unlink()
    peripheral.unlink()
    # A newly assigned controller number must also work on all three checks.
    master.rename(masters / 'spi0')
    moved = misplaced.rename(masters / 'spi0/spi0.0')
    (spi_driver / moved.name).symlink_to(moved)
    (devices / moved.name).symlink_to(moved)
    result = subprocess.run([probe], cwd=root, capture_output=True, text=True, timeout=5, check=True)
    assert result.stdout.splitlines() == expected
    (devices / moved.name).unlink()
    (masters / 'spi0').rename(master)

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
print('Passed SPI host timer, child exclusion and single-target identity checks.')

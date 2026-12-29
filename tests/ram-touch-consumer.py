#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the RAM touch consumer against modeled reset and regulator inputs."""
from pathlib import Path
import runpy
import sys

here = Path(__file__).resolve().parent
linux = Path(sys.argv[1]) / 'drivers/soc/samsung'
driver = (linux / 'shiba-ram-consumer.c').read_text()
has_reset = 'CONFIG_SHIBA_RAM_TOUCH_RESET' in driver
if '--require-reset' in sys.argv[2:] and not has_reset:
    raise SystemExit('Missing RAM touch reset consumer')
pm = (linux / 'shiba-ram-s2idle.c').read_text()
irq = runpy.run_path(str(here / 'ram-power-irq.py'))

# The observation build has no GPIO outputs. The reset build offers one
# logical assertion and neither fixture provides supply write operations.
program = '#define CONFIG_SHIBA_RAM_SPI_HOST 1\n#define PM_SUSPEND_ON 0\n' + irq['callbacks']
program += irq['fn'](pm, 'shiba_ram_acpm_ready')
program += r"""
#include <stdint.h>
#include <stdlib.h>
#include <sys/types.h>
#define __free(type)
#define GPIOD_ASIS 0
#define GFP_KERNEL 0
#define EPROBE_DEFER 517
#define ERR_PTR(err) ((void *)(intptr_t)(err))
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define dev_get_drvdata(dev) ((dev)->data)
#define platform_set_drvdata(pdev, ptr) ((pdev)->dev.data = (ptr))
#define sysfs_emit(buf, ...) snprintf(buf, 64, __VA_ARGS__)
struct device_node { int id; };
struct device { void *data; struct device_node *of_node; };
struct platform_device { struct device dev; };
struct device_attribute;
struct gpio_desc { int raw; bool active_low; };
struct regulator { int uv, enabled; };
static struct gpio_desc reset = {0, true};
static struct regulator avdd = {3300000, 0}, vddio = {1800000, 0};
static unsigned reads, expire, fail;
static const char *scenario;

enum operation { RESET, AVDD_ENABLED, VDDIO_ENABLED, AVDD_VOLTS, VDDIO_VOLTS,
                 DIRECTION, DRIVE };
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
static unsigned drives;
static int direction;
#endif

static int sample(enum operation op, int value)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
    static const enum operation first[] = {
        RESET, AVDD_ENABLED, VDDIO_ENABLED, AVDD_VOLTS, VDDIO_VOLTS,
        DIRECTION, DRIVE, DIRECTION, RESET,
    };
    static const enum operation wake[] = {
        RESET, AVDD_ENABLED, VDDIO_ENABLED, AVDD_VOLTS, VDDIO_VOLTS,
        DIRECTION, DIRECTION, RESET,
    };
    assert(reads < 25 && op == (reads < 9 ? first[reads] : wake[(reads - 9) % 8]));
#else
    assert(op == reads % 5);
#endif
    ++reads;
    if (reads == expire)
        now = 30 * NSEC_PER_SEC;
    if (reads == fail)
        return -ETIMEDOUT;
    return value;
}
static int regulator_get_voltage(struct regulator *r)
{
    return sample(r == &avdd ? AVDD_VOLTS : VDDIO_VOLTS, r->uv);
}
static int regulator_is_enabled(struct regulator *r)
{
    return sample(r == &avdd ? AVDD_ENABLED : VDDIO_ENABLED, r->enabled);
}
static int gpiod_get_raw_value_cansleep(struct gpio_desc *gpio)
{
    assert(gpio == &reset);
    return sample(RESET, gpio->raw);
}
static bool gpiod_is_active_low(struct gpio_desc *gpio)
{
    return gpio->active_low;
}
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
static int gpiod_get_direction(struct gpio_desc *gpio)
{
    assert(gpio == &reset);
    return sample(DIRECTION, direction);
}
static int gpiod_direction_output(struct gpio_desc *gpio, int value)
{
    assert(gpio == &reset && gpio->active_low && value == 1);
    assert(shiba_ram_acpm_ready(0) && !drives && !gpio->raw);
    assert(!avdd.enabled && !vddio.enabled && avdd.uv == 3300000 && vddio.uv == 1800000);
    ++drives;
    int ret = sample(DRIVE, 0);
    if (!ret) {
        direction = !strcmp(scenario, "stuck-input");
        gpio->raw = !strcmp(scenario, "stuck-high");
    }
    return ret;
}
#endif

static struct device_node consumer, other_node;
static unsigned requested;
static bool of_machine_is_compatible(const char *machine)
{
    assert(!strcmp(machine, "google,ZUMA SHIBA"));
    return strcmp(scenario, "probe-machine") != 0;
}
static bool shiba_spi20_adapter_ready(void)
{
    return strcmp(scenario, "probe-adapter") != 0;
}
static struct device_node *of_find_node_by_path(const char *path)
{
    assert(!strcmp(path, "/shiba-ram-consumer"));
    return strcmp(scenario, "probe-missing") ? &consumer : NULL;
}
static void *devm_kzalloc(struct device *dev, size_t len, int flags)
{
    return strcmp(scenario, "probe-alloc") ? calloc(1, len) : NULL;
}
static struct regulator *devm_regulator_get_optional(struct device *dev, const char *name)
{
    assert(dev->of_node == &consumer);
    if (++requested == 1) {
        assert(!strcmp(name, "avdd"));
        return strcmp(scenario, "probe-avdd") ? &avdd : ERR_PTR(-EPROBE_DEFER);
    }
    assert(requested == 2 && !strcmp(name, "vddio"));
    return strcmp(scenario, "probe-vddio") ? &vddio : ERR_PTR(-ENODEV);
}
static struct gpio_desc *devm_gpiod_get(struct device *dev, const char *name, int flags)
{
    assert(++requested == 3 && !strcmp(name, "reset") && flags == GPIOD_ASIS);
    return strcmp(scenario, "probe-reset") ? &reset : ERR_PTR(-EBUSY);
}
#undef pr_info
static char previous[128], event[128];
#define pr_info(...) do { memcpy(previous, event, sizeof(event)); \
                          snprintf(event, sizeof(event), __VA_ARGS__); } while (0)
"""
program += driver[driver.index('struct shiba_ram_consumer {'):driver.index('static DEVICE_ATTR_RO')]
program += irq['fn'](driver, 'shiba_ram_consumer_probe')
program += r"""

static void cycle(struct device *dev)
{
    char text[64];
    unsigned before = reads;
    pm_suspend_target_state = PM_SUSPEND_TO_IDLE;
    assert(!ram_begin());
    assert(!ram_key_prepare_late());
    assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
    assert(!s3c2410wdt_zuma_sleep(&cl0, false));
    ram_check();
    assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == before);
    now += 2 * NSEC_PER_SEC;
    s2idle_state = S2IDLE_STATE_ENTER;
    wake_timeout(&wake_timer);
    s2idle_state = 0;
    ram_end();
    assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == before);
    pm_suspend_target_state = PM_SUSPEND_ON;
}

#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
static void exercise_reset(struct device *dev)
{
    char text[64] = {};
    unsigned end = 0;
    direction = strcmp(scenario, "output") != 0;
    if (!strcmp(scenario, "high")) end = 5;
    else if (!strcmp(scenario, "avdd-on")) { avdd.enabled = 1; end = 2; }
    else if (!strcmp(scenario, "vddio-on")) { vddio.enabled = 1; end = 3; }
    else if (!strcmp(scenario, "avdd-uv")) { avdd.uv++; end = 4; }
    else if (!strcmp(scenario, "vddio-uv")) { vddio.uv--; end = 5; }
    else if (!strcmp(scenario, "bad-direction")) { direction = 2; end = 6; }
    else if (!strcmp(scenario, "stuck-input")) end = 8;
    else if (!strcmp(scenario, "stuck-high")) end = 9;
    else if (sscanf(scenario, "fail-%u", &fail) == 1) end = fail;
    else if (sscanf(scenario, "late-%u", &expire) == 1) end = expire;

    for (unsigned step = 0; step < 3; ++step) {
        /* Step zero has nine operations. Each wake omits the output call. */
        unsigned checkpoint = 9 + step * 8;
        if (step == 1 && !strcmp(scenario, "drift-input")) { direction = 1; end = reads + 6; }
        if (step == 2 && !strcmp(scenario, "wake-high")) { reset.raw = 1; end = reads + 1; }
        int initial = direction;
        event[0] = '\0';
        int ret = shiba_ram_consumer_show(dev, NULL, text);
        if (end && end <= checkpoint) {
            assert(ret < 0 && !event[0] && reads == end);
            assert(drives == (end >= 7));
            /* Restore valid inputs and time. A failed step must stay terminal. */
            now = 6 * NSEC_PER_SEC;
            reset.raw = direction = 0;
            avdd = (struct regulator){3300000, 0};
            vddio = (struct regulator){1800000, 0};
            assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == end);
            return;
        }
        assert(ret == 11 && !strcmp(text, "output-low\n"));
        assert(drives == 1 && !direction && !reset.raw && reads == checkpoint);
        char expected[128];
        snprintf(expected, sizeof(expected), "reset step=%u before=%d after=0 raw=0\n",
                 step, initial);
        assert(!strcmp(previous, expected));
        assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == checkpoint);
        if (step < 2)
            cycle(dev);
    }
    assert(!end && (!strcmp(scenario, "input") || !strcmp(scenario, "output")));
}
#endif

int main(int argc, char **argv)
{
    struct platform_device pdev = { .dev.of_node = &consumer };
    char text[64] = {};
    assert(argc == 2);
    scenario = argv[1];
    pm_suspend_target_state = PM_SUSPEND_ON;
    now = NSEC_PER_SEC;
    if (!strcmp(scenario, "active-high"))
        reset.active_low = false;
    if (!strcmp(scenario, "high") || !strcmp(scenario, "drift-high"))
        reset.raw = 1;
    if (!strcmp(scenario, "probe-other"))
        pdev.dev.of_node = &other_node;
    int ret = shiba_ram_consumer_probe(&pdev);
    assert(!reads);
    if (!reset.active_low || !strncmp(scenario, "probe-", 6)) {
        int error = -ENODEV;
        unsigned requests = 0;
        if (!strcmp(scenario, "probe-alloc")) error = -ENOMEM;
        if (!strcmp(scenario, "probe-avdd")) { error = -EPROBE_DEFER; requests = 1; }
        if (!strcmp(scenario, "probe-vddio")) requests = 2;
        if (!strcmp(scenario, "probe-reset")) { error = -EBUSY; requests = 3; }
        if (!reset.active_low) { error = -EINVAL; requests = 3; }
        assert(ret == error && requested == requests && !pdev.dev.data && !event[0]);
        return 0;
    }
    assert(!ret && requested == 3 && pdev.dev.data);
    assert(!strcmp(event, "acquired GPP21-2 active-low AVDD VDDIO\n"));
    current = &other;
    assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && !reads);
    current = &pid1;
    now = 30 * NSEC_PER_SEC;
    assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && !reads);
    now = NSEC_PER_SEC;
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
    exercise_reset(&pdev.dev);
#else
    for (unsigned step = 0; step < 3; step++) {
        event[0] = '\0';
        /* Reject invalid levels independently of the cross-wake comparison. */
        unsigned fault_step = !strcmp(scenario, "raw-invalid") ? 0 : 1;
        if (step == fault_step && strcmp(scenario, "low") && strcmp(scenario, "high")) {
            if (!strncmp(scenario, "drift-", 6)) reset.raw ^= 1;
            else if (!strcmp(scenario, "raw-invalid")) reset.raw = 2;
            else if (!strcmp(scenario, "avdd-uv")) avdd.uv--;
            else if (!strcmp(scenario, "vddio-uv")) vddio.uv++;
            else if (!strcmp(scenario, "avdd-on")) avdd.enabled = 1;
            else if (!strcmp(scenario, "vddio-on")) vddio.enabled = 1;
            else if (!strncmp(scenario, "late-", 5)) expire = reads + scenario[5] - '0';
            else if (!strncmp(scenario, "fail-", 5)) fail = reads + scenario[5] - '0';
            else assert(0);
            assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0);
            if (expire || fail) assert(reads == expire + fail);
            assert(!event[0]);
            unsigned before = reads;
            now = 4 * NSEC_PER_SEC;
            reset.raw = !strcmp(scenario, "drift-high");
            avdd = (struct regulator){3300000, 0};
            vddio = (struct regulator){1800000, 0};
            assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && reads == before);
            return 0;
        }
        assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) == 6 && !strcmp(text, "match\n"));
        char expected[128];
        snprintf(expected, sizeof(expected), "step=%u reset_raw=%d avdd_uv=3300000 "
                 "vddio_uv=1800000 enabled=0\n", step, reset.raw);
        assert(!strcmp(event, expected) && reads == (step + 1) * 5);
        assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && reads == (step + 1) * 5);
        if (step < 2)
            cycle(&pdev.dev);
    }
#endif
    return 0;
}
"""
cases = ['low', 'high', 'active-high', 'drift-low', 'drift-high', 'raw-invalid',
         'avdd-uv', 'vddio-uv', 'avdd-on', 'vddio-on']
cases.extend('probe-' + cause for cause in ('machine', 'adapter', 'missing', 'other', 'alloc',
                                             'avdd', 'vddio', 'reset'))
cases.extend(f'{kind}-{i}' for kind in ('late', 'fail') for i in range(1, 6))
irq['run'](program, cases)
print('Passed', len(cases), 'RAM touch consumer probe, read and failure cases.')

if has_reset:
    reset_cases = ['input', 'output', 'bad-direction', 'stuck-input', 'stuck-high',
                   'drift-input', 'wake-high']
    reset_cases.extend(case for case in cases if case.startswith(('probe-', 'avdd-', 'vddio-'))
                       or case in ('high', 'active-high'))
    reset_cases.extend(f'{kind}-{i}' for kind in ('late', 'fail') for i in range(1, 26))
    irq['run']('#define CONFIG_SHIBA_RAM_TOUCH_RESET 1\n' + program, reset_cases)
    print('Passed', len(reset_cases), 'RAM reset assertion and wake checks.')

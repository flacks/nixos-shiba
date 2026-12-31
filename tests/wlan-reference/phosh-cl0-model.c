// SPDX-License-Identifier: GPL-2.0-only
/* Run the CL0 guards with a synthetic countdown and no watchdog writes. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

struct watchdog_device {
	bool active, running;
	unsigned int timeout;
};
struct device {
	const int *driver;
	struct s3c2410_wdt *data;
};
struct s3c2410_wdt {
	struct watchdog_device wdt_device;
	struct device *dev;
	const int *drv_data;
};
static const struct { int driver; } s3c2410wdt_driver;
static const int drv_data_zuma_cl0;
static struct device device;
static struct s3c2410_wdt wdt = { { true, true, 60 }, &device, &drv_data_zuma_cl0 };
static struct device device = { &s3c2410wdt_driver.driver, &wdt };

static unsigned int left, samples, marks;
static bool resuming, locked;
#define watchdog_active(wdd) ((wdd)->active)
#define watchdog_hw_running(wdd) ((wdd)->running)
#define SHIBA_DPM_WDT 1
#define dev_info(dev, ...) assert((dev) == &device)

static int shiba_dpm_mark(int path, bool resume)
{
	assert(path == SHIBA_DPM_WDT && resume == resuming && !marks++);
	return 0;
}

static unsigned int s3c2410wdt_zuma_timeleft(struct watchdog_device *wdd)
{
	assert(wdd == &wdt.wdt_device && !samples++);
	assert(locked ? !marks : marks == 1);
	return left;
}

#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
static bool system_transition_mutex = true, pm_freezing = true, pm_nosig_freezing = true;
static bool missing, busy, pinned;
static int platform_bus_type;
#define lockdep_assert_held(m) assert((m) == &system_transition_mutex && *(m))
#define dev_get_drvdata(dev) (assert(locked), (dev)->data)

static struct device *bus_find_device_by_name(int *bus, struct device *start, const char *name)
{
	assert(bus == &platform_bus_type && !start && !strcmp(name, "10060000.watchdog_cl0"));
	assert(pm_freezing && pm_nosig_freezing && !pinned && !locked);
	pinned = !missing;
	return pinned ? &device : NULL;
}

static bool device_trylock(struct device *dev)
{
	assert(dev == &device && pinned && !locked);
	locked = !busy;
	return locked;
}

static void device_unlock(struct device *dev)
{
	assert(dev == &device && pinned && locked);
	locked = false;
}

static void put_device(struct device *dev)
{
	assert(dev == &device && pinned && !locked);
	pinned = false;
}
#endif

#include "cl0.h"

#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
static void before_thaw(int expected, unsigned int reads)
{
	marks = samples = 0;
	assert(shiba_cl0_before_thaw() == expected);
	assert(!marks && samples == reads && !locked && !pinned);
}

static void failures(void)
{
	static const int other;

	left = 37;
#define REJECT(field, value, error) do { \
	__auto_type original = field; \
	field = value; \
	before_thaw(error, 0); \
	field = original; \
} while (0)
	REJECT(pm_freezing, false, -EBUSY);
	REJECT(pm_nosig_freezing, false, -EBUSY);
	REJECT(missing, true, -ENODEV);
	REJECT(busy, true, -EBUSY);
	REJECT(device.driver, &other, -EBUSY);
	REJECT(device.data, NULL, -EBUSY);
	REJECT(wdt.drv_data, &other, -EBUSY);
	REJECT(wdt.wdt_device.active, false, -EBUSY);
	REJECT(wdt.wdt_device.running, false, -EBUSY);
	REJECT(wdt.wdt_device.timeout, 59, -EBUSY);
#undef REJECT
	before_thaw(0, 1);
}
#endif

static void check_sleep(bool resume, unsigned int minimum)
{
	resuming = resume;
	marks = samples = 0;
	assert(s3c2410wdt_zuma_sleep(&wdt, resume) == (left >= minimum && left <= 60 ? 0 : -ETIME));
	assert(marks == 1 && samples == 1);
}

int main(void)
{
	for (left = 0; left <= 61; left++) {
		check_sleep(false, 56);
#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
		check_sleep(true, 34);
		before_thaw(left >= 31 && left <= 41 ? 0 : -ETIME, 1);
#else
		check_sleep(true, 45);
#endif
	}
#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
	failures();
	puts("Phosh CL0: pre-thaw countdown, binding, watchdog state and cleanup passed");
#endif
	return 0;
}

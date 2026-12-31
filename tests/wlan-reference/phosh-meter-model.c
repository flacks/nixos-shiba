// SPDX-License-Identifier: GPL-2.0-only
/* Run the production battery reader and its three call sites on a host. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CONFIG_SHIBA_PHOSH_PREPARE_TEST 1
#define CONFIG_SHIBA_PHOSH_DEVPM_TEST 1
#define CONFIG_SHIBA_PHOSH_METER_TEST 1
typedef long long s64, ktime_t;
enum { POWER_SUPPLY_PROP_CURRENT_NOW, POWER_SUPPLY_PROP_CURRENT_AVG, POWER_SUPPLY_PROP_VOLTAGE_NOW };
union power_supply_propval { int intval; };
static struct power_supply { bool held; } gauge;
static int values[] = { -131000, -240000, 3900000 };
static int reads, clocks, fail_property = -1;
static s64 duration = 2500;
enum stage { ENTRY, BEFORE, PREPARE, DRAIN, FINISH, RESUME, SLEEP, TAIL, EXIT, DONE };
static enum stage step, missing;
static const char *const phases[] = { [BEFORE] = "before", [RESUME] = "resume", [TAIL] = "tail" };

static struct power_supply *power_supply_get_by_name(const char *name)
{
	assert(!gauge.held && step <= TAIL && phases[step]);
	assert(!strcmp(name, "shiba-battery"));
	if (step == missing)
		return NULL;
	gauge.held = true;
	reads = clocks = 0;
	return &gauge;
}

static ktime_t ktime_get(void)
{
	assert(gauge.held && clocks < 2);
	return 123456 + (clocks++ ? duration : 0);
}
#define ktime_us_delta(end, start) ((end) - (start))

static int power_supply_get_property(struct power_supply *supply, int property,
				     union power_supply_propval *value)
{
	assert(supply == &gauge && gauge.held && clocks == 1);
	assert(property == reads++ && property <= POWER_SUPPLY_PROP_VOLTAGE_NOW);
	if (property == fail_property)
		return -ENXIO;
	value->intval = values[property];
	return 0;
}

static void power_supply_put(struct power_supply *supply)
{
	assert(supply == &gauge && gauge.held && clocks == 2);
	assert(reads == (fail_property == -1 ? 3 : fail_property + 1));
	gauge.held = false;
}

static void record(const char *line)
{
	char expected[180];

	assert(!gauge.held);
	if (strncmp(line, "shiba-meter:", 12))
		return;
	assert(step <= TAIL && phases[step]);
	snprintf(expected, sizeof(expected),
		 "shiba-meter: phase=%s current_ua=%d avg_ua=%d voltage_uv=%d elapsed_us=%lld\n",
		 phases[step], values[0], values[1], values[2], duration);
	assert(!strcmp(line, expected));
	step++;
}

#define pr_info(...) do { \
	char line[180]; \
	int n = snprintf(line, sizeof(line), __VA_ARGS__); \
	assert(n > 0 && (size_t)n < sizeof(line)); \
	record(line); \
} while (0)

/* The separate UFS model checks queue locks, references and counters.
 * Here the entire device PM transaction must fit between gauge reads.
 */
static struct device_node { int unused; } node;
static struct device { int unused; } device;
static struct ufs_hba { bool complete_put; } host;
struct shiba_ufs_counts { unsigned long long scsi, mgmt, tm, uic; };
#define __free(type)
#define of_find_node_by_path(path) (&node)
#define of_device_is_available(np) ((np) == &node)
#define bus_find_device_by_of_node(bus, np) (&device)
#define dev_get_drvdata(dev) (&host)

static int shiba_ufs_sample(struct device *dev, struct shiba_ufs_counts *counts)
{
	assert(dev == &device && !gauge.held && (step == ENTRY || step == EXIT));
	*counts = (struct shiba_ufs_counts){ .scsi = 5 };
	step++;
	return 0;
}

static int shiba_dpm_rehearse(struct device *dev, bool *held)
{
	assert(dev == &device && held == &host.complete_put && !*held && step == PREPARE);
	*held = true;
	step++;
	return 0;
}

static int shiba_ufs_drain(struct device *dev, const struct shiba_ufs_counts *counts)
{
	assert(dev == &device && host.complete_put && counts->scsi == 5 && step == DRAIN);
	step++;
	return 0;
}

static int shiba_dpm_finish(struct device *dev, bool *held, int result)
{
	assert(dev == &device && held == &host.complete_put && *held && step == FINISH);
	*held = false;
	step++;
	return result;
}

static void msleep(unsigned int ms)
{
	assert(!gauge.held && !host.complete_put && step == SLEEP && ms == 3000);
	step++;
}

#include "meter.h"

static void sample(int expected)
{
	step = BEFORE;
	assert(shiba_meter_sample("before") == expected);
	assert(!gauge.held && step == (expected ? BEFORE : PREPARE));
}

int main(void)
{
	for (missing = BEFORE; missing <= TAIL; missing++) {
		if (!phases[missing])
			continue;
		step = ENTRY;
		assert(shiba_ufs_check_freeze() == -EIO && step == missing);
		assert(!host.complete_put && !gauge.held);
	}
	missing = DONE;
	step = ENTRY;
	assert(!shiba_ufs_check_freeze() && step == DONE);
	assert(!host.complete_put && !gauge.held);
	for (fail_property = 0; fail_property < 3; fail_property++)
		sample(-ENXIO);
	fail_property = -1;
	duration = 0;
	sample(-ETIMEDOUT);
	duration = 100001;
	sample(-ETIMEDOUT);
	duration = 1;
	sample(0);
	duration = 100000;
	for (int i = 0; i < 3; i++) {
		int original = values[i];

		values[i] = i == 2 ? 3000000 : -10000000;
		sample(0);
		values[i]--;
		sample(-ERANGE);
		values[i] = i == 2 ? 4600000 : 10000000;
		sample(0);
		values[i]++;
		sample(-ERANGE);
		if (i != 2) {
			values[i] = -10240000;
			sample(-ERANGE);
			values[i] = 10239687;
			sample(-ERANGE);
		}
		values[i] = original;
	}
	puts("Phosh meter: phase order, reference cleanup, property failures and sample bounds passed");
}

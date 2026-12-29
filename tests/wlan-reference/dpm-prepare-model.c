// SPDX-License-Identifier: GPL-2.0-only
/* Exercise the actual PM list walk with deterministic device callbacks. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <linux/list.h>

typedef struct { int event; } pm_message_t;
enum { PM_EVENT_SUSPEND = 1, PM_EVENT_RESUME };
#define PMSG_SUSPEND ((pm_message_t){ PM_EVENT_SUSPEND })
#define PMSG_RESUME ((pm_message_t){ PM_EVENT_RESUME })
#define IS_ENABLED(x) (x)
#define msecs_to_jiffies(x) (x)
#define time_after_eq(now, deadline) ((long)((now) - (deadline)) >= 0)
#define to_device(node) list_entry(node, struct device, power.entry)
#define lockdep_assert_held(p) assert(*(p))
#define mutex_is_locked(p) (*(p))
#define mutex_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define mutex_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define spin_lock_irq mutex_lock
#define spin_unlock_irq mutex_unlock
#define device_lock(d) mutex_lock(&(d)->locked)
#define device_unlock(d) mutex_unlock(&(d)->locked)
#define pm_runtime_get_noresume(d) mutex_lock(&(d)->runtime)
#define pm_runtime_put(d) mutex_unlock(&(d)->runtime)
#define pm_runtime_unblock(d) mutex_unlock(&(d)->blocked)
#define get_device(d) mutex_lock(&(d)->ref)
#define put_device(d) mutex_unlock(&(d)->ref)
#define dev_pm_test_driver_flags(d, flags) false
#define device_prepare_smart_suspend(d) true
#define pm_dev_dbg(d, s, i) assert((i) && (s).event == PM_EVENT_RESUME)
#define dev_info(...) ((void)0)
#define suspend_report_result(d, cb, err) assert((cb) && (err) < 0)
#define trace_suspend_resume(...) ((void)0)
#define trace_device_pm_callback_start(...) ((void)0)
#define trace_device_pm_callback_end(...) ((void)0)
#define pr_info(...) reports++
#define wait_for_device_probe() assert(!probing_blocked)
#define device_block_probing() mutex_lock(&probing_blocked)
#define device_unblock_probing() mutex_unlock(&probing_blocked)
#define thermal_pm_prepare() mutex_lock(&thermal_blocked)
#define thermal_pm_complete() mutex_unlock(&thermal_blocked)

struct device;
struct ops {
	int (*prepare)(struct device *);
	void (*complete)(struct device *);
};
struct driver { const struct ops *pm; };
struct device {
	struct {
		struct list_head entry;
		bool is_prepared, syscore, no_pm_callbacks;
		bool lock, smart_suspend, direct_complete, wakeup_path, out_band_wakeup;
	} power;
	struct { struct ops ops; } *pm_domain;
	const struct driver *driver, *type, *class, *bus;
	bool locked, ref, runtime, blocked;
};

static LIST_HEAD(dpm_list);
static LIST_HEAD(dpm_prepared_list);
static bool dpm_list_mtx, probing_blocked, thermal_blocked;
static bool system_transition_mutex = true, pm_freezing = true, pm_nosig_freezing = true;
static unsigned long jiffies;
static int reports;
enum { UNITS = 7, HOST = 3 };
static struct device units[UNITS];
enum fault { OK, BUSY, AGAIN, IO, TIMEOUT, NO_GET, NO_PUT, SLOW_COMPLETE };
static enum fault fault;
static int target, attempts, depth;
static bool held;

static bool device_trylock(struct device *d)
{
	if (fault == BUSY && d == &units[target])
		return false;
	device_lock(d);
	return true;
}

static bool pm_runtime_block_if_disabled(struct device *d)
{
	mutex_lock(&d->blocked);
	return false;
}

static void check_callback(struct device *d)
{
	assert(!dpm_list_mtx && probing_blocked && thermal_blocked);
	assert(d->ref && d->locked && d->runtime && d->blocked && !d->power.is_prepared);
}

static int prepare(struct device *d)
{
	check_callback(d);
	assert(attempts < UNITS && d == &units[attempts++]);
	if (d == &units[target]) {
		if (fault == AGAIN)
			return -EAGAIN;
		if (fault == IO)
			return -EIO;
		if (fault == TIMEOUT)
			jiffies += 2000;
	}
	if (d == &units[HOST] && fault != NO_GET)
		held = true;
	depth++;
	return d == &units[1]; /* Positive prepare result still needs complete. */
}

static void complete(struct device *d)
{
	check_callback(d);
	assert(depth && d == &units[--depth]);
	if (d == &units[HOST] && fault != NO_PUT)
		held = false;
	if (fault == SLOW_COMPLETE && d == &units[target])
		jiffies += 2000;
}

#include "dpm.h"

static void run(enum fault f, int index, int expected)
{
	static const struct ops ops = { prepare, complete };
	static const struct driver driver = { &ops };
	struct list_head *node;

	target = index;
	fault = f;
	held = false;
	attempts = reports = 0;
	jiffies = ~0UL - 500; /* Wrap during the deadline tests. */
	INIT_LIST_HEAD(&dpm_list);
	for (int i = 0; i < UNITS; i++) {
		units[i] = (struct device){ .driver = &driver };
		list_add_tail(&units[i].power.entry, &dpm_list);
	}
	assert(shiba_dpm_rehearse(&units[HOST], &held) == expected);
	assert(!depth && !dpm_list_mtx && !thermal_blocked && !probing_blocked);
	assert(list_empty(&dpm_prepared_list) && reports == !expected);
	assert(held == (f == NO_PUT));
	assert(shiba_dpm.completed == shiba_dpm.prepared);
	assert(shiba_dpm.complete_calls == shiba_dpm.completed);
	assert(shiba_dpm.prepare_calls == (unsigned int)attempts);
	if (!expected)
		assert(attempts == UNITS);
	node = dpm_list.next;
	for (int i = 0; i < UNITS; i++, node = node->next) {
		struct device *d = &units[i];

		assert(node == &d->power.entry && !d->power.is_prepared && !d->power.lock);
		assert(!d->locked && !d->ref && !d->runtime && !d->blocked);
	}
	assert(node == &dpm_list);
}

int main(void)
{
	run(OK, 0, 0);
	run(NO_GET, HOST, -EIO);
	run(NO_PUT, HOST, -EIO);
	for (int i = 0; i < UNITS; i++) {
		run(BUSY, i, -EBUSY);
		run(AGAIN, i, -EAGAIN);
		run(IO, i, -EIO);
		run(TIMEOUT, i, i == UNITS - 1 ? -EIO : -ETIMEDOUT);
		run(SLOW_COMPLETE, i, -EIO);
	}
	puts("DPM: ordered prepare, reverse completion, reference checks and faults passed");
	return 0;
}

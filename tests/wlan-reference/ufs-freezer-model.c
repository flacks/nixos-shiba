// SPDX-License-Identifier: GPL-2.0-only
/* Host-only UFS state. No command descriptors, media or data buffers. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

typedef unsigned long long u64;
enum { UFSHCD_STATE_OPERATIONAL = 1 };
struct device_node { int refs; };
struct device_driver { const char *name; };
struct device {
	struct device_driver *driver;
	struct ufs_hba *drvdata;
	int refs;
};
struct scsi_device { struct device sdev_gendev; };
struct Scsi_Host { int *host_lock; };
struct ufs_hba {
	struct device *dev;
	struct Scsi_Host *host;
	struct scsi_device *ufs_device_wlun;
	bool mcq_enabled, is_powered, scsi_host_added, shutting_down;
	bool is_sys_suspended, pm_op_in_progress, active_uic_cmd, uic_async_done;
	int ufshcd_state, uic_cmd_mutex, outstanding_lock;
	unsigned long outstanding_tasks, outstanding_reqs;
#include "counts.h"
};

enum fault {
	OK, NO_NODE, DISABLED, NO_DEVICE,
	DEVICE_BUSY, UNBOUND, WRONG_DRIVER, NO_HBA, WRONG_DEVICE, NO_HOST, MCQ,
	NO_GUARD, WRONG_CONTROLLER, NO_ROOT, RUNTIME_OFF, UIC_BUSY,
	POWER_OFF, NO_SCSI, SHUTDOWN, SUSPENDED, PM_BUSY, NON_OPERATIONAL,
	NO_WLUN, WLUN_OFF, LINK_OFF, UFS_OFF, RECOVERY, SCSI_BUSY, TASK_PENDING,
	UIC_PENDING, UIC_ASYNC, OUTSTANDING_BUSY, REQUEST_PENDING, ZERO_SCSI,
};

static struct device_node node;
static struct device_driver driver;
static struct device device;
static struct scsi_device wlun;
static int platform_bus_type, host_lock;
static struct Scsi_Host host = { .host_lock = &host_lock };
static struct ufs_hba controller;
static enum fault fault, on_exit;
static struct shiba_ufs_counts delta;
static int depth, holds, samples, snapshots;
static char report[256];

static struct device_node *of_find_node_by_path(const char *path)
{
	assert(!strcmp(path, "/shiba-ufs-handoff/ufs@13200000"));
	if (fault == NO_NODE)
		return NULL;
	node.refs++;
	return &node;
}

static bool of_device_is_available(struct device_node *np)
{
	assert(np == &node && np->refs == 1);
	return fault != DISABLED;
}

static struct device *bus_find_device_by_of_node(int *bus, struct device_node *np)
{
	assert(bus == &platform_bus_type && np == &node && np->refs == 1);
	if (fault == NO_DEVICE)
		return NULL;
	device.refs++;
	return &device;
}

#define __free(fn) __attribute__((cleanup(release_##fn)))
static void release_device_node(struct device_node **np)
{
	assert(!device.refs && !depth);
	if (*np)
		(*np)->refs--;
}

static void release_put_device(struct device **dev)
{
	assert(node.refs == 1 && !depth);
	if (*dev)
		(*dev)->refs--;
}

/* Enforce the nesting order and detect release of unacquired locks. */
static bool take(void *lock, void *expected, int level, bool busy)
{
	assert(lock == expected && depth == level - 1 && device.refs == 1);
	if (busy)
		return false;
	depth++;
	return true;
}

static void drop(void *lock, void *expected, int level)
{
	assert(lock == expected && depth == level);
	depth--;
}

#define device_trylock(d) (++samples, take(d, &device, 1, fault == DEVICE_BUSY))
#define device_unlock(d) drop(d, &device, 1)
#define mutex_trylock(m) take(m, &controller.uic_cmd_mutex, 2, fault == UIC_BUSY)
#define mutex_unlock(m) drop(m, &controller.uic_cmd_mutex, 2)
#define spin_lock_irqsave(l, f) do { (f) = 1; take(l, &host_lock, 3, false); } while (0)
#define spin_unlock_irqrestore(l, f) do { assert((f) == 1); drop(l, &host_lock, 3); } while (0)
#define spin_trylock(l) take(l, &controller.outstanding_lock, 4, fault == OUTSTANDING_BUSY)
#define spin_unlock(l) do { drop(l, &controller.outstanding_lock, 4); snapshots++; } while (0)

#define dev_get_drvdata(d) (assert(depth == 1), (d)->drvdata)
#define shiba_ufs_data_guard_active() (fault != NO_GUARD)
#define shiba_ufs_controller_matches(d) ((d) == &device && fault != WRONG_CONTROLLER)
#define shiba_ufs_root_write_enabled() (fault != NO_ROOT)
#define ufshcd_is_link_active(h) ((h) == &controller && fault != LINK_OFF)
#define ufshcd_is_ufs_dev_active(h) ((h) == &controller && fault != UFS_OFF)
#define ufshcd_eh_in_progress(h) (assert((h) == &controller), fault == RECOVERY)
#define scsi_host_busy(s) (assert((s) == &host && depth == 3), fault == SCSI_BUSY)

static bool pm_runtime_active(struct device *dev)
{
	if (dev == &device) {
		assert(depth == 1);
		return fault != RUNTIME_OFF;
	}
	assert(dev == &wlun.sdev_gendev && depth == 3);
	return fault != WLUN_OFF;
}

static void inject(enum fault f)
{
	fault = f;
	driver.name = f == WRONG_DRIVER ? "other" : "exynos-ufshc";
	device.driver = f == UNBOUND ? NULL : &driver;
	device.drvdata = f == NO_HBA ? NULL : &controller;
	controller.dev = f == WRONG_DEVICE ? &wlun.sdev_gendev : &device;
	controller.host = f == NO_HOST ? NULL : &host;
	controller.mcq_enabled = f == MCQ;
	controller.is_powered = f != POWER_OFF;
	controller.scsi_host_added = f != NO_SCSI;
	controller.shutting_down = f == SHUTDOWN;
	controller.is_sys_suspended = f == SUSPENDED;
	controller.pm_op_in_progress = f == PM_BUSY;
	controller.ufshcd_state = f == NON_OPERATIONAL ? 0 : UFSHCD_STATE_OPERATIONAL;
	controller.ufs_device_wlun = f == NO_WLUN ? NULL : &wlun;
	controller.outstanding_tasks = f == TASK_PENDING;
	controller.active_uic_cmd = f == UIC_PENDING;
	controller.uic_async_done = f == UIC_ASYNC;
	controller.outstanding_reqs = f == REQUEST_PENDING;
	if (f == ZERO_SCSI)
		controller.shiba_submitted.scsi = 0;
}

static void msleep(unsigned int ms)
{
	assert(ms == 6000 && !holds && samples == 1 && snapshots == 1);
	assert(!depth && device.refs == 1 && node.refs == 1);
	holds++;
	/* These submissions complete before the second snapshot. */
	controller.shiba_submitted.scsi += delta.scsi;
	controller.shiba_submitted.mgmt += delta.mgmt;
	controller.shiba_submitted.tm += delta.tm;
	controller.shiba_submitted.uic += delta.uic;
	inject(on_exit);
}

#define pr_info(...) do { \
	size_t off = strlen(report); \
	int n = snprintf(report + off, sizeof(report) - off, __VA_ARGS__); \
	assert(n > 0 && (size_t)n < sizeof(report) - off); \
} while (0)

#include "ufs-freezer.h"

static int run(enum fault entry, enum fault exit, struct shiba_ufs_counts changes)
{
	controller.shiba_submitted = (struct shiba_ufs_counts){ 4294967297ULL, 11, 23, 41 };
	inject(entry);
	on_exit = exit;
	delta = changes;
	holds = samples = snapshots = 0;
	report[0] = '\0';
	int ret = shiba_ufs_check_freeze();

	assert(!depth && !device.refs && !node.refs);
	assert(holds == (entry == OK));
	assert(samples == (entry == OK ? 2 : entry >= DEVICE_BUSY));
	return ret;
}

/* Commands can finish inside the hold, leaving the queue empty at both ends.
 * Test each half of the 64-bit totals and allow only aggregate diagnostics.
 */
static void check_deltas(unsigned int shift)
{
	for (u64 mask = 0; mask < 16; mask++) {
		struct shiba_ufs_counts d = {
			.scsi = (mask & 1) << shift, .mgmt = (mask & 2) << shift,
			.tm = (mask & 4) << shift, .uic = (mask & 8) << shift,
		};
		char expected[sizeof(report)];

		assert(run(OK, OK, d) == (mask ? -EBUSY : 0));
		assert(snapshots == 2);
		snprintf(expected, sizeof(expected),
			 "shiba-ufs: totals scsi=4294967297 mgmt=11 tm=23 uic=41\n"
			 "shiba-ufs: frozen scsi=%llu mgmt=%llu tm=%llu uic=%llu\n",
			 d.scsi, d.mgmt, d.tm, d.uic);
		assert(!strcmp(report, expected));
	}
}

int main(void)
{
	const struct shiba_ufs_counts idle = { 0 };
	const char *refused = "shiba-ufs: freezer entry not idle or unavailable\n";

	assert(run(NO_NODE, OK, idle) == -ENODEV && !*report);
	assert(run(DISABLED, OK, idle) == -ENODEV && !*report);
	assert(run(NO_DEVICE, OK, idle) == -EBUSY && !strcmp(report, refused));
	for (enum fault f = DEVICE_BUSY; f <= ZERO_SCSI; f++) {
		assert(run(f, OK, idle) == -EBUSY && !strcmp(report, refused));
		assert(run(OK, f, idle) == -EBUSY);
		assert(!strcmp(report, "shiba-ufs: freezer exit not idle or unavailable\n"));
	}

	check_deltas(0);
	check_deltas(32);
	printf("UFS freezer: lookup, %d faults at each endpoint, 16 delta combinations at two widths passed\n",
	       ZERO_SCSI - DEVICE_BUSY + 1);
	return 0;
}

// SPDX-License-Identifier: GPL-2.0-only
/* Run the real queue drain, SCSI bus, disk and UFS dispatch on seven fake LUNs.
 * No media or command path exists. Entering a command helper is a failure.
 */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned long long u64, sector_t;
enum { ND = 4, BOOT = ND, RPMB, WL, N };
enum { UFS_UPIU_WLUN_ID = 0x80, UFS_UPIU_UFS_DEVICE_WLUN = 0xd0,
       UFS_UPIU_RPMB_WLUN = 0xc4, UFS_UPIU_BOOT_WLUN = 0xb0, SCSI_W_LUN_BASE = 0xc100 };
enum { TYPE_DISK, TYPE_WLUN, SDEV_RUNNING, SDEV_QUIESCE, SHOST_RUNNING, RPM_ACTIVE };
enum { BLK_MQ_REQ_NOWAIT = 1, BLK_MQ_REQ_PM = 4 };
static struct task_struct { bool plug; } task;
#define current (&task)
#include "owner.h"
struct device;
struct dev_pm_ops { int (*suspend)(struct device *), (*resume)(struct device *); };
struct device_driver { const char *name; const struct dev_pm_ops *pm; };
struct bus_type { const struct dev_pm_ops *pm; };
struct device {
	const struct bus_type *bus;
	const struct device_driver *driver;
	struct device *parent;
	void *drvdata;
	bool locked, pinned;
	struct { bool is_suspended, direct_complete; } power;
};
struct request_queue {
	struct scsi_device *queuedata;
	struct device *dev;
	struct gendisk *disk;
	int *tag_set;
	int pm_only, mq_freeze_depth, probes;
	bool entered;
};
struct gendisk {
	struct device dev;
	struct request_queue *queue;
	void *private_data;
	sector_t sectors;
};
struct scsi_disk {
	struct scsi_device *device;
	struct gendisk *disk;
	bool media_present, WCE, suspended;
};
struct scsi_device {
	struct device sdev_gendev;
	struct Scsi_Host *host;
	struct request_queue *request_queue;
	struct task_struct *quiesced_by;
	u64 lun;
	int channel, id, type, sdev_state, refs;
	bool state_mutex, is_visible, requeue_work, silence_suspend;
	bool manage_system_start_stop, manage_runtime_start_stop, force_runtime_start_on_system_start;
};
struct Scsi_Host {
	struct device *dma_dev;
	struct ufs_hba *priv;
	int tag_set, refs;
	bool scan_mutex, host_self_blocked;
};
struct ufs_hba {
	struct device *dev;
	struct Scsi_Host *host;
	struct scsi_device *ufs_device_wlun, *ufs_rpmb_wlun;
	bool host_sem, is_sys_suspended, eh_work, eeh_work, complete_put;
	struct { bool closed, owner; } shiba_rpmb;
	struct { bool lock; } dev_cmd;
	struct { bool work; } ufs_rtc_update_work;
#include "counts.h"
};

static struct scsi_device units[N];
static struct request_queue queues[N];
static struct gendisk media[ND];
static struct scsi_disk disks[ND];
static struct Scsi_Host host;
static struct ufs_hba hba;
static struct device controller;
static bool noio;
static unsigned long jiffies;
static struct device *busy, *pin_fail, *missing;
static struct request_queue *timeout;
static const char *phases[] = { "device suspend", "host suspend", "host resume", "device resume" };
static int phase_index, fail_phase, fail_disk, skip_disk, fail_resume;
static int attempts, completed, resumed, pm_stack[N];

#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define ARRAY_SIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))
#define WARN_ON_ONCE(c) assert(!(c))
#define dev_get_drvdata(d) (assert((d)->locked || ((d) == &controller && (d)->pinned)), (d)->drvdata)
#define dev_dbg(...) ((void)0)
#define dev_err(...) ((void)0)
static bool device_trylock(struct device *d)
{
	assert(!d->locked);
	if (controller.pinned && d == busy)
		return false;
	d->locked = true;
	return true;
}

static void device_unlock(struct device *d)
{
	assert(d->locked);
	d->locked = false;
}

#define mutex_trylock(m) (assert(!*(m)), *(m) = true)
#define mutex_lock(m) assert(mutex_trylock(m))
#define mutex_unlock(m) do { assert(*(m)); *(m) = false; } while (0)
#define mutex_is_locked(m) (*(m))
#define work_busy(w) (*(w))
#define spin_lock_irqsave(l, f) ((f) = 1)
#define spin_unlock_irqrestore(l, f) assert((f) == 1)
#define pm_runtime_active(d) ((d)->locked)
#define pm_runtime_suspended(d) false
#define pm_request_resume(d) assert(false)
#define scsi_get_host_state(h) SHOST_RUNNING
#define scsi_host_in_recovery(h) false
#define shost_priv(h) ((h)->priv)
#define scsi_host_get(h) (assert(!(h)->refs++), (h))
#define scsi_host_put(h) assert((h)->refs-- == 1)
#define scsi_device_get(s) (assert(!(s)->refs++), 0)
#define scsi_device_put(s) assert((s)->refs-- == 1)
#define scsi_device_is_pseudo_dev(s) false
#define scsi_is_wlun(l) ((l) >= SCSI_W_LUN_BASE)
#define __shost_for_each_device(s, h) for (int idx = 0; idx < N && ((s) = &units[idx]); idx++)
#define to_scsi_device(d) ((struct scsi_device *)(d))
#define scsi_is_sdev_device(d) ((d) != &controller)
#define queue_is_mq(q) true
#define blk_queue_dying(q) false
#define blk_queue_quiesced(q) false
#define blk_queue_pm_only(q) ((q)->pm_only)
#define queue_rpm_status(q) RPM_ACTIVE
#define blk_queue_registered(q) (!!(q)->disk)
#define queue_logical_block_size(q) 4096
#define queue_physical_block_size(q) 4096
#define disk_to_dev(d) (&(d)->dev)
#define disk_live(d) true
#define get_disk_ro(d) ((d) != media)
#define get_capacity(d) ((d)->sectors)
#define memalloc_noio_save() (assert(!noio), noio = true)
#define memalloc_noio_restore(f) do { assert(noio && (f)); noio = false; } while (0)
#define msecs_to_jiffies(t) (t)
#define time_after_eq(a, b) ((a) >= (b))
#define blk_freeze_queue_start(q) assert(!(q)->mq_freeze_depth++)
#define blk_mq_freeze_queue_wait_timeout(q, t) (assert((t) == 500), (q) != timeout)
#define blk_mq_unfreeze_queue_nomemrestore(q) assert((q)->mq_freeze_depth-- == 1)
#define blk_set_pm_only(q) assert(!(q)->pm_only++)
#define blk_clear_pm_only(q) assert((q)->pm_only-- == 1)
#define blk_mq_freeze_queue(q) (assert((q)->mq_freeze_depth++ == 1), 1)
#define synchronize_rcu() ((void)0)
#define blk_mq_unfreeze_queue(q, f) assert((f) == 1 && (q)->mq_freeze_depth-- == 2)
#define blk_queue_exit(q) do { assert((q)->entered); (q)->entered = false; } while (0)
static int scsi_device_set_state(struct scsi_device *s, int state)
{
	assert(s->state_mutex && s->sdev_state != state);
	s->sdev_state = state;
	return 0;
}

#include "scsi-pm.h"
#include "bus.h"

static int blk_queue_enter(struct request_queue *q, int flags)
{
	assert(!q->entered && !q->mq_freeze_depth);
	q->probes++;
	if (q->pm_only && !(flags & BLK_MQ_REQ_PM))
		return -EAGAIN;
	q->entered = true;
	return 0;
}

static struct scsi_device *scsi_device_lookup(struct Scsi_Host *h, int channel, int id, u64 lun)
{
	assert(h == &host && host.scan_mutex && noio && !channel && !id);
	for (int i = ND; i < N; i++) {
		if (units[i].lun != lun || &units[i].sdev_gendev == missing)
			continue;
		assert(!scsi_device_get(&units[i]));
		return &units[i];
	}
	return NULL;
}

static int pm_runtime_get_if_active(struct device *dev)
{
	assert(noio && !dev->pinned);
	if (dev == pin_fail)
		return 0;
	dev->pinned = true;
	return 1;
}

static void pm_runtime_put_noidle(struct device *dev)
{
	assert(dev->pinned && !hba.host_sem && !shiba_ufs_callback_owner);
	dev->pinned = false;
}

static int shiba_ufs_sample(struct device *dev, struct shiba_ufs_counts *out)
{
	assert(dev == &controller);
	*out = hba.shiba_submitted;
	return 0;
}

#include "shiba-ufs-queues.h"

static const struct dev_pm_ops sd_pm_ops;
static const struct { struct device_driver gendrv; } sd_template = { { "sd", &sd_pm_ops } };
#define sd_printk(...) ((void)0)
#define sd_sync_cache(...) (assert(false), -EINVAL)
#define sd_start_stop_device(...) (assert(false), -EINVAL)
#define sd_resume(...) assert(false)
#include "sd.h"

static int disk_suspend(struct device *d)
{
	int index = to_scsi_device(d) - units;

	if (index == fail_disk)
		return -EBUSY;
	/* A false success must be caught by the driver's suspended check. */
	return index == skip_disk ? 0 : sd_suspend_system(d);
}

static const struct dev_pm_ops sd_pm_ops = { disk_suspend, sd_resume_system };

#define IS_ENABLED(x) defined_##x
#define defined_CONFIG_SHIBA_UFS_FREEZER_TEST 1
#define defined_CONFIG_SHIBA_RAM_UFS_TEST 0
#define defined_CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP 0
#define ufshcd_suspend(...) (assert(false), -EINVAL)
#define ufshcd_resume(...) (assert(false), -EINVAL)
#define __ufshcd_wl_suspend(...) (assert(false), -EINVAL)
#define __ufshcd_wl_resume(...) (assert(false), -EINVAL)
#define down_trylock(sem) (assert(!*(sem)), *(sem) = true, 0)
#define up(sem) do { assert(*(sem)); *(sem) = false; } while (0)
typedef int ktime_t;
#define ktime_get() 0
#define trace_ufshcd_wl_suspend(...) ((void)start)
#define trace_ufshcd_wl_resume(...) ((void)start)
#define trace_ufshcd_system_suspend(...) ((void)start)
#define trace_ufshcd_system_resume(...) ((void)start)

static int shiba_ufs_retained(struct ufs_hba *h, const char *phase, bool suspended, bool asleep)
{
	assert(h == &hba && h->is_sys_suspended == suspended && !asleep);
	assert(h->host_sem && shiba_ufs_callback_owner == current && noio);
	assert(attempts == N && controller.pinned);
	for (int i = 0; i < ND; i++)
		assert(disks[i].suspended == (i != skip_disk));
	/* A failed host suspend goes straight to the WLUN resume. */
	if (fail_phase == 1 && phase_index == 2)
		phase_index++;
	assert(phase_index < ARRAY_SIZE(phases) && !strcmp(phase, phases[phase_index]));
	return phase_index++ == fail_phase ? -EBUSY : 0;
}
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
enum { SHIBA_DPM_UFS };
static bool marked[2];

static int shiba_dpm_mark(int path, bool resume)
{
	assert(path == SHIBA_DPM_UFS && controller.locked && !marked[resume]);
	assert(marked[0] == resume && shiba_ufs_callback_owner == current);
	marked[resume] = true;
	return 0;
}
#endif
#include "ufs-pm.h"

/* Observe the actual bus callbacks, including rollback after a failed
 * driver suspend. Successful calls must unwind only once in reverse order.
 */
static int bus_suspend(struct device *dev)
{
	struct scsi_device *s = to_scsi_device(dev);

	assert(s == &units[attempts++] && !resumed);
	assert(noio && host.scan_mutex && shiba_ufs_callback_owner == current);
	for (int i = 0; i < N; i++) {
		assert(units[i].sdev_gendev.pinned);
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
		assert(units[i].sdev_gendev.locked == (&units[i] == s));
#else
		assert(units[i].sdev_gendev.locked);
#endif
		assert(units[i].refs == 1 && units[i].quiesced_by == current);
		assert(queues[i].pm_only == 1 && !queues[i].mq_freeze_depth);
	}
	int ret = scsi_bus_suspend(dev);

	if (!ret)
		pm_stack[completed++] = s - units;
	else
		assert(!s->quiesced_by && !s->request_queue->pm_only);
	return ret;
}

static int bus_resume(struct device *dev)
{
	struct scsi_device *s = to_scsi_device(dev);

	assert(resumed < completed && s == &units[pm_stack[completed - 1 - resumed++]]);
	assert(dev->locked && dev->pinned && s->quiesced_by == current);
	assert(shiba_ufs_callback_owner == current && noio && host.scan_mutex);
	int ret = scsi_bus_resume(dev);

	assert(!s->quiesced_by && !s->request_queue->pm_only);
	return s - units == fail_resume ? -EIO : ret;
}

#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
/* Model the synchronous PM core around the actual SCSI bus and UFS callbacks.
 * Keep fault injection local to the PM core's two storage checkpoints.
 */
static bool *poison;
static int poison_suspend, abort_before;
static struct device *lock_fail;

static bool checkpoint(bool (*check)(void *, bool), void *ctx, bool suspended)
{
	bool inject = poison_suspend == suspended;

	assert(!controller.locked && controller.pinned && shiba_ufs_callback_owner == current);
	for (int i = 0; i < N; i++)
		assert(!units[i].sdev_gendev.locked && units[i].sdev_gendev.pinned);
	if (inject) {
		if (poison)
			*poison = !*poison;
		busy = lock_fail;
	}
	bool valid = check(ctx, suspended);
	if (inject) {
		assert(!valid);
		if (poison)
			*poison = !*poison;
		busy = NULL;
	}
	return valid;
}

static int shiba_dpm_cycle(bool (*check)(void *, bool), void *ctx)
{
	int ret = -EBUSY;

	assert(hba.complete_put && controller.pinned && !controller.locked);
	assert(shiba_ufs_callback_owner == current && host.scan_mutex && noio);
	for (int i = 0; i < N; i++) {
		assert(!units[i].sdev_gendev.locked && units[i].sdev_gendev.pinned);
		assert(units[i].quiesced_by == current);
	}
	for (int i = 0; i < N; i++) {
		struct device *dev = &units[i].sdev_gendev;

		if (i == abort_before)
			goto resume;
		assert(device_trylock(dev));
		int err = dev->bus->pm->suspend(dev);
		device_unlock(dev);
		if (err)
			goto resume;
		dev->power.is_suspended = true;
	}
	assert(device_trylock(&controller));
	ret = ufshcd_system_suspend(&controller);
	device_unlock(&controller);
	if (!ret) {
		assert(marked[0]);
		controller.power.is_suspended = true;
		if (!checkpoint(check, ctx, true))
			ret = -EIO;
		assert(device_trylock(&controller));
		if (ufshcd_system_resume(&controller))
			ret = -EIO;
		else
			assert(marked[1]);
		device_unlock(&controller);
		controller.power.is_suspended = false;
	}
resume:
	for (int i = N - 1; i >= 0; i--) {
		struct device *dev = &units[i].sdev_gendev;

		if (!dev->power.is_suspended)
			continue;
		assert(device_trylock(dev));
		if (dev->bus->pm->resume(dev))
			ret = -EIO;
		device_unlock(dev);
		dev->power.is_suspended = false;
	}
	if (!checkpoint(check, ctx, false))
		ret = -EIO;
	return ret;
}
#endif

static int reports;
#define pr_info(msg) do { \
	assert(!strcmp(msg, "shiba-ufs: scsi bus suspended=7 resumed=7 disks=4 unbound=2 host=1\n")); \
	reports++; \
} while (0)
#include "shiba-scsi-pm.h"

static void setup(void)
{
	static const struct dev_pm_ops bus_ops = { bus_suspend, bus_resume };
	static const struct bus_type bus = { &bus_ops };
	static const struct dev_pm_ops wl_ops = { ufshcd_wl_suspend, ufshcd_wl_resume };
	static const struct device_driver wl = { "ufs_device_wlun", &wl_ops };
	static const struct device_driver driver = { "exynos-ufshc", NULL };
	static const sector_t sectors[ND] = { 499490816, 65536, 65536, 8192 };
	static const u64 luns[N] = { 0, 1, 2, 3, 0xc130, 0xc144, 0xc150 };

	phase_index = 0;
	timeout = NULL;
	busy = pin_fail = missing = NULL;
	fail_phase = fail_disk = skip_disk = fail_resume = -1;
	attempts = completed = resumed = reports = 0;
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
	poison = NULL;
	lock_fail = NULL;
	poison_suspend = abort_before = -1;
	marked[0] = marked[1] = false;
#endif
	controller = (struct device){ .driver = &driver, .drvdata = &hba };
	host = (struct Scsi_Host){ .dma_dev = &controller, .priv = &hba };
	hba = (struct ufs_hba){
		.dev = &controller, .host = &host, .ufs_device_wlun = &units[WL], .complete_put = true,
		.ufs_rpmb_wlun = &units[RPMB], .shiba_rpmb.closed = true,
	};
	for (int i = 0; i < N; i++) {
		struct device *dev = &units[i].sdev_gendev;

		units[i] = (struct scsi_device){
			.host = &host, .request_queue = &queues[i], .lun = luns[i],
			.type = i < ND ? TYPE_DISK : TYPE_WLUN, .sdev_state = SDEV_RUNNING,
			.is_visible = true, .sdev_gendev.bus = &bus,
		};
		queues[i] = (struct request_queue){
			.queuedata = &units[i], .dev = dev, .tag_set = &host.tag_set,
		};
		if (i == WL)
			dev->driver = &wl;
		if (i >= ND)
			continue;
		dev->driver = &sd_template.gendrv;
		dev->drvdata = &disks[i];
		queues[i].disk = &media[i];
		media[i] = (struct gendisk){
			.dev.parent = dev, .queue = &queues[i], .private_data = &disks[i],
			.sectors = sectors[i],
		};
		disks[i] = (struct scsi_disk){
			.device = &units[i], .disk = &media[i], .media_present = true,
		};
	}
}

static void run(bool success, int expected)
{
	int ret = shiba_ufs_drain(&controller, &hba.shiba_submitted);

	assert((ret == 0) == success && reports == success);
	assert(attempts == expected && resumed == completed);
	assert(phase_index == (expected < N ? 0 : fail_phase == 0 ? 1 : ARRAY_SIZE(phases)));
	assert(!shiba_ufs_callback_owner && !noio && !host.scan_mutex && !host.refs);
	assert(!controller.locked && !controller.pinned && !hba.host_sem && !hba.is_sys_suspended);
	assert(hba.complete_put && !controller.power.is_suspended);
	for (int i = 0; i < N; i++) {
		struct scsi_device *s = &units[i];

		assert(!s->refs && !s->sdev_gendev.locked && !s->sdev_gendev.pinned);
		assert(!s->sdev_gendev.power.is_suspended);
		assert(s->sdev_state == SDEV_RUNNING && !s->quiesced_by && !s->state_mutex);
		assert(!queues[i].pm_only && !queues[i].mq_freeze_depth && !queues[i].entered);
		if (i < ND)
			assert(!disks[i].suspended);
		if (success)
			assert(queues[i].probes == (i < ND ? 8 : 4));
	}
}

int main(void)
{
	setup();
	run(true, N);
	assert(completed == N);
#define REFUSE(change) do { setup(); change; run(false, 0); } while (0)
	REFUSE(pin_fail = &controller);
	REFUSE(hba.ufs_device_wlun = NULL);
	REFUSE(hba.shiba_rpmb.closed = false);
	for (int i = 0; i < N; i++) {
		REFUSE(pin_fail = &units[i].sdev_gendev);
		REFUSE(busy = &units[i].sdev_gendev);
		REFUSE(units[i].sdev_gendev.bus = NULL);
		REFUSE(timeout = &queues[i]);
		if (i < ND) {
			REFUSE(disks[i].WCE = true);
			REFUSE(disks[i].media_present = false);
			REFUSE(units[i].manage_system_start_stop = true);
			setup();
			fail_disk = i;
			run(false, i + 1);
			assert(completed == i);
			setup();
			skip_disk = i;
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
			/* The PM core checks all disks after the full suspend walk. */
			run(false, N);
			assert(completed == N);
#else
			run(false, i + 1);
			assert(completed == i + 1);
#endif
		} else {
			REFUSE(missing = &units[i].sdev_gendev);
			REFUSE(units[i].sdev_gendev.driver = &sd_template.gendrv);
		}
		setup();
		fail_resume = i;
		run(false, N);
		assert(completed == N);
	}
#undef REFUSE
	for (int i = 0; i < ARRAY_SIZE(phases); i++) {
		setup();
		fail_phase = i;
		run(false, N);
		assert(completed == N - (i == 0));
	}
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
	for (int i = 0; i < N; i++) {
		setup();
		abort_before = i;
		run(false, i);
		assert(completed == i);
	}
	for (int phase = 0; phase <= 1; phase++) {
#define POISON(change) do { setup(); poison_suspend = phase; change; run(false, N); } while (0)
		POISON(poison = &hba.complete_put);
		POISON(poison = &hba.is_sys_suspended);
		POISON(poison = &controller.power.direct_complete);
		POISON(poison = &controller.power.is_suspended);
		for (int i = 0; i < N; i++) {
			struct device *dev = &units[i].sdev_gendev;

			POISON(lock_fail = dev);
			POISON(poison = &dev->power.direct_complete);
			POISON(poison = &dev->power.is_suspended);
			POISON(poison = &units[i].requeue_work);
			if (i < ND)
				POISON(poison = &disks[i].suspended);
		}
#undef POISON
	}
	puts("Phosh SCSI device PM: per-device locks, both checkpoints and partial rollback passed");
#else
	puts("Phosh SCSI: seven bus callbacks, disk command guards and reverse rollback passed");
#endif
	return 0;
}

// SPDX-License-Identifier: GPL-2.0-only
/* Host-only UFS state. No command descriptors, media or data buffers. */
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

typedef unsigned long long u64;
typedef unsigned char u8;
typedef unsigned short u16;
typedef u64 sector_t;
enum { UFSHCD_STATE_OPERATIONAL = 1, TYPE_DISK, SHOST_RUNNING, RPM_ACTIVE, TYPE_WLUN };
enum { UFS_UPIU_WLUN_ID = 0x80, UFS_UPIU_UFS_DEVICE_WLUN = 0xd0, SCSI_W_LUN_BASE = 0xc100 };
enum scsi_device_state { SDEV_RUNNING = 1, SDEV_QUIESCE };
typedef unsigned int blk_mq_req_flags_t;
enum { BLK_MQ_REQ_NOWAIT = 1, BLK_MQ_REQ_PM = 4 };
enum { LUNS = 4 };
static struct task_struct { bool plug; } task, other;
#define current (&task)
#include "owner.h"
struct device_node { int refs; };
struct device_driver { const char *name; };
struct device {
	struct device_driver *driver;
	struct device *parent;
	void *drvdata;
	bool busy, inactive;
	int refs;
};
struct gendisk {
	struct device dev;
	struct request_queue *queue;
	void *private_data;
	sector_t capacity;
	bool ro, live;
};
struct request_queue {
	int mq_freeze_depth, *tag_set, block_size, physical_size, rpm;
	struct scsi_device *queuedata;
	struct device *dev;
	struct gendisk *disk;
	bool mq, registered, dying, quiesced, drained;
	int pm_only, probes;
};
struct scsi_device {
	struct device sdev_gendev;
	struct Scsi_Host *host;
	struct request_queue *request_queue;
	u64 lun;
	int channel, id, type, refs, state_mutex;
	enum scsi_device_state sdev_state;
	struct task_struct *quiesced_by;
	bool pseudo, get_failed, is_visible, requeue_work;
};
struct Scsi_Host {
	int *host_lock, refs, tag_set, state, scan_mutex;
	struct device *dma_dev;
	struct ufs_hba *priv;
	bool recovery, host_self_blocked, get_failed;
};
struct ufs_hba {
	struct device *dev;
	struct Scsi_Host *host;
	struct scsi_device *ufs_device_wlun;
	bool mcq_enabled, is_powered, scsi_host_added, shutting_down;
	bool is_sys_suspended, pm_op_in_progress, active_uic_cmd, uic_async_done;
	bool host_sem, is_irq_enabled;
	struct { bool b_rpm_dev_flush_capable; } dev_info;
	int ufshcd_state, uic_cmd_mutex, outstanding_lock;
	unsigned long outstanding_tasks, outstanding_reqs;
	struct { int lock; bool closed, owner; } shiba_rpmb;
	struct { bool lock; } dev_cmd;
	bool eh_work, eeh_work;
	struct { bool work; } ufs_rtc_update_work;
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
static struct scsi_device wlun, rpmb, pseudo, disks[LUNS];
static struct scsi_device *order[] = {
	&wlun, &disks[2], &disks[0], &pseudo, &disks[3], &rpmb, &disks[1], NULL,
};
static struct gendisk media[LUNS];
static struct device_driver sd = { .name = "sd" };
static struct device_driver wl_driver = { .name = "ufs_device_wlun" };
static struct device *const wdev = &wlun.sdev_gendev;
static bool host_pinned, wl_pinned;
static struct device *fail_pin;
static int pin_error;
static bool fail_sem, owner_busy, wl_removed;
static int sem_attempts;
static char calls[5];
static unsigned int fail_calls, fail_trylocks, callback_locks;
static bool scanning;
static struct device *locked;
static int platform_bus_type, host_lock;
static struct Scsi_Host host = { .host_lock = &host_lock };
static struct ufs_hba controller;
static enum fault fault, on_exit;
static struct shiba_ufs_counts delta;
static int lock_depth, holds, samples, snapshots;
static char report[512];
#define DRAINED \
	"shiba-ufs: retained device_suspend=1 host_suspend=1 host_resume=1 device_resume=1\n" \
	"shiba-ufs: wlun drained=1 quiesced=1 pm_only=1 resumed=1 released=1\n" \
	"shiba-ufs: queues drained=4 quiesced=4 pm_only=4 resumed=4 released=4\n"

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
	assert(!device.refs && !lock_depth);
	if (*np)
		(*np)->refs--;
}

static void release_put_device(struct device **dev)
{
	assert(node.refs == 1 && !lock_depth);
	if (*dev)
		(*dev)->refs--;
}

/* Enforce the nesting order and detect release of unacquired locks. */
static bool take(void *lock, void *expected, int level, bool busy)
{
	assert(lock == expected && lock_depth == level - 1 && device.refs == 1);
	if (busy)
		return false;
	lock_depth++;
	return true;
}

static void drop(void *lock, void *expected, int level)
{
	assert(lock == expected && lock_depth == level);
	lock_depth--;
}

static bool device_trylock(struct device *dev)
{
	assert(!locked);
	if (dev == &device) {
		samples++;
		if (fault == DEVICE_BUSY)
			return false;
	} else {
		assert(scanning && host.refs == 1);
		if (dev == wdev) {
			assert(wlun.refs == 1);
			if (wl_removed)
				controller.ufs_device_wlun = NULL;
		}
		if (dev->busy)
			return false;
	}
	locked = dev;
	return take(dev, locked, 1, false);
}

static void device_unlock(struct device *dev)
{
	assert(!host_pinned && !wl_pinned && !controller.host_sem);
	drop(dev, locked, 1);
	locked = NULL;
}

static bool mutex_trylock(int *lock)
{
	if (lock == &host.scan_mutex) {
		assert(!scanning && !lock_depth && host.refs == 1);
		scanning = !host.scan_mutex;
		return scanning;
	}
	return take(lock, &controller.uic_cmd_mutex, 2, fault == UIC_BUSY);
}

static int *state_lock;

static void mutex_unlock(int *lock)
{
	if (state_lock) {
		drop(lock, state_lock, state_lock == &wlun.state_mutex ? 2 : 1);
		state_lock = NULL;
	} else if (lock == &host.scan_mutex) {
		assert(scanning && !lock_depth);
		scanning = false;
	} else {
		drop(lock, &controller.uic_cmd_mutex, 2);
	}
}

static int *irq_lock;
static unsigned long irqsave(int *lock)
{
	assert(!irq_lock);
	irq_lock = lock;
	if (locked == wdev) {
		assert(scanning && (lock == &host_lock || lock == &controller.shiba_rpmb.lock));
		take(lock, lock, 2, false);
		return 2;
	}
	if (lock_depth) {
		take(lock, &host_lock, 3, false);
		return 3;
	}
	assert(scanning && (lock == &host_lock || lock == &controller.shiba_rpmb.lock));
	take(lock, lock, 1, false);
	return 1;
}

#define spin_lock_irqsave(l, f) ((f) = irqsave(l))
#define spin_unlock_irqrestore(l, f) do { drop(l, irq_lock, f); irq_lock = NULL; } while (0)
static bool spin_trylock(int *lock)
{
	bool busy = fault == OUTSTANDING_BUSY;

	assert(irq_lock == &host_lock);
	if (locked == wdev) {
		if (controller.host_sem) {
			unsigned int bit = 1U << strlen(calls);

			assert(!(callback_locks & bit));
			callback_locks |= bit;
			busy |= !!(fail_trylocks & bit);
		}
		return take(lock, &controller.outstanding_lock, 3, busy);
	}
	return take(lock, &controller.outstanding_lock, 4, busy);
}

static void spin_unlock(int *lock)
{
	assert(irq_lock == &host_lock);
	if (locked == wdev) {
		drop(lock, &controller.outstanding_lock, 3);
		return;
	}
	drop(lock, &controller.outstanding_lock, 4);
	snapshots++;
}

#define dev_get_drvdata(d) (assert(lock_depth == 1 && (locked == (d) || \
	((d) == &device && locked == wdev && host_pinned && wl_pinned))), (d)->drvdata)
#define shiba_ufs_data_guard_active() (fault != NO_GUARD)
#define shiba_ufs_controller_matches(d) ((d) == &device && fault != WRONG_CONTROLLER)
#define shiba_ufs_root_write_enabled() (fault != NO_ROOT)
#define ufshcd_is_link_active(h) ((h) == &controller && fault != LINK_OFF)
#define ufshcd_is_ufs_dev_active(h) ((h) == &controller && fault != UFS_OFF)
#define ufshcd_eh_in_progress(h) (assert((h) == &controller), fault == RECOVERY)
#define scsi_host_busy(s) (assert((s) == &host && irq_lock == &host_lock && \
	lock_depth == (locked == wdev ? 2 : 3)), fault == SCSI_BUSY)

static bool pm_runtime_active(struct device *dev)
{
	if (dev != &wlun.sdev_gendev) {
		assert(lock_depth == 1 && locked == dev);
		return dev == &device ? fault != RUNTIME_OFF : !dev->inactive;
	}
	assert((lock_depth == 3 && irq_lock == &host_lock) || (locked == wdev && lock_depth == 1));
	return fault != WLUN_OFF && (lock_depth == 3 || !dev->inactive);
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

/* Discovery uses the host list, deliberately out of LUN order. Only the
 * callback trial may acquire the device WLUN. RPMB must remain untouched.
 */
#define shost_priv(h) ((h)->priv)
#define scsi_get_host_state(h) ((h)->state)
#define scsi_host_in_recovery(h) ((h)->recovery)
#define mutex_is_locked(l) (*(l))
#define work_busy(w) (*(w))
#define scsi_is_wlun(l) (((l) & 0xff00) == 0xc100)
#define scsi_device_is_pseudo_dev(s) ((s)->pseudo)
#define __shost_for_each_device(s, h) \
	for (int idx = 0; (s = order[idx]); idx++)
#define queue_is_mq(q) ((q)->mq)
#define blk_queue_registered(q) ((q)->registered)
#define blk_queue_dying(q) ((q)->dying)
#define blk_queue_quiesced(q) ((q)->quiesced)
#define blk_queue_pm_only(q) ((q)->pm_only)
#define queue_rpm_status(q) ((q)->rpm)
#define queue_logical_block_size(q) ((q)->block_size)
#define queue_physical_block_size(q) ((q)->physical_size)
#define disk_to_dev(d) (&(d)->dev)
#define disk_live(d) ((d)->live)
#define get_disk_ro(d) ((d)->ro)
#define get_capacity(d) ((d)->capacity)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))

static struct Scsi_Host *scsi_host_get(struct Scsi_Host *h)
{
	assert(h == &host && locked == &device && !h->refs);
	if (h->get_failed)
		return NULL;
	h->refs++;
	return h;
}

static void scsi_host_put(struct Scsi_Host *h)
{
	assert(h == &host && h->refs == 1 && !lock_depth && !scanning);
	for (int i = 0; i < LUNS; i++)
		assert(!disks[i].refs);
	h->refs--;
}

static void check_pm_window(void);

static int scsi_device_get(struct scsi_device *s)
{
	assert(scanning && irq_lock == &host_lock);
	assert(!s->pseudo && !s->refs);
	if (s == &wlun)
		check_pm_window();
	else
		assert(!scsi_is_wlun(s->lun));
	if (s->get_failed)
		return -ENODEV;
	s->refs++;
	return 0;
}

static void scsi_device_put(struct scsi_device *s)
{
	assert(!lock_depth && host.refs == 1 && s->refs == 1);
	if (s == &wlun)
		check_pm_window();
	s->refs--;
}

/* Start near rollover so even a short wait exercises unsigned deadlines. */
static struct request_queue queues[LUNS];
static struct request_queue *stack[LUNS];
static int starts, waits, releases, noio, fail_wait, stall_start, expire_wait;
static int fail_frozen, fail_released, external, race_freeze;
static bool race_host, race_command;
static struct shiba_ufs_counts during;
enum scsi_fault {
	NONE, QUIESCE_FAILED, EXTRA_PM, WRONG_STATE, NORMAL_ACCEPTED, NORMAL_ERROR,
	PM_DENIED, RESUME_FAILED, NORMAL_STILL_DENIED, PM_STILL_DENIED,
};
static enum scsi_fault scsi_fault;
/* No block disk or registration on the device WLUN. Its independent
 * deadline begins after the disk drain, within the same no-I/O scope.
 */
static struct request_queue wl_queue;
static struct {
	bool started, waited, released, quiesced, resumed;
	enum scsi_fault scsi;
	enum { WL_OK, WL_STALL, WL_TIMEOUT, WL_EXPIRED, WL_DYING, WL_QUIESCED } fault;
} wl;
static int quiesced, resumed, fault_lun;
static struct request_queue *entered;
static bool pm_activity, pm_busy, pm_recovery;
static unsigned long jiffies, expected_deadline;
#define time_after_eq(a, b) ((long)((a) - (b)) >= 0)
#define msecs_to_jiffies(ms) (((ms) + 3UL) / 4)

static void check_wl_pins(void)
{
	check_pm_window();
	assert(locked == wdev && lock_depth == 1 && wlun.refs == 1);
	assert(host_pinned && wl_pinned && !controller.host_sem);
}

static unsigned int memalloc_noio_save(void)
{
	assert(!noio && !starts && !lock_depth && scanning && snapshots == 1);
	for (int i = 0; i < LUNS; i++)
		assert(disks[i].refs == 1);
	noio = 1;
	expected_deadline = jiffies + msecs_to_jiffies(500);
	if (race_freeze >= 0) {
		external = race_freeze;
		queues[external].mq_freeze_depth++;
	}
	return 0x40;
}

static void memalloc_noio_restore(unsigned int flags)
{
	assert(noio && flags == 0x40 && starts == releases);
	noio = 0;
}

static void blk_freeze_queue_start(struct request_queue *q)
{
	if (q == &wl_queue) {
		check_wl_pins();
		assert(!wl.started && !q->mq_freeze_depth && !q->pm_only);
		wl.started = true;
		expected_deadline = jiffies + msecs_to_jiffies(500);
		jiffies += wl.fault == WL_STALL ? msecs_to_jiffies(500) : 1;
		q->mq_freeze_depth++;
		return;
	}
	assert(noio && !lock_depth && scanning && !q->mq_freeze_depth && !releases && starts < LUNS);
	assert(q == &queues[starts] && disks[starts].refs == 1);
	jiffies += starts == stall_start ? msecs_to_jiffies(500) : 1;
	stack[starts++] = q;
	q->mq_freeze_depth++;
}

static int blk_mq_freeze_queue_wait_timeout(struct request_queue *q,
					    unsigned long timeout)
{
	assert(timeout && q->mq_freeze_depth == 1);
	assert(timeout <= msecs_to_jiffies(500) && jiffies + timeout == expected_deadline);
	if (q == &wl_queue) {
		check_wl_pins();
		assert(wl.started && !wl.waited && !wl.released);
		wl.waited = true;
		if (wl.fault == WL_TIMEOUT || wl.fault == WL_EXPIRED) {
			jiffies = expected_deadline;
			return wl.fault == WL_EXPIRED;
		}
		q->drained = true;
		q->dying = wl.fault == WL_DYING;
		jiffies += 2;
		return timeout - 2;
	}
	assert(noio && !lock_depth && scanning && !releases && waits < starts && stack[waits] == q);
	assert(starts == LUNS && disks[waits].refs == 1);
	if (waits == expire_wait) {
		waits++;
		jiffies = expected_deadline;
		return 1;
	}
	if (waits++ == fail_wait) {
		jiffies += timeout;
		return 0;
	}
	q->drained = true;
	jiffies += 2;
	if (waits == LUNS) {
		if (fail_frozen >= 0)
			queues[fail_frozen].dying = true;
		host.recovery = race_host;
		controller.outstanding_reqs = race_command;
		controller.shiba_submitted.scsi += during.scsi;
		controller.shiba_submitted.mgmt += during.mgmt;
		controller.shiba_submitted.tm += during.tm;
		controller.shiba_submitted.uic += during.uic;
	}
	return timeout - 2;
}

static void blk_mq_unfreeze_queue_nomemrestore(struct request_queue *q)
{
	if (q == &wl_queue) {
		check_wl_pins();
		assert(wl.started && !wl.released && q->mq_freeze_depth == 1);
		assert(wl.quiesced == !!wlun.quiesced_by && q->pm_only == wl.quiesced);
		wl.released = true;
		q->mq_freeze_depth--;
		q->drained = false;
		q->quiesced = wl.fault == WL_QUIESCED;
		if (wl.scsi == EXTRA_PM)
			q->pm_only++;
		if (wl.scsi == WRONG_STATE)
			wlun.sdev_state = SDEV_RUNNING;
		return;
	}
	assert(noio && !lock_depth && scanning && releases < starts && q == stack[starts - releases - 1]);
	assert(q->mq_freeze_depth == 1 && q->queuedata->refs == 1);
	q->mq_freeze_depth--;
	q->drained = false;
	releases++;
	if (releases == LUNS && fail_released >= 0)
		queues[fail_released].quiesced = true;
	if (releases == LUNS && quiesced == LUNS) {
		if (scsi_fault == EXTRA_PM)
			queues[fault_lun].pm_only++;
		if (scsi_fault == WRONG_STATE)
			disks[fault_lun].sdev_state = SDEV_RUNNING;
		if (pm_activity)
			controller.shiba_submitted.uic++;
		if (pm_busy)
			controller.outstanding_reqs = 1;
		if (pm_recovery)
			host.recovery = true;
	}
}

/* Exercise scsi_device_quiesce() and scsi_device_resume() from scsi_lib.c.
 * SCSI must nest its freeze while the timed outer drain is still in force.
 */
static bool synced;

static struct request_queue *quiesce_queue(void)
{
	return quiesced == LUNS ? &wl_queue : &queues[quiesced];
}

static void blk_set_pm_only(struct request_queue *q)
{
	if (q == &wl_queue) {
		check_wl_pins();
		assert(wl.waited && !wl.released && !q->pm_only && !q->dying);
		assert(q->drained && q->mq_freeze_depth == 1);
		q->pm_only++;
		return;
	}
	assert(noio && scanning && !lock_depth && !releases && snapshots == 2);
	assert(quiesced < LUNS && q == &queues[quiesced] && !q->pm_only);
	for (int i = 0; i < LUNS; i++)
		assert(queues[i].drained && queues[i].mq_freeze_depth == 1);
	q->pm_only++;
}

static unsigned int blk_mq_freeze_queue(struct request_queue *q)
{
	assert(q == quiesce_queue() && q->pm_only == 1 && !synced);
	assert(q->drained && q->mq_freeze_depth == 1);
	q->mq_freeze_depth++;
	return 0x41;
}

static void synchronize_rcu(void)
{
	assert(quiesce_queue()->mq_freeze_depth == 2 && lock_depth == (quiesced == LUNS));
	synced = true;
}

static void blk_mq_unfreeze_queue(struct request_queue *q, unsigned int flags)
{
	assert(flags == 0x41 && noio && synced && q == quiesce_queue());
	assert(q->mq_freeze_depth == 2);
	q->mq_freeze_depth--;
	synced = false;
}

/* Count even an invalid resume which would silently do nothing because
 * SCSI already rolled back its failed quiesce.
 */
static void mutex_lock(int *lock)
{
	assert(!state_lock && scanning && noio);
	if (lock == &wlun.state_mutex) {
		check_wl_pins();
		assert(wl.waited && !wl.resumed && wl.quiesced == wl.released);
		state_lock = lock;
		take(lock, state_lock, 2, false);
		return;
	}
	assert(!wlun.refs && !host_pinned && !wl_pinned);
	if (!releases) {
		assert(quiesced < LUNS);
		state_lock = &disks[quiesced].state_mutex;
	} else {
		assert(releases == LUNS && resumed < quiesced);
		state_lock = &disks[quiesced - resumed - 1].state_mutex;
	}
	take(lock, state_lock, 1, false);
}

static int scsi_device_set_state(struct scsi_device *s, enum scsi_device_state state)
{
	assert(state_lock == &s->state_mutex && noio && scanning && s->refs == 1);
	if (state == SDEV_QUIESCE) {
		assert(s->sdev_state == SDEV_RUNNING && !s->quiesced_by);
		assert(s->request_queue == quiesce_queue() && s->request_queue->mq_freeze_depth == 1);
		if (s == &wlun) {
			if (wl.scsi == QUIESCE_FAILED)
				return -EBUSY;
			wl.quiesced = true;
		} else {
			assert(quiesced < LUNS && s == &disks[quiesced]);
			if (scsi_fault == QUIESCE_FAILED && fault_lun == quiesced)
				return -EBUSY;
			quiesced++;
		}
	} else {
		assert(state == SDEV_RUNNING && s->sdev_state == SDEV_QUIESCE);
		assert(s->quiesced_by == current && !entered && releases == LUNS);
		if ((s == &wlun && wl.scsi == RESUME_FAILED) ||
		    (scsi_fault == RESUME_FAILED && s == &disks[fault_lun]))
			return -EBUSY;
	}
	s->sdev_state = state;
	return 0;
}

static void blk_clear_pm_only(struct request_queue *q)
{
	struct scsi_device *s = q->queuedata;

	assert(state_lock == &s->state_mutex && noio && scanning && q->pm_only > 0);
	assert(!s->quiesced_by && !entered);
	if (q == &wl_queue) {
		if (wl.released) {
			assert(wl.quiesced && !wl.resumed && !q->mq_freeze_depth);
			wl.resumed = true;
		} else {
			assert(wl.scsi == QUIESCE_FAILED && q->mq_freeze_depth == 1);
		}
	} else if (!releases) {
		/* Only SCSI itself may undo a failed state transition. */
		assert(scsi_fault == QUIESCE_FAILED && q == &queues[fault_lun]);
		assert(q->mq_freeze_depth == 1);
	} else {
		assert(releases == LUNS && resumed < quiesced && !q->mq_freeze_depth);
		assert(q == &queues[quiesced - resumed - 1]);
		resumed++;
	}
	q->pm_only--;
}

#define WARN_ON_ONCE(cond) assert(!(cond))
#include "scsi-pm.h"

/* Successful admission takes a reference even if we expected rejection. */
static int blk_queue_enter(struct request_queue *q, blk_mq_req_flags_t flags)
{
	bool pm = flags & BLK_MQ_REQ_PM;
	bool open = q == &wl_queue ? wl.resumed : !!resumed;
	int bit = 1 << ((open ? 2 : 0) + pm);
	enum scsi_fault f = fault_lun >= 0 && q == &queues[fault_lun] ? scsi_fault : NONE;

	assert(flags == BLK_MQ_REQ_NOWAIT || flags == (BLK_MQ_REQ_NOWAIT | BLK_MQ_REQ_PM));
	if (q == &wl_queue) {
		check_wl_pins();
		assert(wl.released && wl.quiesced && !q->quiesced);
		assert(wlun.sdev_state == (open ? SDEV_RUNNING : SDEV_QUIESCE));
		assert(wlun.quiesced_by == (open ? NULL : current));
		f = wl.scsi;
	} else {
		assert(!lock_depth);
	}
	assert(noio && scanning && !entered && !q->mq_freeze_depth);
	assert(quiesced == LUNS && releases == LUNS && (!resumed || resumed == LUNS));
	assert(q->pm_only == !open);
	assert(!(q->probes & bit));
	q->probes |= bit;
	if (!open && !pm && f == NORMAL_ERROR)
		return -ENODEV;
	if ((!open && pm && f == PM_DENIED) ||
	    (open && f == (pm ? PM_STILL_DENIED : NORMAL_STILL_DENIED)) ||
	    (!pm && q->pm_only && f != NORMAL_ACCEPTED))
		return -EAGAIN;
	entered = q;
	return 0;
}

static void blk_queue_exit(struct request_queue *q)
{
	assert(entered == q);
	entered = NULL;
}

/* Callback trial. The only legal window is after all PM-only probes and
 * the third controller snapshot, before the first SCSI resume.
 */
static void check_pm_window(void)
{
	assert(snapshots == 3 && noio && scanning && !entered && !resumed);
	assert(quiesced == LUNS && releases == LUNS && host.refs == 1);
	for (int i = 0; i < LUNS; i++) {
		assert(queues[i].probes == 3 && queues[i].pm_only == 1);
		assert(disks[i].sdev_state == SDEV_QUIESCE && disks[i].quiesced_by == current);
	}
}

static int pm_runtime_get_if_active(struct device *dev)
{
	check_pm_window();
	assert(locked == wdev && wlun.refs == 1 && lock_depth == 1);
	assert(!shiba_ufs_callback_owner && !wl_pinned);
	assert(dev == (host_pinned ? wdev : &device));
	if (dev == fail_pin)
		return pin_error;
	if (dev == &device)
		host_pinned = true;
	else
		wl_pinned = true;
	return 1;
}

static void pm_runtime_put_noidle(struct device *dev)
{
	assert(locked == wdev && wlun.refs == 1 && lock_depth == 1);
	assert(!shiba_ufs_callback_owner && !controller.host_sem && !controller.is_sys_suspended);
	assert(host_pinned && dev == (wl_pinned ? wdev : &device));
	assert(wl.started == wl.released && wl.quiesced == wl.resumed && !entered);
	if (wl.resumed && wl.scsi == NONE && wl.fault == WL_OK)
		assert(wl_queue.probes == 0xf);
	if (dev == wdev)
		wl_pinned = false;
	else
		host_pinned = false;
}

static int down_trylock(bool *sem)
{
	assert(sem == &controller.host_sem && !*sem && !sem_attempts);
	sem_attempts++;
	if (fail_sem)
		return 1;
	*sem = true;
	return 0;
}

static void up(bool *sem)
{
	assert(sem == &controller.host_sem && *sem && !controller.is_sys_suspended);
	*sem = false;
}

/* The real callback can return from inside scoped_guard. */
static void end_guard(unsigned long *depth)
{
	assert(irq_lock == &host_lock && *depth == 2);
	spin_unlock_irqrestore(&host_lock, *depth);
}
#define scoped_guard(kind, l) \
	for (unsigned long depth __attribute__((cleanup(end_guard))) = irqsave(l), \
	     once = 1; once; once = 0)

#define IS_ENABLED(x) defined_##x
#define defined_CONFIG_SHIBA_WLAN_FREEZER_TEST 1
#define defined_CONFIG_SHIBA_UFS_FREEZER_TEST 1
#define defined_CONFIG_SHIBA_RAM_UFS_TEST 0
#define defined_CONFIG_SHIBA_RAM_UFS_DEVICE_SLEEP 0
#define pm_runtime_suspended(d) ((d)->inactive)
#define ufshcd_is_ufs_dev_sleep(h) (assert(false), false)
#define ufshcd_suspend(...) (assert(false), -EINVAL)
#define ufshcd_resume(...) (assert(false), -EINVAL)
#define __ufshcd_wl_suspend(...) (assert(false), -EINVAL)
#define __ufshcd_wl_resume(...) (assert(false), -EINVAL)
#define to_scsi_device(d) (assert((d) == wdev), &wlun)
#define dev_err(...) ((void)0)

/* Use the timestamp and trace hooks as callback boundaries. Simulate IRQ
 * loss for exactly the selected callbacks, leaving the unwind path live.
 */
typedef int ktime_t;
static int begin_callback(void)
{
	check_pm_window();
	assert(locked == wdev && wlun.refs == 1 && lock_depth == 1);
	assert(host_pinned && wl_pinned && shiba_ufs_callback_owner == current);
	assert(wl.released && wl.quiesced && !wl.resumed);
	assert(wlun.sdev_state == SDEV_QUIESCE && wlun.quiesced_by == current);
	assert(wl_queue.pm_only == 1 && wl_queue.probes == 3 && !wl_queue.mq_freeze_depth);
	assert(controller.host_sem == !!*calls && controller.is_sys_suspended == !!*calls);
	assert(strlen(calls) < 4 && controller.is_irq_enabled);
	controller.is_irq_enabled = !(fail_calls & (1U << strlen(calls)));
	return strlen(calls);
}

static void end_callback(struct ufs_hba *hba, int ret, int index, char phase)
{
	unsigned int bit = 1U << index;

	assert(hba == &controller && index == (int)strlen(calls));
	assert(!!(callback_locks & bit) == hba->is_irq_enabled);
	assert(ret == ((fail_calls | fail_trylocks) & bit ? -EBUSY : 0));
	assert(hba->host_sem == !(phase == 'A' && ret));
	assert(hba->is_sys_suspended == hba->host_sem);
	assert(!irq_lock && lock_depth == 1 && locked == wdev);
	hba->is_irq_enabled = true;
	calls[index] = phase;
}

#define ktime_get() begin_callback()
#define trace_ufshcd_wl_suspend(h, ret, ...) end_callback(h, ret, start, 'A')
#define trace_ufshcd_system_suspend(h, ret, ...) end_callback(h, ret, start, 'B')
#define trace_ufshcd_system_resume(h, ret, ...) end_callback(h, ret, start, 'C')
#define trace_ufshcd_wl_resume(h, ret, ...) end_callback(h, ret, start, 'D')

static void check_released(void)
{
	assert(starts == releases && !noio && !scanning && !host.refs && !locked && !irq_lock);
	assert(quiesced == resumed && !entered && !synced && !state_lock);
	assert(!wlun.refs && !host_pinned && !wl_pinned && !controller.host_sem);
	assert(wl.started == wl.released && wl.quiesced == wl.resumed);
	if (wl.started) {
		assert(!wlun.quiesced_by && !wl_queue.mq_freeze_depth && !wl_queue.drained);
		assert(wl_queue.pm_only == (wl.scsi == EXTRA_PM));
		assert(wlun.sdev_state == (wl.scsi == RESUME_FAILED ? SDEV_QUIESCE : SDEV_RUNNING));
	}
	assert(shiba_ufs_callback_owner == (owner_busy ? &other : NULL));
	assert(controller.is_sys_suspended == (fault == SUSPENDED));
	for (int i = 0; i < LUNS; i++) {
		assert(!disks[i].refs && queues[i].mq_freeze_depth == (i == external));
		if (starts) {
			assert(!disks[i].quiesced_by);
			assert(queues[i].pm_only == (i == fault_lun && scsi_fault == EXTRA_PM));
			assert(disks[i].sdev_state == (i == fault_lun && scsi_fault == RESUME_FAILED ?
						      SDEV_QUIESCE : SDEV_RUNNING));
		}
	}
}

static void msleep(unsigned int ms)
{
	assert(ms == 6000 && !holds);
	assert(starts == LUNS && waits == LUNS && snapshots == 3 && samples == 4);
	assert(quiesced == LUNS);
	assert(sem_attempts == 1 && !strcmp(calls, "ABCD"));
	assert(callback_locks == 0xf && wl.resumed && wl_queue.probes == 0xf);
	for (int i = 0; i < LUNS; i++)
		assert(queues[i].probes == 0xf);
	check_released();
	assert(!strcmp(report, DRAINED));
	assert(!lock_depth && device.refs == 1 && node.refs == 1);
	holds++;
	/* These submissions complete after release but before the final snapshot. */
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
#include "ufs-retained.h"

static void setup(enum fault entry, enum fault exit, struct shiba_ufs_counts changes)
{
	static const sector_t sectors[] = { 499490816, 65536, 65536, 8192 };

	starts = waits = releases = 0;
	quiesced = resumed = 0;
	scsi_fault = NONE;
	fault_lun = -1;
	pm_activity = pm_busy = pm_recovery = false;
	fail_wait = stall_start = expire_wait = fail_frozen = fail_released = external = -1;
	race_freeze = -1;
	race_host = race_command = false;
	during = (struct shiba_ufs_counts){ 0 };
	jiffies = ULONG_MAX - 3;
	task.plug = false;
	controller = (struct ufs_hba){ .shiba_rpmb.closed = true, .is_irq_enabled = true };
	fail_pin = NULL;
	pin_error = sem_attempts = fail_calls = 0;
	fail_trylocks = callback_locks = 0;
	memset(&wl, 0, sizeof(wl));
	fail_sem = owner_busy = wl_removed = false;
	shiba_ufs_callback_owner = NULL;
	memset(calls, 0, sizeof(calls));
	host = (struct Scsi_Host){
		.host_lock = &host_lock, .dma_dev = &device,
		.priv = &controller, .state = SHOST_RUNNING,
	};
	wlun = (struct scsi_device){
		.host = &host, .lun = 0xc150, .is_visible = true, .type = TYPE_WLUN,
		.sdev_state = SDEV_RUNNING, .sdev_gendev.driver = &wl_driver, .request_queue = &wl_queue,
	};
	wl_queue = (struct request_queue){
		.queuedata = &wlun, .tag_set = &host.tag_set, .dev = wdev,
		.mq = true, .rpm = RPM_ACTIVE,
	};
	rpmb.lun = 0xc144;
	pseudo.pseudo = true;
	for (int i = 0; i < LUNS; i++) {
		queues[i] = (struct request_queue){
			.queuedata = &disks[i], .tag_set = &host.tag_set, .disk = &media[i],
			.dev = &disks[i].sdev_gendev,
			.mq = true, .registered = true, .rpm = RPM_ACTIVE,
			.block_size = 4096, .physical_size = 4096,
		};
		disks[i] = (struct scsi_device){
			.host = &host, .lun = i, .request_queue = &queues[i],
			.type = TYPE_DISK, .is_visible = true, .sdev_state = SDEV_RUNNING,
			.sdev_gendev = { .driver = &sd, .drvdata = &media[i] },
		};
		media[i] = (struct gendisk){
			.dev.parent = &disks[i].sdev_gendev, .private_data = &media[i],
			.queue = &queues[i], .capacity = sectors[i], .ro = !!i, .live = true,
		};
	}
	controller.shiba_submitted = (struct shiba_ufs_counts){ 4294967297ULL, 11, 23, 41 };
	inject(entry);
	on_exit = exit;
	delta = changes;
	holds = samples = snapshots = 0;
	report[0] = '\0';
}

static int execute(void)
{
	int ret = shiba_ufs_check_freeze();

	check_released();
	assert(!lock_depth && !device.refs && !node.refs);
	return ret;
}

static int run(enum fault entry, enum fault exit, struct shiba_ufs_counts changes)
{
	setup(entry, exit, changes);
	int ret = execute();

	assert(holds == (entry == OK));
	assert(samples == (entry == OK ? 5 : entry >= DEVICE_BUSY));
	return ret;
}

static void refused(int expected_starts, int expected_waits)
{
	assert(execute() == -EBUSY && !holds);
	assert(starts == expected_starts && waits == expected_waits);
	assert(!strcmp(report, "shiba-ufs: queue drain or release not verified\n"));
}

static void check_wlun(void)
{
	const struct shiba_ufs_counts idle = { 0 };

#define REJECT(change) do { \
	setup(OK, OK, idle); \
	change; \
	refused(LUNS, LUNS); \
	assert(!wl.started && !*calls && !sem_attempts && snapshots == 3); \
} while (0)
	REJECT(wlun.request_queue = NULL);
	REJECT(wlun.requeue_work = true);
	REJECT(wdev->inactive = true);
	REJECT(wl_queue.queuedata = &rpmb);
	REJECT(wl_queue.tag_set = NULL);
	REJECT(wl_queue.dev = &device);
	REJECT(wl_queue.disk = &media[0]);
	REJECT(wl_queue.mq = false);
	REJECT(wl_queue.registered = true);
	REJECT(wl_queue.dying = true);
	REJECT(wl_queue.quiesced = true);
	REJECT(wl_queue.rpm = 0);
	REJECT(wl_queue.pm_only = 1);
	assert(wl_queue.pm_only == 1);
	REJECT(wl_queue.mq_freeze_depth = 1);
	assert(wl_queue.mq_freeze_depth == 1);
#undef REJECT

	for (int f = WL_STALL; f <= WL_QUIESCED; f++) {
		setup(OK, OK, idle);
		wl.fault = f;
		refused(LUNS, LUNS);
		assert(!*calls && !sem_attempts && wl.released && wl.waited == (f != WL_STALL));
		assert(wl.resumed == (f == WL_QUIESCED) && !wl_queue.probes);
	}

	/* Low two bits are normal/PM attempts before callbacks. High two
	 * bits are after SCSI resume, including rollback after failed probes.
	 */
	static const int probes[] = {
		[QUIESCE_FAILED] = 0, [EXTRA_PM] = 0, [WRONG_STATE] = 0xc,
		[NORMAL_ACCEPTED] = 0xd, [NORMAL_ERROR] = 0xd, [PM_DENIED] = 0xf,
		[RESUME_FAILED] = 3, [NORMAL_STILL_DENIED] = 7, [PM_STILL_DENIED] = 0xf,
	};
	for (enum scsi_fault f = QUIESCE_FAILED; f <= PM_STILL_DENIED; f++) {
		setup(OK, OK, idle);
		wl.scsi = f;
		refused(LUNS, LUNS);
		assert(wl.released && wl.resumed == (f != QUIESCE_FAILED));
		assert(wl_queue.probes == probes[f]);
		assert(!strcmp(calls, f >= RESUME_FAILED ? "ABCD" : ""));
	}
	puts("UFS WLUN: unregistered queue, independent deadline, SCSI rollback and admission passed");
}

static void check_retained(void)
{
	const struct shiba_ufs_counts idle = { 0 };

#define REJECT(change) do { \
	setup(OK, OK, idle); \
	change; \
	refused(LUNS, LUNS); \
	assert(!*calls && !sem_attempts && snapshots == 3); \
} while (0)
	REJECT(wlun.get_failed = true);
	REJECT(wdev->busy = true);
	REJECT(wlun.host = NULL);
	REJECT(wlun.channel = 1);
	REJECT(wlun.id = 1);
	REJECT(wlun.lun = rpmb.lun);
	REJECT(wlun.type = TYPE_DISK);
	REJECT(wlun.is_visible = false);
	REJECT(wlun.sdev_state = SDEV_QUIESCE);
	REJECT(wlun.quiesced_by = &other);
	REJECT(wdev->driver = NULL);
	REJECT(wdev->driver = &sd);
	REJECT(wl_removed = true);
	REJECT(owner_busy = true; shiba_ufs_callback_owner = &other);
	for (int error = -EINVAL; error <= 0; error += EINVAL) {
		REJECT(fail_pin = &device; pin_error = error);
		REJECT(fail_pin = wdev; pin_error = error);
	}
#undef REJECT
	setup(OK, OK, idle);
	fail_sem = true;
	refused(LUNS, LUNS);
	assert(sem_attempts == 1 && !*calls);

	/* Failed device suspend gets no resume. Failed host suspend still
	 * requires device resume. Also fail both callbacks during unwind.
	 */
	static const struct { unsigned int mask; const char *expected; } cases[] = {
		{ 1, "A" }, { 2, "ABD" }, { 4, "ABCD" }, { 8, "ABCD" },
		{ 2 | 4, "ABD" }, { 4 | 8, "ABCD" },
	};
	for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		setup(OK, OK, idle);
		fail_calls = cases[i].mask;
		refused(LUNS, LUNS);
		assert(sem_attempts == 1 && !strcmp(calls, cases[i].expected));

		setup(OK, OK, idle);
		fail_trylocks = cases[i].mask;
		refused(LUNS, LUNS);
		assert(sem_attempts == 1 && !strcmp(calls, cases[i].expected));
	}

	/* Recheck the callback predicate in isolation. These conditions can
	 * change between sampling the controller and dispatching a callback.
	 */
	setup(OK, OK, idle);
	device.refs = host.refs = wlun.refs = 1;
	scanning = true;
	assert(device_trylock(wdev));
#define RETAINED() shiba_ufs_retained(&controller, "device suspend", false, false)
	assert(RETAINED() == -EBUSY);
	shiba_ufs_callback_owner = &other;
	assert(RETAINED() == -EBUSY);
	shiba_ufs_callback_owner = current;
	assert(!RETAINED());
	assert(shiba_ufs_retained(&controller, NULL, false, true) == -EBUSY);
	assert(shiba_ufs_retained(&controller, NULL, true, false) == -EBUSY);
#define BUSY(flag) do { \
	flag = true; \
	assert(RETAINED() == -EBUSY); \
	flag = false; \
} while (0)
	BUSY(host.recovery);
	BUSY(controller.eeh_work);
	BUSY(controller.pm_op_in_progress);
	BUSY(controller.shutting_down);
	BUSY(controller.dev_info.b_rpm_dev_flush_capable);
	BUSY(device.inactive);
	BUSY(wdev->inactive);
	BUSY(controller.outstanding_tasks);
	BUSY(controller.outstanding_reqs);
#undef BUSY
	static const enum fault faults[] = {
		NO_ROOT, NO_GUARD, WRONG_CONTROLLER, NO_WLUN, POWER_OFF, SUSPENDED,
		NON_OPERATIONAL, LINK_OFF, UFS_OFF, SCSI_BUSY, RECOVERY, OUTSTANDING_BUSY,
	};
	for (size_t i = 0; i < sizeof(faults) / sizeof(faults[0]); i++) {
		inject(faults[i]);
		assert(RETAINED() == -EBUSY);
	}
	inject(OK);
	assert(!RETAINED());
#undef RETAINED
	shiba_ufs_callback_owner = NULL;
	device_unlock(wdev);
	scanning = false;
	device.refs = host.refs = wlun.refs = 0;
	check_released();
	puts("UFS retained: WLUN, PM pins, callback order, guard and failure unwind checks passed");
}

static void check_queues(void)
{
	const struct shiba_ufs_counts idle = { 0 };

#define REJECT(change, started, waited) do { \
	setup(OK, OK, idle); \
	change; \
	refused(started, waited); \
} while (0)
	REJECT(task.plug = true, 0, 0);
	REJECT(host.dma_dev = NULL, 0, 0);
	REJECT(host.priv = NULL, 0, 0);
	REJECT(host.get_failed = true, 0, 0);
	REJECT(host.scan_mutex = 1, 0, 0);
	REJECT(host.state = 0, 0, 0);
	REJECT(host.recovery = true, 0, 0);
	REJECT(host.host_self_blocked = true, 0, 0);
	REJECT(controller.shiba_rpmb.closed = false, 0, 0);
	REJECT(controller.shiba_rpmb.owner = true, 0, 0);
	REJECT(controller.dev_cmd.lock = true, 0, 0);
	REJECT(controller.eh_work = true, 0, 0);
	REJECT(controller.eeh_work = true, 0, 0);
	REJECT(controller.ufs_rtc_update_work.work = true, 0, 0);

	for (int i = 0; i < LUNS; i++) {
		REJECT(disks[i].pseudo = true, 0, 0);
		REJECT(disks[i].lun = LUNS, 0, 0);
		REJECT(disks[i].lun = (i + 1) % LUNS, 0, 0);
		REJECT(disks[i].get_failed = true, 0, 0);
		REJECT(disks[i].host = NULL, 0, 0);
		REJECT(disks[i].id = 1, 0, 0);
		REJECT(disks[i].channel = 1, 0, 0);
		REJECT(disks[i].type = 0, 0, 0);
		REJECT(disks[i].is_visible = false, 0, 0);
		REJECT(disks[i].sdev_state = 0, 0, 0);
		REJECT(disks[i].quiesced_by = current, 0, 0);
		REJECT(disks[i].quiesced_by = &other, 0, 0);
		REJECT(disks[i].requeue_work = true, 0, 0);
		REJECT(disks[i].sdev_gendev.busy = true, 0, 0);
		REJECT(disks[i].sdev_gendev.inactive = true, 0, 0);
		REJECT(disks[i].sdev_gendev.driver = &driver, 0, 0);
		REJECT(disks[i].request_queue = NULL, 0, 0);
		REJECT(disks[i].request_queue = &queues[(i + 1) % LUNS], 0, 0);
		REJECT(queues[i].tag_set = NULL, 0, 0);
		REJECT(queues[i].mq = false, 0, 0);
		REJECT(queues[i].registered = false, 0, 0);
		REJECT(queues[i].dying = true, 0, 0);
		REJECT(queues[i].quiesced = true, 0, 0);
		REJECT(queues[i].pm_only = 1, 0, 0);
		REJECT(queues[i].rpm = 0, 0, 0);
		REJECT(queues[i].disk = NULL, 0, 0);
		REJECT(queues[i].block_size = 512, 0, 0);
		REJECT(queues[i].physical_size = 512, 0, 0);
		REJECT(media[i].queue = NULL, 0, 0);
		REJECT(media[i].dev.parent = NULL, 0, 0);
		REJECT(media[i].private_data = NULL, 0, 0);
		REJECT(media[i].live = false, 0, 0);
		REJECT(media[i].ro = !i, 0, 0);
		REJECT(media[i].capacity++, 0, 0);

		/* A freeze owned by somebody else must survive our rollback. */
		setup(OK, OK, idle);
		external = i;
		queues[i].mq_freeze_depth = 1;
		refused(0, 0);
		REJECT(race_freeze = i, i, 0);
		REJECT(stall_start = i, i + 1, 0);
		REJECT(fail_wait = i, LUNS, i + 1);
		REJECT(expire_wait = i, LUNS, i + 1);
		REJECT(fail_frozen = i, LUNS, LUNS);
		REJECT(fail_released = i, LUNS, LUNS);
	}
	REJECT(race_host = true, LUNS, LUNS);
	REJECT(race_command = true, LUNS, LUNS);
	REJECT(during.scsi++, LUNS, LUNS);
	REJECT(during.mgmt++, LUNS, LUNS);
	REJECT(during.tm++, LUNS, LUNS);
	REJECT(during.uic++, LUNS, LUNS);
	REJECT(pm_activity = true, LUNS, LUNS);
	REJECT(pm_busy = true, LUNS, LUNS);
	REJECT(pm_recovery = true, LUNS, LUNS);
#undef REJECT
	puts("UFS queues: four LUNs, shared deadline, reverse rollback and release checks passed");

	for (int i = 0; i < LUNS; i++) {
		for (enum scsi_fault f = QUIESCE_FAILED; f <= PM_STILL_DENIED; f++) {
			setup(OK, OK, idle);
			scsi_fault = f;
			fault_lun = i;
			refused(LUNS, LUNS);
			assert(quiesced == (f == QUIESCE_FAILED ? i : LUNS));
		}
	}

	/* A PM-only queue and SDEV_QUIESCE alone do not establish ownership.
	 * Check the predicate directly, without racing a second real caller.
	 */
	setup(OK, OK, idle);
	scanning = true;
	host.refs = device.refs = 1;
	disks[0].sdev_state = SDEV_QUIESCE;
	queues[0].pm_only = 1;
	assert(!shiba_ufs_queue_ready(&disks[0], 0, 0, true));
	disks[0].quiesced_by = &other;
	assert(!shiba_ufs_queue_ready(&disks[0], 0, 0, true));
	disks[0].quiesced_by = current;
	assert(shiba_ufs_queue_ready(&disks[0], 0, 0, true));
	host.refs = device.refs = 0;
	scanning = false;
	puts("UFS SCSI: nested drain, PM-only admission, resume and partial rollback passed");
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
		assert(snapshots == 4);
		snprintf(expected, sizeof(expected),
			 DRAINED "shiba-ufs: totals scsi=4294967297 mgmt=11 tm=23 uic=41\n"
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
		assert(!strcmp(report, DRAINED "shiba-ufs: freezer exit not idle or unavailable\n"));
	}

	check_deltas(0);
	check_deltas(32);
	check_queues();
	check_wlun();
	check_retained();
	printf("UFS freezer: lookup, %d faults at each endpoint, 16 delta combinations at two widths passed\n",
	       ZERO_SCSI - DEVICE_BUSY + 1);
	return 0;
}

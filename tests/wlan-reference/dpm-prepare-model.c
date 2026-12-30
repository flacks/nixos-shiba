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
#define pm_dev_dbg(d, s, i) assert((i) && ((s).event == PM_EVENT_RESUME || (d)->power.direct_complete))
#define dev_info(...) ((void)0)
#define suspend_report_result(d, cb, err) assert((cb) && (err) < 0)
#define trace_suspend_resume(...) ((void)0)
#define trace_device_pm_callback_start(...) ((void)0)
#define trace_device_pm_callback_end(...) ((void)0)
#define pr_info(...) reports++
#define pr_warn(...) ((void)0)
#define wait_for_device_probe() assert(!probing_blocked)
#define device_block_probing() mutex_lock(&probing_blocked)
#define device_unblock_probing() mutex_unlock(&probing_blocked)
#define thermal_pm_prepare() mutex_lock(&thermal_blocked)
#define thermal_pm_complete() mutex_unlock(&thermal_blocked)

struct device;
typedef int (*pm_callback_t)(struct device *);
struct dev_pm_ops {
	int (*prepare)(struct device *);
	void (*complete)(struct device *);
	pm_callback_t suspend_noirq, resume_noirq;
};
struct driver { const struct dev_pm_ops *pm; pm_callback_t suspend, resume; };
struct device {
	struct {
		struct list_head entry;
		bool is_prepared, syscore, no_pm_callbacks;
		bool is_suspended, is_late_suspended, is_noirq_suspended;
		bool may_skip_resume, must_resume;
		bool lock, smart_suspend, direct_complete, wakeup_path, out_band_wakeup;
		void *wakeirq;
		unsigned int disable_depth:3;
		u8 shiba_late_depth;
	} power;
	struct { struct dev_pm_ops ops; } *pm_domain;
	const struct driver *driver, *type, *class, *bus;
	struct device *parent;
	struct list_head suppliers;
	bool locked, ref, runtime, blocked, runtime_suspended;
	unsigned int initial_depth;
};

static LIST_HEAD(dpm_list);
static LIST_HEAD(dpm_prepared_list);
static bool dpm_list_mtx, probing_blocked, thermal_blocked;
static bool system_transition_mutex = true, pm_freezing = true, pm_nosig_freezing = true;
static unsigned long jiffies;
static int reports;
#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
enum { PINS = 13 };
#else
enum { PINS = 0 };
#endif
enum { FIRST_PIN = 7, UNITS = FIRST_PIN + PINS, DIRECT = 1, FIRST_PATH = 2,
       PARENT = 2, SUPPLIER = 3, HOST = 4 };
static struct device units[UNITS + 1]; /* Extra syscore device for the full walk. */
enum fault {
	OK, BUSY, AGAIN, IO, TIMEOUT, NO_GET, NO_PUT, SLOW_COMPLETE,
	ASYNC, SUSPEND_ERR, RESUME_ERR, SLOW_SUSPEND, NO_MARK, NO_RESUME_MARK,
	BAD_SUSPEND_CHECK, BAD_RESUME_CHECK, NO_CYCLE,
	LATE_ERR, EARLY_ERR, SLOW_LATE, UNKNOWN_LATE, UNKNOWN_EARLY, MISSING_PIN,
	BAD_LATE_CHECK, BAD_EARLY_CHECK, MAX_DEPTH, BAD_LATE_DEPTH, BAD_EARLY_DEPTH,
	MAX_DIRECT_DEPTH, BAD_DIRECT_DEPTH,
	WAKE_IRQ, TCPM_BUSY, TCPM_RELEASE, IRQ_ENTRY, IRQ_MASK, IRQ_EXIT,
	MASK_COUNT, EXIT_COUNT, SLOW_NOIRQ, NOIRQ_RESUME_ERR,
	TIMER_BUDGET, TIMER_EDGES, TIMER_MISS, TIMER_RACE, TIMER_EARLY,
	TIMER_LATE, TIMER_LATE_TASK, TIMER_REVERSED, TIMER_MASK_ERR, TIMER_MASK_COUNT,
	IDLE_BUDGET, IDLE_LAST_MS, IDLE_WAIT_ERR, IDLE_MASK_ERR, IDLE_MASK_COUNT,
	POWER_ARM_ERR, POWER_ARM_ZERO, POWER_ENTRY_COUNT, POWER_BUDGET, POWER_LAST_MS,
	POWER_WAIT_ERR, POWER_LAST_TICK, POWER_OVERRUN, POWER_MASK_ERR, POWER_MASK_COUNT,
	POWER_DISARM_ERR, POWER_WAKE_IRQ, POWER_PENDING,
};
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
	return d->power.disable_depth != 0;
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
	return d->runtime_suspended; /* Positive prepare result still needs complete. */
}

static void complete_device(struct device *d)
{
	check_callback(d);
	assert(depth && d == &units[--depth]);
	if (d == &units[HOST] && fault != NO_PUT)
		held = false;
	if (fault == SLOW_COMPLETE && d == &units[target])
		jiffies += 2000;
}

#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
static LIST_HEAD(dpm_suspended_list);
static pm_message_t pm_transition;
static int async_error;
static bool pm_async_enabled, console_off, restricted, cpu_off, freq_off;
static struct task_struct { int unused; } task;
static int transition(struct device *d);
#define BIT(n) (1UL << (n))
#define current (&task)
#define console_suspend_all() mutex_lock(&console_off)
#define console_resume_all() mutex_unlock(&console_off)
#define pm_restrict_gfp_mask() mutex_lock(&restricted)
#define pm_restore_gfp_mask() mutex_unlock(&restricted)
#define cpufreq_suspend() mutex_lock(&cpu_off)
#define cpufreq_resume() mutex_unlock(&cpu_off)
#define devfreq_suspend() mutex_lock(&freq_off)
#define devfreq_resume() mutex_unlock(&freq_off)
#define pm_runtime_disable(d) assert((d)->power.disable_depth++ == (d)->initial_depth)
#define pm_runtime_enable(d) assert(--(d)->power.disable_depth == (d)->initial_depth)
#define pm_runtime_status_suspended(d) ((d)->runtime_suspended)
#define pm_runtime_barrier(d) assert((d)->runtime && (d)->blocked)
#define pm_wakeup_pending() false
#define device_may_wakeup(d) false
#define device_wakeup_path(d) false
#define pm_op(ops, state) transition
#define dpm_run_callback(cb, d, state, info) \
	(assert((info) && (state).event == pm_transition.event), (cb) ? (cb)(d) : 0)
#define legacy_suspend(...) (assert(0), -EINVAL)
#define dpm_wait_for_subordinate(d, async) assert(!(async))
#define dpm_wait_for_superior(d, async) (assert(!(async)), true)
#define dpm_clear_async_state(d) assert(!pm_async_enabled && dpm_list_mtx)
#define dpm_root_device(d) false
#define dpm_leaf_device(d) false
#define dpm_async_with_cleanup(...) assert(0)
#define dpm_async_fn(...) false
#define dpm_async_suspend_complete_all(list) assert(dpm_list_mtx && async_error)
#define dpm_async_resume_subordinate(...) ((void)0)
#define dpm_async_suspend_superior(...) ((void)0)
#define async_synchronize_full() assert(!dpm_list_mtx)
#define dpm_propagate_wakeup_to_parent(d) ((void)0)
#ifndef CONFIG_SHIBA_PHOSH_LATE_TEST
#define dpm_clear_superiors_direct_complete(d) ((void)0)
#endif
#define complete_all(...) ((void)0)
#define might_sleep() ((void)0)
#define ktime_t unsigned long
#define ktime_get() jiffies
#define dpm_show_time(start, ...) ((void)(start))
#define dpm_save_failed_step(step) assert(async_error)
#define dpm_save_failed_dev(...) ((void)0)
#define pm_dev_err(...) ((void)0)
#define DECLARE_DPM_WATCHDOG_ON_STACK(wd)
#define dpm_watchdog_set(...) ((void)0)
#define dpm_watchdog_clear(...) ((void)0)
#define TRACE_DEVICE(d) assert((d)->ref && (d)->power.is_prepared)
#define TRACE_SUSPEND(...) ((void)0)
#define TRACE_RESUME(...) ((void)0)
#endif

#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
struct device_link {
	struct list_head c_node;
	struct device *supplier;
	u32 flags;
};
static bool reading_links;
#define DL_FLAG_MANAGED BIT(6)
#define DL_FLAG_SYNC_STATE_ONLY BIT(7)
#define DL_FLAG_INFERRED BIT(8)
#define DL_FLAG_CYCLE BIT(9)
#define DL_MARKER_FLAGS (DL_FLAG_MANAGED | DL_FLAG_INFERRED | DL_FLAG_CYCLE)
#define device_link_flag_is_sync_state_only(f) (((f) & ~DL_MARKER_FLAGS) == DL_FLAG_SYNC_STATE_ONLY)
#define device_links_read_lock() (assert(!reading_links), reading_links = true, 1)
#define device_links_read_unlock(idx) do { assert((idx) == 1); mutex_unlock(&reading_links); } while (0)
#define dev_for_each_link_to_supplier(link, d) list_for_each_entry(link, &(d)->suppliers, c_node)

static LIST_HEAD(dpm_late_early_list);
static int late_transition(struct device *d);
#define pm_late_early_op(ops, state) late_callback(dev, (state).event == PM_EVENT_RESUME)
#define dev_pm_skip_suspend(d) false
#define dev_pm_skip_resume(d) false
#define resume_event(s) (assert((s).event == PM_EVENT_SUSPEND), PMSG_RESUME)
#define wake_up_all_idle_cpus() assert(!pm_async_enabled && list_empty(&dpm_prepared_list))

static int forbidden(struct device *d)
{
	(void)d;
	assert(0 && "unexpected driver callback");
}

static pm_callback_t late_callback(struct device *d, bool early)
{
	if (d == &units[target] && fault == (early ? UNKNOWN_EARLY : UNKNOWN_LATE))
		return forbidden;
	if (d < &units[FIRST_PIN] || (fault == MISSING_PIN && d == &units[target]))
		return NULL;
	return late_transition;
}

static bool shiba_pinctrl_callback(struct device *d, pm_callback_t callback, bool early)
{
	assert(early == (pm_transition.event == PM_EVENT_RESUME));
	return d >= &units[FIRST_PIN] && callback == late_transition;
}
#endif

#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST
static LIST_HEAD(dpm_noirq_list);
static bool wakes_armed, irqs_masked, tcpm_paused;
static unsigned int irq_restores, noirq_suspends, noirq_resumes;
#define pm_runtime_need_not_resume(d) false
#define dev_pm_smart_suspend(d) ((d)->power.smart_suspend)
#define pm_runtime_set_suspended(d) assert(0)
#define pm_runtime_set_active(d) assert(irqs_masked && (d)->power.is_late_suspended)
#define device_wakeup_arm_wake_irqs() mutex_lock(&wakes_armed)

#ifdef CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST
/* Drive the real timer callback deterministically, including the case where
 * the waiter times out just before timer_delete_sync() joins the callback.
 */
struct completion { bool ready, done; };
struct timer_list { void (*fire)(struct timer_list *); };
static struct timer_list *active_timer;
static enum { IDLE, SETUP, PENDING, FIRED, DELETED, DESTROYED } timer_state;
static unsigned int masked_checks, idle_waits;
static u64 clock_us;
#define NSEC_PER_USEC 1000ULL
#define NSEC_PER_MSEC 1000000ULL
#define ktime_get_boottime_ns() (clock_us * NSEC_PER_USEC)

static void init_completion(struct completion *c)
{
	*c = (struct completion){ .ready = true };
}

static void complete(struct completion *c)
{
	assert(c->ready && !c->done && timer_state == FIRED);
	c->done = true;
}

static void timer_setup_on_stack(struct timer_list *t, void (*fire)(struct timer_list *), int flags)
{
	assert(!flags && !active_timer && timer_state == IDLE && masked_checks == 1);
	assert(irqs_masked && tcpm_paused && !noirq_resumes && noirq_suspends == UNITS + 1);
	active_timer = t;
	t->fire = fire;
	timer_state = SETUP;
}

static int mod_timer(struct timer_list *t, unsigned long expires)
{
	assert(t == active_timer && timer_state == SETUP && expires == jiffies + 201);
	timer_state = PENDING;
	return 0;
}

static void fire_timer(unsigned int elapsed_us)
{
	assert(timer_state == PENDING && irqs_masked && !noirq_resumes);
	clock_us += elapsed_us;
	timer_state = FIRED;
	active_timer->fire(active_timer);
}

static unsigned long wait_for_completion_timeout(struct completion *c, unsigned long limit)
{
	assert(c->ready && !c->done && timer_state == PENDING && limit == 500);
	if (fault == TIMER_MISS || fault == TIMER_RACE) {
		jiffies += limit;
		if (fault == TIMER_MISS)
			clock_us += 500000;
		return 0;
	}
	unsigned int fired = 201000, finished = 202000;
	if (fault == TIMER_EDGES) {
		fired = 200000;
		finished = 499999;
	} else if (fault == TIMER_EARLY) {
		fired = 199999;
	} else if (fault == TIMER_LATE) {
		fired = finished = 500000;
	} else if (fault == TIMER_LATE_TASK) {
		finished = 500000;
	} else if (fault == TIMER_REVERSED) {
		finished = fired - 1;
	}
	fire_timer(fired);
	assert(c->done);
	clock_us = clock_us - fired + finished;
	jiffies += finished / 1000;
	return 1;
}

static int timer_delete_sync(struct timer_list *t)
{
	assert(t == active_timer && (timer_state == PENDING || timer_state == FIRED));
	if (fault == TIMER_RACE)
		fire_timer(499999);
	assert((timer_state == PENDING) == (fault == TIMER_MISS));
	timer_state = DELETED;
	return fault == TIMER_MISS;
}

static void timer_destroy_on_stack(struct timer_list *t)
{
	assert(t == active_timer && timer_state == DELETED && irqs_masked && !noirq_resumes);
	active_timer = NULL;
	timer_state = DESTROYED;
}
#endif

#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
struct shiba_idle_report;
static int shiba_dpm_idle_wait(struct shiba_idle_report *report);
#endif

#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
enum { IRQ_COUNT = 13, POWER_IRQ = 97 };
static bool power_armed;
static unsigned int power_attempts, power_disarms, power_waits, power_elapsed;
static int shiba_dpm_power_arm(void);
static int shiba_dpm_power_disarm(void);
static int shiba_dpm_power_wait(unsigned int irq, struct shiba_idle_report *report);
#undef pm_wakeup_pending
#define pm_wakeup_pending() (power_disarms && fault == POWER_PENDING)
#define pm_wakeup_irq() (power_disarms && fault == POWER_WAKE_IRQ ? POWER_IRQ : 0)
#else
enum { IRQ_COUNT = 7 };
#endif

static int shiba_tcpm_quiesce(bool hold)
{
	assert(!wakes_armed && !irqs_masked && !dpm_list_mtx);
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	assert(!power_armed);
#endif
	if (hold && fault == TCPM_BUSY)
		return -EBUSY;
	if (hold)
		mutex_lock(&tcpm_paused);
	else
		mutex_unlock(&tcpm_paused);
	return !hold && fault == TCPM_RELEASE ? -EBUSY : 0;
}

static int shiba_dpm_irqs(bool masked)
{
	assert(tcpm_paused && masked == irqs_masked && masked == wakes_armed);
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	assert(power_armed);
	if (!masked && !irq_restores && fault == POWER_ENTRY_COUNT)
		return IRQ_COUNT + 1;
#endif
#ifdef CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST
	if (masked && ++masked_checks == 2) {
		assert(timer_state == DESTROYED && !noirq_resumes);
		if (fault == TIMER_MASK_ERR)
			return -EIO;
		if (fault == TIMER_MASK_COUNT)
			return 6;
		/* The first timer spent 202 ms. Leave exactly 750 or 751 ms. */
		if (fault == IDLE_BUDGET || fault == IDLE_LAST_MS)
			jiffies += 1250 - 202 - (fault == IDLE_LAST_MS);
	}
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
	if (masked && masked_checks == 3) {
		assert(idle_waits == 1 && !noirq_resumes);
		if (fault == IDLE_MASK_ERR)
			return -EIO;
		if (fault == IDLE_MASK_COUNT)
			return 6;
		/* Both timer controls have spent 202 ms each. */
		if (fault == POWER_BUDGET || fault == POWER_LAST_MS)
			jiffies += 1250 - 404 - (fault == POWER_LAST_MS);
	}
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	if (masked && masked_checks == 4) {
		assert(power_waits == 1 && !noirq_resumes);
		if (fault == POWER_MASK_ERR)
			return -EIO;
		if (fault == POWER_MASK_COUNT)
			return IRQ_COUNT + 1;
	}
#endif
#endif
	if (masked && fault == TIMER_BUDGET)
		jiffies += 1250; /* Exactly 750 ms left before the shared deadline. */
#endif
	if (fault == (masked ? IRQ_MASK : (irq_restores ? IRQ_EXIT : IRQ_ENTRY)))
		return -EIO;
	if ((masked && fault == MASK_COUNT) || (irq_restores && fault == EXIT_COUNT))
		return 6;
	return IRQ_COUNT;
}

#undef TRACE_DEVICE
#define TRACE_DEVICE(d) trace_device(d)
static void trace_device(struct device *d)
{
	assert(d->ref && d->power.is_prepared);
	if (!irqs_masked)
		return;
	assert(wakes_armed && !dpm_list_mtx && !d->locked);
	assert(d->power.disable_depth == d->initial_depth + 1);
	if (pm_transition.event == PM_EVENT_SUSPEND) {
		assert(!d->power.is_noirq_suspended);
		assert(noirq_suspends <= UNITS && d == &units[UNITS - noirq_suspends++]);
		if (d == &units[target] && fault == SLOW_NOIRQ)
			jiffies += 2000;
	} else {
		/* Unvisited entries must also move back on partial failure. */
		assert(noirq_resumes <= UNITS && d == &units[noirq_resumes++]);
		if (d == &units[target] && fault == NOIRQ_RESUME_ERR)
			async_error = -ENXIO;
	}
}

static void suspend_device_irqs(void)
{
	assert(wakes_armed && tcpm_paused && !irq_restores && !list_empty(&dpm_late_early_list));
	assert(console_off && restricted && !dpm_list_mtx);
	mutex_lock(&irqs_masked);
}

static void resume_device_irqs(void)
{
	assert(wakes_armed && tcpm_paused && list_empty(&dpm_noirq_list) && !dpm_list_mtx);
	assert(noirq_resumes == UNITS + 1);
	for (int i = 0; i <= UNITS; i++) {
		assert(!units[i].power.is_noirq_suspended);
		assert(units[i].power.is_late_suspended == (i != DIRECT));
	}
	mutex_unlock(&irqs_masked);
	irq_restores++;
}

static void device_wakeup_disarm_wake_irqs(void)
{
	assert(!irqs_masked && irq_restores == 1);
	mutex_unlock(&wakes_armed);
}
#endif

#include "dpm.h"

#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
/* The wait itself has a separate test. Exercise its caller while the
 * real PM device lists and IRQ ordering are still observable here.
 */
static int shiba_dpm_idle_wait(struct shiba_idle_report *report)
{
	assert(report == &shiba_dpm.idle && !idle_waits);
	idle_waits++;
	assert(shiba_dpm.owner == current && !shiba_dpm.resuming && held);
	assert(irqs_masked && wakes_armed && tcpm_paused && !dpm_list_mtx);
	assert(!noirq_resumes && noirq_suspends == UNITS + 1);
	assert(timer_state == DESTROYED && !active_timer && masked_checks == 2);
	assert(shiba_dpm.still_masked == IRQ_COUNT && shiba_dpm.completed_us);
	assert(shiba_dpm.deadline - jiffies > 750);
	report->entered = true;
	report->fallback = fault == IDLE_WAIT_ERR;
	report->fired_us = report->fallback ? 0 : 201000;
	report->returned_us = report->fallback ? 450000 : 202000;
	jiffies += report->returned_us / 1000;
	return report->fallback ? -EIO : 0;
}
#endif

#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
/* Keep Power armed across both controls and disarm it after IRQ restoration. */
static int shiba_dpm_power_arm(void)
{
	assert(tcpm_paused && !wakes_armed && !irqs_masked && !dpm_list_mtx);
	assert(shiba_dpm.owner == current && !shiba_dpm.resuming && held);
	assert(!power_attempts && !power_armed && !noirq_suspends);
	power_attempts++;
	if (fault == POWER_ARM_ERR || fault == POWER_ARM_ZERO)
		return fault == POWER_ARM_ERR ? -ENXIO : 0;
	power_armed = true;
	return POWER_IRQ;
}

static int shiba_dpm_power_wait(unsigned int irq, struct shiba_idle_report *report)
{
	assert(irq == POWER_IRQ && report == &shiba_dpm.power && power_armed && !power_waits);
	assert(shiba_dpm.owner == current && !shiba_dpm.resuming && held);
	assert(irqs_masked && wakes_armed && tcpm_paused && !dpm_list_mtx);
	assert(!noirq_resumes && noirq_suspends == UNITS + 1 && masked_checks == 3);
	assert(idle_waits == 1 && shiba_dpm.idle.entered && !shiba_dpm.idle.fallback);
	assert(shiba_dpm.idle_masked == IRQ_COUNT && shiba_dpm.deadline - jiffies > 750);
	power_waits++;
	/* A wait just inside the wall-clock limit can span 7500 ticks. */
	power_elapsed = fault == POWER_LAST_TICK ? 7500 : fault == POWER_OVERRUN ? 7501 : 3500;
	jiffies += power_elapsed;
	report->entered = fault != POWER_WAIT_ERR;
	report->fallback = fault == POWER_LAST_TICK;
	report->returned_us = report->fallback ? 7499999 : 3500000;
	return fault == POWER_WAIT_ERR ? -EIO : 0;
}

static int shiba_dpm_power_disarm(void)
{
	assert(tcpm_paused && !wakes_armed && !irqs_masked && !dpm_list_mtx);
	assert(power_armed && !power_disarms && irq_restores == !!noirq_suspends);
	power_armed = false;
	power_disarms++;
	return fault == POWER_DISARM_ERR ? -EIO : 0;
}
#endif

#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
static int ordered[UNITS], pending;

#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
/* Late callbacks mirror normal suspend order, without the device lock. */
static int late_pending, suspended_checks;

static int late_transition(struct device *d)
{
	bool early = pm_transition.event == PM_EVENT_RESUME;
	int i = d - units;

	assert(held && console_off && restricted && cpu_off && freq_off);
	assert(shiba_dpm.owner == current && pending == UNITS - 1);
#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST
	assert(!wakes_armed && !irqs_masked && list_empty(&dpm_noirq_list));
#endif
	assert(!dpm_list_mtx && !d->locked && d->runtime && d->blocked);
	assert(d->power.disable_depth == d->initial_depth + 1);
	assert(d->power.is_suspended && d->power.is_late_suspended == early);
	assert(shiba_dpm_pinctrl(d, !early) == -EBUSY);
	/* Perturb the snapshot, leaving runtime PM itself balanced for unwind. */
	if (i == target && fault == (early ? BAD_EARLY_DEPTH : BAD_LATE_DEPTH))
		d->power.shiba_late_depth ^= 1;
	if (early) {
		if (late_pending > 1)
			assert(shiba_dpm_pinctrl(&units[ordered[late_pending - 2]], true) == -EIO);
		assert(late_pending && ordered[--late_pending] == i);
		assert(!shiba_dpm_pinctrl(d, true));
		return fault == EARLY_ERR && i == target ? -ENXIO : 0;
	}
	assert(late_pending < pending && ordered[late_pending] == i);
	if (fault == LATE_ERR && i == target)
		return -ENXIO;
	if (fault == SLOW_LATE && i == target)
		jiffies += 2000;
	assert(!shiba_dpm_pinctrl(d, false));
	assert(shiba_dpm_pinctrl(d, false) == -EBUSY);
	late_pending++;
	return 0;
}
#endif

static int transition(struct device *d)
{
	bool resume = pm_transition.event == PM_EVENT_RESUME;
	int i = d - units;

	assert(held && console_off && restricted && cpu_off && freq_off);
	assert(shiba_dpm.owner == current && shiba_dpm.resuming == resume);
	assert(d->locked && d->runtime && d->blocked && !dpm_list_mtx);
	assert(d->power.disable_depth == d->initial_depth && !d->power.is_late_suspended);
	assert(i != DIRECT && i < UNITS); /* Direct and syscore skip callbacks. */
	if (resume)
		assert(pending && ordered[--pending] == i);
	else {
		assert(!pending || ordered[pending - 1] > i);
		if (fault == SUSPEND_ERR && i == target)
			return -ENXIO;
		ordered[pending++] = i;
		if (fault == SLOW_SUSPEND && i == target)
			jiffies += 2000;
	}
	if (i >= FIRST_PATH && i < FIRST_PATH + SHIBA_DPM_PATHS &&
	    !(i == target && (fault == NO_MARK || (resume && fault == NO_RESUME_MARK)))) {
		enum shiba_dpm_path path = i - FIRST_PATH;

		assert(shiba_dpm_mark(path, !resume) == -EBUSY);
		assert(!shiba_dpm_mark(path, resume));
		assert(shiba_dpm_mark(path, resume) == -EBUSY);
	}
	return resume && fault == RESUME_ERR && i == target ? -ENXIO : 0;
}

static bool check(void *context, bool suspended)
{
	assert(context == &units[HOST] && held && console_off && restricted);
	assert(cpu_off == suspended && freq_off == suspended);
	assert((pending > 0) == suspended);
#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
	if (suspended) {
		bool late = !list_empty(&dpm_late_early_list);

		assert(units[DIRECT].power.direct_complete);
		assert(!units[PARENT].power.direct_complete && !units[SUPPLIER].power.direct_complete);
		suspended_checks++;
		for (int i = 0; i <= UNITS; i++) {
			struct device *d = &units[i];

			assert(d->power.is_late_suspended == (late && i != DIRECT));
			assert(d->power.disable_depth == d->initial_depth + (late || i == DIRECT));
		}
		if (suspended_checks == 3 && fault == BAD_DIRECT_DEPTH)
			units[DIRECT].power.shiba_late_depth ^= 1;
		if ((late && fault == BAD_LATE_CHECK) ||
		    (suspended_checks == 3 && fault == BAD_EARLY_CHECK))
			return false;
	}
#endif
	return fault != (suspended ? BAD_SUSPEND_CHECK : BAD_RESUME_CHECK);
}
#endif

static void run(enum fault f, int index, int expected)
{
	static const struct dev_pm_ops ops = {
		.prepare = prepare, .complete = complete_device,
#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST
		/* The real selector must stay closed even for a bound driver. */
		.suspend_noirq = forbidden, .resume_noirq = forbidden,
#endif
	};
	static const struct driver driver = { .pm = &ops };
	struct list_head *node;
	int count = UNITS, ret;

	target = index;
	fault = f;
	held = false;
	attempts = reports = 0;
	jiffies = ~0UL - 500; /* Wrap during the deadline tests. */
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	unsigned long deadline = jiffies + 2000;

	power_attempts = power_disarms = power_waits = power_elapsed = 0;
#endif
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
	count++;
	pm_async_enabled = f == ASYNC;
#endif
	INIT_LIST_HEAD(&dpm_list);
	for (int i = 0; i < count; i++) {
		units[i] = (struct device){ .driver = &driver, .power.syscore = i == UNITS };
		list_add_tail(&units[i].power.entry, &dpm_list);
		INIT_LIST_HEAD(&units[i].suppliers);
	}
	units[DIRECT].runtime_suspended = true;
#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
	/* Suspend reaches HOST before its parent and ordinary supplier, but
	 * visits consumer 0 after DIRECT has taken its runtime PM disable.
	 */
	struct device_link ordinary = { .supplier = &units[SUPPLIER], .flags = DL_FLAG_MANAGED };
	struct device_link sync = { .supplier = &units[DIRECT],
		.flags = DL_MARKER_FLAGS | DL_FLAG_SYNC_STATE_ONLY };

	units[HOST].parent = &units[PARENT];
	units[PARENT].runtime_suspended = units[SUPPLIER].runtime_suspended = true;
	list_add(&ordinary.c_node, &units[HOST].suppliers);
	list_add(&sync.c_node, &units[0].suppliers);
	units[DIRECT].initial_depth = units[DIRECT].power.disable_depth =
		f == MAX_DIRECT_DEPTH ? 7 : 1;
	suspended_checks = 0;
	units[FIRST_PIN].initial_depth = units[FIRST_PIN].power.disable_depth =
		f == MAX_DEPTH ? 7 : 6;
#endif
	ret = shiba_dpm_rehearse(&units[HOST], &held);
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
	if (!ret) {
#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST
		irq_restores = noirq_suspends = noirq_resumes = 0;
		if (f == WAKE_IRQ)
			units[HOST].power.wakeirq = &units[HOST];
#endif
#ifdef CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST
		clock_us = 10000000;
		masked_checks = idle_waits = 0;
		timer_state = IDLE;
#endif
		assert(held && depth == UNITS && list_empty(&dpm_list));
		assert(shiba_dpm_mark(SHIBA_DPM_UFS, false) == -EBUSY);
		if (f != NO_CYCLE)
			ret = shiba_dpm_cycle(check, &units[HOST]);
		assert(!shiba_dpm.owner && !pending && list_empty(&dpm_suspended_list));
		assert(!cpu_off && !freq_off && !console_off && !restricted);
		assert(shiba_dpm.resumed == shiba_dpm.suspended);
#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST
		assert(!tcpm_paused && !wakes_armed && !irqs_masked && list_empty(&dpm_noirq_list));
		assert(shiba_dpm.noirq == shiba_dpm.restored);
		assert(!shiba_dpm.noirq_calls && !shiba_dpm.restore_calls);
		if (f == OK || f == NOIRQ_RESUME_ERR || f == IRQ_MASK || f == IRQ_EXIT ||
		    f == TCPM_RELEASE || f == MASK_COUNT || f == EXIT_COUNT) {
			assert(irq_restores == 1 && noirq_suspends == UNITS + 1);
			assert(shiba_dpm.noirq == UNITS - 1);
		}
		if (f == SLOW_NOIRQ) {
			assert(irq_restores == 1 && noirq_suspends == (unsigned int)(UNITS - index + 1));
			assert(shiba_dpm.noirq == (unsigned int)(UNITS - index - 1 - (index < DIRECT)));
		}
		if (f == WAKE_IRQ || f == TCPM_BUSY || f == IRQ_ENTRY)
			assert(!irq_restores && !noirq_suspends);
#endif
#ifdef CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST
		assert(!active_timer && (timer_state == IDLE || timer_state == DESTROYED));
		if (f == TIMER_BUDGET || f == IRQ_MASK || f == MASK_COUNT)
			assert(timer_state == IDLE && masked_checks == 1);
		if (f == OK || (f >= TIMER_EDGES && f <= IDLE_MASK_COUNT)) {
			unsigned int checks = 2 + idle_waits;
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
			checks += power_waits;
#endif
			assert(timer_state == DESTROYED && masked_checks == checks && irq_restores == 1);
			if (f != TIMER_MASK_ERR && f != TIMER_MASK_COUNT)
				assert(shiba_dpm.still_masked == IRQ_COUNT);
			assert(shiba_dpm.timer_done.done == (f != TIMER_MISS));
			if (!expected) {
				assert(shiba_dpm.fired_us == (f == TIMER_EDGES ? 200000 : 201000));
				assert(shiba_dpm.completed_us == (f == TIMER_EDGES ? 499999 : 202000));
			}
		}
#endif
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
		if (f == OK || f == TIMER_EDGES || (f >= IDLE_LAST_MS && f <= IDLE_MASK_COUNT)) {
			assert(idle_waits == 1 && shiba_dpm.idle.entered);
			assert(shiba_dpm.idle.fallback == (f == IDLE_WAIT_ERR));
			assert(shiba_dpm.idle_masked == (f == IDLE_MASK_ERR ? -EIO :
						      f == IDLE_MASK_COUNT ? 6 : IRQ_COUNT));
		} else if (f >= TIMER_BUDGET && f <= IDLE_BUDGET) {
			assert(!idle_waits && !shiba_dpm.idle_masked);
		}
#endif
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
		assert(!power_armed);
		assert(power_disarms == (shiba_dpm.power_irq > 0));
		/* Only time spent inside the bounded wait may extend the deadline.
		 * Each normal Power wait crosses the unsigned tick wrap.
		 */
		assert(shiba_dpm.deadline == deadline + (f == POWER_OVERRUN ? 0 : power_elapsed));
		if (f == POWER_ARM_ERR || f == POWER_ARM_ZERO || f == POWER_ENTRY_COUNT) {
			assert(power_attempts == 1 && power_disarms == (f == POWER_ENTRY_COUNT));
			assert(!noirq_suspends && !irq_restores && !masked_checks && !power_waits);
		}
		if (f == POWER_BUDGET || f == IDLE_LAST_MS)
			assert(!power_waits && masked_checks == 3 && irq_restores == 1);
		if (f == OK || f == TIMER_EDGES || f >= POWER_LAST_MS) {
			assert(power_attempts == 1 && power_disarms == 1 && power_waits == 1);
			assert(irq_restores == 1 && shiba_dpm.noirq == UNITS - 1);
			assert(shiba_dpm.power.entered == (f != POWER_WAIT_ERR));
			assert(shiba_dpm.power.fallback == (f == POWER_LAST_TICK));
			assert(masked_checks == (f == POWER_OVERRUN ? 3 : 4));
			assert(shiba_dpm.power_masked == (f == POWER_OVERRUN ? 0 :
			       f == POWER_MASK_ERR ? -EIO : f == POWER_MASK_COUNT ? IRQ_COUNT + 1 : IRQ_COUNT));
		}
#endif
#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
		assert(!reading_links);
		if (f == BAD_DIRECT_DEPTH) {
			assert(shiba_dpm.direct == 1 && !shiba_dpm.direct_restored);
			assert(async_error == -EIO);
		} else {
			assert(shiba_dpm.direct_restored == shiba_dpm.direct);
		}
		assert(list_empty(&dpm_late_early_list) && !late_pending && !shiba_dpm.pins_pending);
		assert(shiba_dpm.early == shiba_dpm.late);
		for (int i = 0; i < PINS; i++)
			assert(!shiba_dpm.pins[i]);
		if (f == OK) {
			assert(shiba_dpm.sync_preserved == 1 && shiba_dpm.skipped == 1);
			assert(suspended_checks == 3 && shiba_dpm.late == UNITS);
			assert(shiba_dpm.late_calls == PINS && shiba_dpm.early_calls == PINS);
		}
		if (f == LATE_ERR)
			assert(shiba_dpm.late == (unsigned int)(UNITS - index));
#endif
		if (f == SUSPEND_ERR)
			assert(shiba_dpm.suspended == (unsigned int)(UNITS - index - 1));
		if (f == OK || f == RESUME_ERR) {
			assert(shiba_dpm.suspended == UNITS && shiba_dpm.syscore == 1);
			assert(shiba_dpm.direct == 1 && shiba_dpm.suspend_calls == UNITS - 1);
			assert(shiba_dpm.resume_calls == UNITS - 1);
			assert(async_error == (f == RESUME_ERR ? -ENXIO : 0));
		}
		ret = shiba_dpm_finish(&units[HOST], &held, ret);
	}
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	/* A late completion can still fail after the eight device reports. */
	assert(reports == (f == SLOW_COMPLETE ? 8 : expected ? 0 : 9));
#elif defined(CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST)
	assert(reports == (expected ? 0 : 8));
#elif defined(CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST)
	assert(reports == (expected ? 0 : 7));
#elif defined(CONFIG_SHIBA_PHOSH_NOIRQ_TEST)
	assert(reports == (expected ? 0 : 6));
#else
	assert(reports == (expected ? 0 : (PINS ? 4 : 2)));
#endif
#else
	assert(reports == !expected);
#endif
	assert(ret == expected);
	assert(!depth && !dpm_list_mtx && !thermal_blocked && !probing_blocked);
	assert(list_empty(&dpm_prepared_list));
	assert(held == (f == NO_PUT));
	assert(shiba_dpm.completed == shiba_dpm.prepared);
	assert(shiba_dpm.complete_calls == min(shiba_dpm.completed, (unsigned int)UNITS));
	assert(shiba_dpm.prepare_calls == (unsigned int)attempts);
	if (!expected)
		assert(attempts == UNITS);
	node = dpm_list.next;
	for (int i = 0; i < count; i++, node = node->next) {
		struct device *d = &units[i];

		assert(node == &d->power.entry && !d->power.is_prepared && !d->power.lock);
		assert(!d->locked && !d->ref && !d->runtime && !d->blocked);
		assert(d->power.disable_depth == d->initial_depth);
		assert(!d->power.is_suspended && !d->power.is_late_suspended && !d->power.is_noirq_suspended);
	}
	assert(node == &dpm_list);
}

int main(void)
{
	run(OK, 0, 0);
	run(NO_GET, HOST, -EIO);
#ifdef CONFIG_SHIBA_PHOSH_DEVPM_TEST
	run(IO, HOST, -EIO);
	run(NO_CYCLE, 0, -EIO);
	run(ASYNC, 0, -EBUSY);
	run(SLOW_SUSPEND, HOST, -ETIMEDOUT);
	run(BAD_SUSPEND_CHECK, 0, -EIO);
	run(BAD_RESUME_CHECK, 0, -EIO);
	for (int i = 0; i < UNITS; i++) {
		if (i != DIRECT) {
			run(SUSPEND_ERR, i, -ENXIO);
			run(RESUME_ERR, i, -EIO);
		}
		if (i >= FIRST_PATH && i < FIRST_PATH + SHIBA_DPM_PATHS) {
			run(NO_MARK, i, -EIO);
			run(NO_RESUME_MARK, i, -EIO);
		}
	}
	puts("DPM: synchronous suspend/resume, endpoint checks and failure unwind passed");
#ifdef CONFIG_SHIBA_PHOSH_LATE_TEST
	run(MAX_DEPTH, FIRST_PIN, -EBUSY);
	run(MAX_DIRECT_DEPTH, DIRECT, -EBUSY);
	run(BAD_DIRECT_DEPTH, DIRECT, -EIO);
	run(MISSING_PIN, FIRST_PIN, -EIO);
	run(UNKNOWN_LATE, HOST, -EBUSY);
	run(UNKNOWN_EARLY, HOST, -EIO);
	run(SLOW_LATE, FIRST_PIN, -ETIMEDOUT);
	run(BAD_LATE_CHECK, 0, -EIO);
	run(BAD_EARLY_CHECK, 0, -EIO);
	run(BAD_LATE_DEPTH, FIRST_PIN, -EIO);
	run(BAD_EARLY_DEPTH, FIRST_PIN, -EIO);
	for (int i = FIRST_PIN; i < UNITS; i++) {
		run(LATE_ERR, i, -EIO);
		run(EARLY_ERR, i, -EIO);
	}
	puts("DPM: sync-only links, direct completion, late/early pinctrl order and runtime unwind passed");
#ifdef CONFIG_SHIBA_PHOSH_NOIRQ_TEST
	run(WAKE_IRQ, HOST, -EBUSY);
	run(TCPM_BUSY, HOST, -EBUSY);
	run(TCPM_RELEASE, HOST, -EIO);
	run(IRQ_ENTRY, HOST, -EBUSY);
	run(IRQ_MASK, HOST, -EIO);
	run(IRQ_EXIT, HOST, -EIO);
	run(MASK_COUNT, HOST, -EIO);
	run(EXIT_COUNT, HOST, -EIO);
	for (int i = 0; i < UNITS; i++) {
		if (i == DIRECT)
			continue;
		run(SLOW_NOIRQ, i, -EIO);
		run(NOIRQ_RESUME_ERR, i, -EIO);
	}
	puts("DPM: noirq ordering, closed callbacks, partial rollback and IRQ restoration passed");
#ifdef CONFIG_SHIBA_PHOSH_IRQ_TIMER_TEST
	run(TIMER_BUDGET, 0, -EIO);
	run(TIMER_EDGES, 0, 0);
	run(TIMER_MISS, 0, -EIO);
	run(TIMER_RACE, 0, -EIO);
	run(TIMER_EARLY, 0, -EIO);
	run(TIMER_LATE, 0, -EIO);
	run(TIMER_LATE_TASK, 0, -EIO);
	run(TIMER_REVERSED, 0, -EIO);
	run(TIMER_MASK_ERR, 0, -EIO);
	run(TIMER_MASK_COUNT, 0, -EIO);
	puts("DPM: timer boundaries, racing callback, mask recheck and cleanup passed");
#ifdef CONFIG_SHIBA_PHOSH_IDLE_LOOP_TEST
	run(IDLE_BUDGET, 0, -EIO);
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	/* The idle wait succeeds but leaves too little time to start Power. */
	run(IDLE_LAST_MS, 0, -ETIMEDOUT);
#else
	run(IDLE_LAST_MS, 0, 0);
#endif
	run(IDLE_WAIT_ERR, 0, -EIO);
	run(IDLE_MASK_ERR, 0, -EIO);
	run(IDLE_MASK_COUNT, 0, -EIO);
	puts("DPM: idle budget, wait failure, mask recheck and cleanup passed");
#ifdef CONFIG_SHIBA_PHOSH_POWER_WAKE_TEST
	run(POWER_ARM_ERR, 0, -EBUSY);
	run(POWER_ARM_ZERO, 0, -EBUSY);
	run(POWER_ENTRY_COUNT, 0, -EBUSY);
	run(POWER_BUDGET, 0, -ETIMEDOUT);
	run(POWER_LAST_MS, 0, 0);
	run(POWER_WAIT_ERR, 0, -EIO);
	run(POWER_LAST_TICK, 0, 0);
	run(POWER_OVERRUN, 0, -ETIMEDOUT);
	run(POWER_MASK_ERR, 0, -EIO);
	run(POWER_MASK_COUNT, 0, -EIO);
	run(POWER_DISARM_ERR, 0, -EIO);
	run(POWER_WAKE_IRQ, 0, -EIO);
	run(POWER_PENDING, 0, -EIO);
	run(SLOW_COMPLETE, HOST, -EIO);
	puts("DPM: Power arm, bounded wait, deadline accounting and failure unwind passed");
#endif
#endif
#endif
#endif
#endif
#else
	run(NO_PUT, HOST, -EIO);
	for (int i = 0; i < UNITS; i++) {
		run(BUSY, i, -EBUSY);
		run(AGAIN, i, -EAGAIN);
		run(IO, i, -EIO);
		run(TIMEOUT, i, i == UNITS - 1 ? -EIO : -ETIMEDOUT);
		run(SLOW_COMPLETE, i, -EIO);
	}
	puts("DPM: ordered prepare, reverse completion, reference checks and faults passed");
#endif
	return 0;
}

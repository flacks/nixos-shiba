// SPDX-License-Identifier: GPL-2.0-only
/* Host model of the two sysfs controls sharing the Shiba PCI host. */
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
#include <sys/wait.h>
#include <unistd.h>
#endif

#define CONFIG_SHIBA_WLAN_CLIENT 1
#define CONFIG_SHIBA_WLAN_MSI 1
#define CONFIG_PCIEASPM 1
#define IS_ENABLED(x) IS_ENABLED_##x
#define IS_ENABLED_CONFIG_SHIBA_WLAN_MSI CONFIG_SHIBA_WLAN_MSI
#define IS_ENABLED_CONFIG_PCIEASPM CONFIG_PCIEASPM
#ifdef CONFIG_SHIBA_PHOSH_METER_TEST
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_METER_TEST 1
#else
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_METER_TEST 0
#endif
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST 1
#else
#define IS_ENABLED_CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST 0
#endif
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define BIT(n) (1U << (n))
#define atomic_t int
#define ATOMIC_INIT(x) (x)
#define atomic_xchg(p, v) __atomic_exchange_n(p, v, __ATOMIC_SEQ_CST)
#define pcie_aspm_support_enabled() false
#define of_machine_is_compatible(s) (!strcmp(s, "google,ZUMA SHIBA"))
#define dev_get_drvdata(d) ((d)->drvdata)
#define to_platform_device(d) (d)
#define dev_err(...) ((void)0)
#define DEVICE_ATTR_WO(name) struct device_attribute dev_attr_##name = { .store = name##_store }
#define DEVICE_ATTR_ADMIN_RO(name) struct device_attribute dev_attr_##name
#define DEVICE_ATTR_RO(name) struct device_attribute dev_attr_##name = { .show = name##_show }
#define sysfs_emit(buf, fmt, value) snprintf(buf, 16, fmt, value)
#define ATTRIBUTE_GROUPS(name)

typedef uint32_t u32;
struct device { void *drvdata, *of_node; };
struct attribute { int unused; };
struct device_attribute {
	struct attribute attr;
	ssize_t (*show)(struct device *, struct device_attribute *, char *);
	ssize_t (*store)(struct device *, struct device_attribute *, const char *, size_t);
};
struct mutex { bool held; };
struct notifier_block { int unused; };
struct shiba_route { int unused; };
struct shiba_wlan_link {
	bool attempted, stop_error;
	void *port, *ufs;
	struct { u32 retained; bool uncertain; } regs;
};
struct shiba_wlan_msi {
	struct { struct { void *irq_domain; } pp; } pci;
	bool armed, event;
};

#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
static struct mutex system_transition_mutex;
#endif
#if defined(CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST) && defined(CONFIG_SHIBA_PHOSH_CALLBACKS_TEST)
#ifndef CONFIG_SHIBA_PHOSH_METER_TEST
#define TEST_POWER_REQUEST
static bool power_first;
#endif
bool shiba_phosh_power_requested(void);
#define lockdep_assert_held(m) assert((m) == &system_transition_mutex && (m)->held)
#endif

static void mutex_lock(struct mutex *m)
{
	assert(!m->held);
	m->held = true;
}

static void mutex_unlock(struct mutex *m)
{
	assert(m->held);
#ifdef TEST_POWER_REQUEST
	if (m == &system_transition_mutex)
		assert(!shiba_phosh_power_requested());
#endif
	m->held = false;
}

static void drop(struct mutex **m)
{
	mutex_unlock(*m);
}

#define guard(type) struct mutex *locked __attribute__((cleanup(drop))) = acquire
static struct mutex *acquire(struct mutex *m)
{
	mutex_lock(m);
	return m;
}

static int trained;
#if defined(CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST) || defined(CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST)
#define TEST_THAW_LINK
static void *shiba_live_io;
static struct { void *owner, *bus; } shiba_root, shiba_ep;
static struct { unsigned int depth; } shiba_config;
static struct { void *parent, *child; } shiba_aperture;
static unsigned int starts, stops, stopped;
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
static bool rescanning, shiba_client_released;
#define pci_lock_rescan_remove() do { assert(!rescanning); rescanning = true; } while (0)
#define pci_unlock_rescan_remove() do { assert(rescanning); rescanning = false; } while (0)
enum link_fault { TRAIN_FAIL, STOP_FAIL, LATE_RELEASE, NO_IRQ, NO_DRAIN, CLEAN };
#else
enum link_fault {
	BUSY_DOMAIN, BUSY_PMU, BUSY_CLIENT, BAD_READ, TRAIN_FAIL, STOP_FAIL,
	LEFT_DOMAIN, WRONG_MASTER, WRONG_EVENT, WRONG_PMU,
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
	NO_DRAIN,
#endif
	CLEAN,
};
#endif
static enum link_fault issue;
struct shiba_host;
static bool shiba_phosh_host_idle(struct device *d, struct shiba_host *host);
static int shiba_host_train(struct device *d, struct shiba_host *host);
static int shiba_host_stop(struct shiba_host *host);
static int shiba_wlan_check(struct device *d, u32 *word);
static bool irq_find_matching_host(void *node, int type);
static void dev_info(struct device *d, const char *msg, ...);
#else
#define shiba_host_train(dev, host) (++trained, 0)
#define shiba_host_stop(host) (-EIO)
#endif
#define DOMAIN_BUS_PCI_MSI 1
#include "host.h"

static struct shiba_host h;
static struct device dev = { .drvdata = &h, .of_node = &h };
#define LINK(s) dev_attr_link.store(&dev, &dev_attr_link, s, sizeof(s) - 1)

#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
static bool admin = true, domain, pm_freezing, pm_nosig_freezing;
static unsigned int freeze_timeout_msecs = 2000;
static enum { SYSTEM_RUNNING, SYSTEM_RESTART } system_state;
static u32 pmu = SHIBA_PHY_ISOLATED;
static int pmu_error;
static unsigned int checks, begins, users, threads, storage, thaws, notices;
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
#ifdef CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST
static_assert(SHIBA_PHOSH_IDLE_CYCLES == 30);
#else
static_assert(SHIBA_PHOSH_IDLE_CYCLES == 3);
#endif
static char requests[SHIBA_PHOSH_IDLE_CYCLES][sizeof("freeze-30\n")];
static unsigned int step, markers;
#ifdef TEST_POWER_REQUEST
#define REQUEST (power_first && !step ? "freeze-1-power\n" : requests[step])
#else
#define REQUEST requests[step]
#endif
#define ANOTHER (step + 1 < SHIBA_PHOSH_IDLE_CYCLES)
#else
#define REQUEST "freeze\n"
#define ANOTHER false
#endif
static enum failure {
	REBOOTING, USERS_BUSY, THREADS_BUSY, BAD_TIMEOUT, USERS_FAIL,
	THREADS_FAIL, STORAGE_FAIL,
#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
	CL0_FAIL,
#endif
	PMU_ERROR, PMU_CHANGED, DOMAIN_ADDED, HOST_STARTED,
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
	STOP_CHANGED,
#endif
	OK,
} fault;

#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
/* A complete idle record for a different radio lifetime must not count. */
static void idle_round(unsigned int number)
{
	h.ram_restarted = number - 1;
	h.ram_stops = h.ram_attempts = h.ram_passes = number;
}
#endif

#define CAP_SYS_ADMIN 21
#define capable(cap) ((cap) == CAP_SYS_ADMIN && admin)
#define mutex_trylock(m) (!(m)->held && acquire(m))
static bool access_locked(void)
{
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
	if (!pm_freezing && !pm_nosig_freezing)
		return h.lock.held;
#endif
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
	if (notices && step >= 2 && !pm_freezing && !pm_nosig_freezing)
		return h.lock.held;
#endif
	return system_transition_mutex.held && h.lock.held;
}

static bool irq_find_matching_host(void *node, int type)
{
	assert(node == dev.of_node && type == DOMAIN_BUS_PCI_MSI);
	assert(access_locked());
	return domain;
}

static int shiba_wlan_check(struct device *d, u32 *word)
{
	assert(d == &dev && access_locked());
	assert(!pm_freezing || fault == USERS_BUSY);
	assert(!pm_nosig_freezing || fault == THREADS_BUSY);
	checks++;
	*word = pmu;
	return pmu_error;
}

static void dev_info(struct device *d, const char *msg, ...)
{
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
	if (!strcmp(msg, "phosh Wi-Fi restart after thaw\n")) {
		assert(d == &dev && h.lock.held && !system_transition_mutex.held);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
		assert(stopped == step + 1);
#else
		assert(step == 2 && stopped == 1);
#endif
		assert(notices && !h.phosh_pcie_ready && h.ram_restarted == starts);
		assert(trained == (int)stopped && ++starts == stopped);
		return;
	}
	if (!strcmp(msg, "radio cycle=%u irq=1 drained=1 restored=1\n")) {
		va_list args;

		va_start(args, msg);
		assert(va_arg(args, unsigned int) == ++stopped);
		va_end(args);
		assert(d == &dev && h.lock.held && !h.online && stopped == h.ram_stops);
		assert(stops == stopped && !h.ram_failed && issue == CLEAN);
		return;
	}
#endif
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
	if (!strcmp(msg, "phosh PCIe start after thaw\n")) {
		assert(d == &dev && h.lock.held && notices && step >= 2);
		assert(!starts++ && !trained && !stops && !h.phosh_pcie_ready);
		return;
	}
	if (!strcmp(msg, "phosh PCIe stopped after thaw\n")) {
		assert(d == &dev && h.lock.held && !h.online);
		assert(starts && trained && stops && !stopped++ && issue == CLEAN);
		return;
	}
#endif
	assert(d == &dev && system_transition_mutex.held);
#ifdef TEST_POWER_REQUEST
	assert(!shiba_phosh_power_requested());
#endif
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	if (!strcmp(msg, "phosh idle cycle=%u begin\n")) {
		va_list args;

		va_start(args, msg);
		assert(va_arg(args, unsigned int) == step + 1);
		va_end(args);
		assert(!markers++ && !begins && !users && checks == 1);
		return;
	}
	assert(markers == 1);
#endif
	if (!strcmp(msg, "phosh freezer begin host idle\n")) {
		assert(h.freeze_attempted && !h.lock.held && !begins++ && checks == 1);
	} else {
		assert(!strcmp(msg, "phosh freezer thawed host idle\n"));
		assert(h.freeze_attempted == !ANOTHER);
		assert(h.lock.held && !notices++ && checks == 2 && thaws == 1);
#ifdef TEST_THAW_LINK
		assert(!h.phosh_pcie_ready);
#endif
	}
}

static void check_freezing(void);

static int freeze_processes(void)
{
	check_freezing();
	assert(!pm_freezing && !pm_nosig_freezing && !users++);
	if (fault == USERS_FAIL)
		return -EAGAIN; /* Already thawed by freeze_processes(). */
	pm_freezing = true;
	return 0;
}

static int freeze_kernel_threads(void)
{
	check_freezing();
	assert(pm_freezing && !pm_nosig_freezing && !threads++);
	if (fault == THREADS_FAIL)
		return -ETIMEDOUT;
	pm_nosig_freezing = true;
	return 0;
}

static int shiba_ufs_check_freeze(void)
{
	check_freezing();
	assert(pm_freezing && pm_nosig_freezing && !storage++);
	return fault == STORAGE_FAIL ? -EBUSY : 0;
}

#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
static unsigned int pre_thaw;
static int shiba_cl0_before_thaw(void)
{
	check_freezing();
	assert(pm_freezing && pm_nosig_freezing && storage == 1 && !thaws);
	assert(fault != STORAGE_FAIL && !pre_thaw++);
	return fault == CL0_FAIL ? -ETIME : 0;
}
#endif

static void thaw_processes(void)
{
	check_freezing();
	assert(pm_freezing && pm_nosig_freezing == (fault != THREADS_FAIL) && !thaws++);
#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
	assert(pre_thaw == (fault > STORAGE_FAIL));
#endif
	pm_freezing = pm_nosig_freezing = false;
	/* Change the hardware while the host mutex is dropped. */
	pmu_error = fault == PMU_ERROR ? -EAGAIN : 0;
	if (fault == PMU_CHANGED)
		pmu ^= BIT(10);
	domain = fault == DOMAIN_ADDED;
	if (fault == HOST_STARTED)
		h.online = true;
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
	if (fault == STOP_CHANGED)
		idle_round(stopped + 1);
#endif
}
#endif

#include "freezer.h"

#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
#define FREEZE_N(s, n) dev_attr_freezer_test.store(&dev, &dev_attr_freezer_test, s, n)
/* Malformed literals can contain a NUL. Valid requests have variable length. */
#define FREEZE(s) FREEZE_N(s, sizeof(s) - 1)
#define SUBMIT(s) FREEZE_N(s, strlen(s))

static void radio_blocked(void)
{
	int before = trained;

#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
	assert(LINK("start") == -EALREADY && LINK("restart") == -EBUSY);
#else
	assert(LINK("start") == -EOPNOTSUPP && LINK("restart") == -EINVAL);
#endif
	assert(!h.lock.held && trained == before);
}

static void check_freezing(void)
{
	assert(begins == 1 && h.freeze_attempted && !h.lock.held);
	assert(system_transition_mutex.held && SUBMIT(REQUEST) == -EBUSY);
#ifdef TEST_POWER_REQUEST
	assert(shiba_phosh_power_requested() == (power_first && !step));
	/* A competing request must not change the active wake choice. */
	assert(FREEZE("freeze-1-power\n") == -EBUSY);
	assert(FREEZE("freeze-1\n") == -EBUSY);
	assert(shiba_phosh_power_requested() == (power_first && !step));
#elif defined(CONFIG_SHIBA_PHOSH_METER_TEST)
	assert(!shiba_phosh_power_requested());
	assert(FREEZE("freeze-1-power\n") == -EINVAL);
#endif
	radio_blocked();
	assert(system_transition_mutex.held);
}

static void reject_busy(void)
{
	assert(SUBMIT(REQUEST) == -EBUSY);
	assert(!h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
	assert(!begins && !users && !thaws);
}

static void preconditions(void)
{
	admin = false;
	assert(SUBMIT(REQUEST) == -EPERM);
	admin = true;
	assert(FREEZE("freeze") == -EINVAL);
	assert(FREEZE("freeze\0") == -EINVAL);
	assert(FREEZE("freeze\n\n") == -EINVAL);
#ifndef TEST_POWER_REQUEST
	assert(FREEZE("freeze-1-power\n") == -EINVAL);
#endif
	assert(FREEZE("freeze-1-power") == -EINVAL);
	assert(FREEZE("freeze-1-power\0") == -EINVAL);
	assert(FREEZE("freeze-1-power\0\n") == -EINVAL);
	assert(FREEZE("freeze-1-powe\0\n") == -EINVAL);
	assert(FREEZE("freeze-1-power\n\n") == -EINVAL);
	assert(FREEZE("freeze-1-power\r\n") == -EINVAL);
	assert(FREEZE("freeze-1-POWER\n") == -EINVAL);
	assert(FREEZE("freeze-0-power\n") == -EINVAL);
	assert(FREEZE("freeze-01-power\n") == -EINVAL);
	assert(FREEZE("freeze-2-power\n") == -EINVAL);
	assert(FREEZE("freeze-3-power\n") == -EINVAL);
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	assert(FREEZE("freeze\n") == -EINVAL);
	assert(FREEZE("freeze-0\n") == -EINVAL);
#ifndef CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST
	assert(FREEZE("freeze-4\n") == -EINVAL);
	assert(FREEZE("freeze-10\n") == -EINVAL);
	assert(FREEZE("freeze-30\n") == -EINVAL);
#endif
	assert(FREEZE("freeze-31\n") == -EINVAL);
	assert(FREEZE("freeze-99\n") == -EINVAL);
	assert(FREEZE("freeze-1") == -EINVAL);
	assert(FREEZE("freeze-1\0") == -EINVAL);
	assert(FREEZE("freeze-1\n\n") == -EINVAL);
	assert(FREEZE("freeze-01\n") == -EINVAL);
	assert(FREEZE("freeze-09\n") == -EINVAL);
	assert(FREEZE("freeze-010\n") == -EINVAL);
	assert(FREEZE("freeze-10") == -EINVAL);
	assert(FREEZE("freeze-10\0") == -EINVAL);
	assert(FREEZE("freeze-10\r\n") == -EINVAL);
	assert(FREEZE("freeze-1\0\n") == -EINVAL);
	assert(FREEZE("freeze-1/\n") == -EINVAL);
	assert(FREEZE("freeze-1:\n") == -EINVAL);
	assert(FREEZE("freeze-+1\n") == -EINVAL);
	assert(FREEZE("freeze- 1\n") == -EINVAL);
	assert(FREEZE("freeze+1\n") == -EINVAL);
	assert(FREEZE("free\0e-1\n") == -EINVAL);
#else
	assert(FREEZE("freeze-1\n") == -EINVAL);
#endif
	mutex_lock(&system_transition_mutex);
	assert(SUBMIT(REQUEST) == -EBUSY);
	mutex_unlock(&system_transition_mutex);
	assert(!checks);

#define BUSY(member, value) do { \
	__auto_type saved = (member); \
	(member) = (value); \
	reject_busy(); \
	(member) = saved; \
} while (0)
	BUSY(h.closing, true);
	BUSY(h.online, true);
	BUSY(h.msi.pci.pp.irq_domain, &dev);
	BUSY(h.link.attempted, !h.link.attempted);
	BUSY(h.link.port, &dev);
	BUSY(h.link.ufs, &dev);
	BUSY(h.root, (void *)&dev);
	BUSY(h.child, (void *)&dev);
	BUSY(h.client, (void *)&dev);
	BUSY(h.master_attempted, !h.master_attempted);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
	BUSY(h.ram_failed, true);
	BUSY(h.ram_attempts, 0);
	BUSY(h.ram_passes, 0);
	BUSY(h.ram_stops, 0);
	BUSY(h.radio_irq, false);
	BUSY(h.radio_drained, false);
	BUSY(h.draining, false);
	BUSY(h.msi.event, false);
	BUSY(shiba_client_released, false);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
	BUSY(h.phosh_pcie_ready, true);
#endif
	for (unsigned int i = 1; i <= SHIBA_RAM_LINK_CYCLES; i++) {
		if (i == stopped)
			continue;
		idle_round(i);
		reject_busy();
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
		/* Even a matching stop must not permit a replay or skipped wake. */
		if (i <= SHIBA_PHOSH_IDLE_CYCLES)
			assert(SUBMIT(requests[i - 1]) == -EBUSY);
#ifdef TEST_POWER_REQUEST
		if (i == 1)
			assert(FREEZE("freeze-1-power\n") == -EBUSY);
#endif
#endif
	}
	idle_round(stopped);
#endif
	BUSY(h.fault, true);
	BUSY(h.quarantined, true);
	BUSY(domain, true);
	BUSY(pmu_error, -EIO);
	BUSY(pmu, pmu ^ BIT(10));
#undef BUSY
}

static void attempt(enum failure scenario)
{
	checks = begins = users = threads = storage = thaws = notices = 0;
	fault = scenario;
	system_state = fault == REBOOTING ? SYSTEM_RESTART : SYSTEM_RUNNING;
	pm_freezing = fault == USERS_BUSY;
	pm_nosig_freezing = fault == THREADS_BUSY;
	freeze_timeout_msecs = fault == BAD_TIMEOUT ? 20000 : 2000;
	radio_blocked();
	int expected = fault == OK ? (int)strlen(REQUEST) : fault >= PMU_ERROR ? -EIO :
		fault == USERS_FAIL ? -EAGAIN : fault == THREADS_FAIL ? -ETIMEDOUT : -EBUSY;
#ifdef CONFIG_SHIBA_PHOSH_METER_LONG_TEST
	pre_thaw = 0;
	if (fault == CL0_FAIL)
		expected = -ETIME;
#endif
	assert(SUBMIT(REQUEST) == expected);
	assert(h.freeze_attempted == !(fault == OK && ANOTHER));
	assert(!h.lock.held && !system_transition_mutex.held);
	assert(pm_freezing == (fault == USERS_BUSY) && pm_nosig_freezing == (fault == THREADS_BUSY));
	assert(users == (fault >= USERS_FAIL) && threads == (fault >= THREADS_FAIL));
	assert(storage == (fault >= STORAGE_FAIL) && thaws == threads);
	assert(begins == 1 && notices == (fault == OK));

	/* Restoring the environment must never rearm a consumed attempt. */
	system_state = SYSTEM_RUNNING;
	pm_freezing = pm_nosig_freezing = domain = h.online = false;
	freeze_timeout_msecs = 2000;
	pmu_error = 0;
	if (fault == PMU_CHANGED)
		pmu ^= BIT(10);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
	if (fault == STOP_CHANGED)
		idle_round(stopped);
#endif
	fault = OK;
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	assert(markers == 1);
	markers = 0;
#else
	unsigned int before = checks;
	assert(SUBMIT(REQUEST) == -EBUSY && checks == before);
	assert(h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
#endif
#ifdef TEST_THAW_LINK
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
	assert(h.phosh_pcie_ready == (scenario == OK));
#else
	assert(h.phosh_pcie_ready == (scenario == OK && !ANOTHER));
#endif
	if (h.phosh_pcie_ready)
		return;
#endif
	radio_blocked();
}

#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
static void reject_others(unsigned int allowed)
{
	/* Replays and skipped numbers are syntactically valid but out of order. */
#ifdef TEST_POWER_REQUEST
	if (allowed)
		assert(FREEZE("freeze-1-power\n") == -EBUSY);
#endif
	for (unsigned int i = 0; i < SHIBA_PHOSH_IDLE_CYCLES; i++) {
		if (i != allowed)
			assert(SUBMIT(requests[i]) == -EBUSY);
	}
	assert(!markers && !h.lock.held && !system_transition_mutex.held);
#ifdef TEST_THAW_LINK
	if (h.phosh_pcie_ready)
		return;
#endif
	radio_blocked();
}

#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
/* Model the PCI hardware boundary. Keep the actual readiness checks
 * on both sides of training and teardown.
 */
static int shiba_host_train(struct device *d, struct shiba_host *host)
{
	assert(d == &dev && host == &h && h.lock.held && !h.phosh_pcie_ready);
	assert(!system_transition_mutex.held && !pm_freezing && !pm_nosig_freezing);
	assert(step == 3 && starts == 1 && !trained++);
	h.link.attempted = true;
	if (issue == TRAIN_FAIL)
		return -ETIMEDOUT;
	h.online = true;
	h.msi.pci.pp.irq_domain = &dev;
	return 0;
}

static int shiba_host_stop(struct shiba_host *host)
{
	assert(host == &h && h.lock.held && h.online && trained && !stops++);
	if (issue == STOP_FAIL)
		return -EBUSY;
	h.online = false;
	h.msi.pci.pp.irq_domain = NULL;
	h.link.regs.retained = BIT(10);
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
	assert(h.client && h.client_driver);
	h.client = NULL;
	h.client_driver = NULL;
	h.draining = issue != NO_DRAIN;
#endif
	domain = issue == LEFT_DOMAIN;
	pmu = SHIBA_PHY_ISOLATED | (issue == WRONG_PMU ? 0 : BIT(10));
	return 0;
}

static void stopped_checks(void)
{
	mutex_lock(&h.lock);
	assert(shiba_phosh_host_stopped(&dev, &h));
#define REJECT(member, value) do { \
	__auto_type saved = (member); \
	(member) = (value); \
	assert(!shiba_phosh_host_stopped(&dev, &h)); \
	(member) = saved; \
} while (0)
	REJECT(h.online, true);
	REJECT(h.closing, true);
	REJECT(h.reserved, true);
	REJECT(h.bridge, true);
	REJECT(h.atu, true);
	REJECT(h.selector, true);
	REJECT(h.staged, 1);
	REJECT(h.bars, 1);
	REJECT(h.root, (void *)&dev);
	REJECT(h.child, (void *)&dev);
	REJECT(h.link.port, &dev);
	REJECT(h.link.ufs, &dev);
	REJECT(h.link.attempted, false);
	REJECT(h.link.stop_error, true);
	REJECT(h.link.regs.retained, 0);
	REJECT(h.link.regs.uncertain, true);
	REJECT(shiba_live_io, &dev);
	REJECT(shiba_root.owner, &dev);
	REJECT(shiba_root.bus, &dev);
	REJECT(shiba_ep.bus, &dev);
	REJECT(shiba_config.depth, 1);
	REJECT(shiba_aperture.parent, &dev);
	REJECT(shiba_aperture.child, &dev);
	REJECT(h.client, (void *)&dev);
	REJECT(h.client_driver, (void *)&dev);
	REJECT(h.master_attempted, !h.master_attempted);
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
	REJECT(h.draining, false);
#endif
	REJECT(h.fault, true);
	REJECT(h.quarantined, true);
	REJECT(h.msi.pci.pp.irq_domain, &dev);
	REJECT(h.msi.armed, true);
	REJECT(h.msi.event, !h.msi.event);
	REJECT(domain, true);
	REJECT(pmu_error, -EIO);
	REJECT(pmu, SHIBA_PHY_ISOLATED);
#undef REJECT
	mutex_unlock(&h.lock);
}

static void pcie(enum link_fault scenario)
{
	assert(h.phosh_pcie_ready && LINK("restart") == -EINVAL && LINK("stop") == -EINVAL);
	issue = scenario;
	domain = issue == BUSY_DOMAIN;
	pmu_error = issue == BAD_READ ? -EIO : 0;
	h.master_attempted = issue == BUSY_CLIENT;
	if (issue == BUSY_PMU)
		pmu |= BIT(10);
	if (issue < TRAIN_FAIL) {
		assert(LINK("start") == -EBUSY && !trained && !starts && !stops);
		domain = h.master_attempted = false;
		pmu_error = 0;
		pmu = SHIBA_PHY_ISOLATED;
	} else if (issue == TRAIN_FAIL) {
		assert(LINK("start") == -ETIMEDOUT && trained == 1 && !stops);
	} else {
		int expected = issue == STOP_FAIL ? -EBUSY : issue == CLEAN ? 4 : -EIO;

		assert(LINK("start") == 5 && trained == 1 && !stops);
		assert(!h.phosh_pcie_ready && h.online && !h.lock.held);
		reject_others(SHIBA_PHOSH_IDLE_CYCLES);
		/* wlan-client.py exercises the real claim and DMA drain. Here
		 * either missing Wi-Fi activity or unexpected activity in the
		 * PCIe-only control must make the stop command fail.
		 */
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
		h.client = (void *)&dev;
		h.client_driver = (void *)&dev;
		h.master_attempted = issue != WRONG_MASTER;
		h.msi.event = issue != WRONG_EVENT;
#else
		h.master_attempted = issue == WRONG_MASTER;
		h.msi.event = issue == WRONG_EVENT;
#endif
		assert(LINK("stop") == expected && stops == 1 && stopped == (issue == CLEAN));
		if (issue == CLEAN) {
			assert(LINK("stop") == -EINVAL);
			stopped_checks();
		}
	}
	assert(!h.phosh_pcie_ready && !h.lock.held);
	reject_others(SHIBA_PHOSH_IDLE_CYCLES);
	h = (struct shiba_host){};
	reject_others(SHIBA_PHOSH_IDLE_CYCLES);
}

static void trial_links(void)
{
	/* Each injected fault consumes the one start earned by this thaw. */
	for (int i = BUSY_DOMAIN; i <= CLEAN; i++) {
		pid_t child = fork();
		int status;

		assert(child >= 0);
		if (!child) {
			pcie(i);
			_exit(0);
		}
		assert(waitpid(child, &status, 0) == child && WIFEXITED(status) &&
		       !WEXITSTATUS(status));
	}
}
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST)
/* The client suite models actual IRQ and DMA activity. Feed the resulting
 * release state to the real sysfs link, idle and freezer implementations.
 */
static int shiba_host_train(struct device *d, struct shiba_host *host)
{
	assert(d == &dev && host == &h && h.lock.held && !h.phosh_pcie_ready);
	assert(!rescanning && !system_transition_mutex.held && !pm_freezing && !pm_nosig_freezing);
	assert(starts < SHIBA_RAM_LINK_CYCLES && starts == (unsigned int)trained &&
	       h.ram_restarted == starts);
	assert(h.ram_stops == starts && h.ram_attempts == starts && h.ram_passes == starts);
	assert(!h.master_attempted && !h.draining && !h.radio_drained && !h.radio_irq);
	assert(!shiba_client_released && !h.link.attempted && !h.online);
	assert(h.link.regs.retained == (trained ? BIT(10) : 0));
	trained++;
	h.link.attempted = true;
	if (issue == TRAIN_FAIL) {
		h.ram_failed = true;
		return -ETIMEDOUT;
	}
	h.online = true;
	h.msi = (struct shiba_wlan_msi){ .armed = true };
	h.msi.pci.pp.irq_domain = &dev;
	return 0;
}

static int shiba_host_stop(struct shiba_host *host)
{
	assert(host == &h && h.lock.held && h.online && ++stops == (unsigned int)trained);
	if (issue == STOP_FAIL)
		return -EIO;
	h.online = false;
	h.client = NULL;
	h.client_driver = NULL;
	h.msi.pci.pp.irq_domain = NULL;
	h.link.regs.retained = BIT(10);
	pmu = SHIBA_PHY_ISOLATED | BIT(10);
	/* Removal itself can release the client. That is too late to pass. */
	shiba_client_released = true;
	return 0;
}

static void resume_link(enum link_fault scenario, bool restart)
{
	unsigned int before = stopped;
	char buf[16];
	int ret;

	assert(restart == !!before);
	issue = scenario;
	if (restart) {
		assert(h.phosh_pcie_ready && LINK("start") == -EALREADY);
		/* Check isolation and fresh delivery proof again at restart. */
		domain = true;
		assert(LINK("restart") == -EBUSY && h.phosh_pcie_ready);
		domain = false;
		h.radio_irq = false;
		assert(LINK("restart") == -EBUSY && h.phosh_pcie_ready);
		h.radio_irq = true;
		ret = LINK("restart");
	} else {
		assert(LINK("restart") == -EBUSY && !trained);
		reject_busy();
		ret = LINK("start");
	}
	assert(!h.phosh_pcie_ready && !h.lock.held && trained == (int)before + 1);
	assert(ret == (issue == TRAIN_FAIL ? -ETIMEDOUT : restart ? 7 : 5));
	if (ret > 0) {
		assert(dev_attr_ram_idle.show(&dev, NULL, buf) == -EIO);
		reject_others(SHIBA_PHOSH_IDLE_CYCLES);
		h.client = (void *)&dev;
		h.client_driver = (void *)&dev;
		h.ram_attempts++;
		h.master_attempted = h.msi.event = true;
		h.radio_irq = issue != NO_IRQ;
		h.draining = true;
		h.radio_drained = issue != NO_DRAIN;
		h.msi.armed = false;
		h.ram_passes++;
		shiba_client_released = issue != LATE_RELEASE;
		radio_blocked();
		assert(LINK("stop") == (issue == CLEAN ? 4 : issue == STOP_FAIL ? -EIO : -EBUSY));
	}
	assert(!h.lock.held && stopped == h.ram_stops && h.ram_failed == (issue != CLEAN));
	if (issue == CLEAN) {
		char expected[16];
		int len = snprintf(expected, sizeof(expected), "%u\n", stopped);

		assert(stopped == before + 1 && dev_attr_ram_idle.show(&dev, NULL, buf) == len);
		assert(!strcmp(buf, expected));
		assert(LINK("stop") == -EINVAL);
	} else {
		assert(dev_attr_ram_idle.show(&dev, NULL, buf) == -EIO);
	}
	radio_blocked();
	if (stopped == SHIBA_RAM_LINK_CYCLES || issue != CLEAN)
		reject_others(SHIBA_PHOSH_IDLE_CYCLES);
}

static void resume_faults(bool restart)
{
	for (int i = TRAIN_FAIL; i < CLEAN; i++) {
		pid_t child = fork();
		int status;

		assert(child >= 0);
		if (!child) {
			resume_link(i, restart);
			_exit(0);
		}
		assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status));
	}
}
#endif

static void sequence(unsigned int last, enum failure scenario, bool rebind)
{
	/* Each child starts with the driver's original boot-wide state. */
	pid_t child = fork();
	int status;

	assert(child >= 0);
	if (!child) {
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
		if (scenario == OK && !rebind)
			resume_faults(false);
		resume_link(CLEAN, false);
#ifdef TEST_POWER_REQUEST
		struct shiba_host first_stop = h;
#endif
#endif
		for (step = 0; step <= last; step++) {
			checks = begins = users = threads = storage = thaws = notices = 0;
			preconditions();
			reject_others(step);
			attempt(step == last ? scenario : OK);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
			if (rebind && step == last) {
				h = (struct shiba_host){};
				break;
			}
			if (h.phosh_pcie_ready) {
				/* The prior stop cannot cover the next freeze. */
				reject_others(SHIBA_PHOSH_IDLE_CYCLES);
				if (scenario == OK && !rebind)
					resume_faults(true);
				resume_link(CLEAN, true);
			}
#else
			if (rebind)
				h = (struct shiba_host){};
#endif
		}
		/* Neither failure nor the last cycle permits another command. */
		reject_others(SHIBA_PHOSH_IDLE_CYCLES);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST
		if (scenario != OK) {
			/* The boot-wide latch must survive losing the per-host one. */
			h.freeze_attempted = false;
			reject_others(SHIBA_PHOSH_IDLE_CYCLES);
		}
#endif
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
		if (!rebind && scenario == OK)
			trial_links();
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST)
		if (!rebind && scenario == OK) {
			assert(stopped == SHIBA_RAM_LINK_CYCLES && stops == stopped);
			assert(starts + 1 == stopped && trained == (int)stopped);
		}
#endif
		h = (struct shiba_host){};
		reject_others(SHIBA_PHOSH_IDLE_CYCLES);
#ifdef TEST_POWER_REQUEST
		/* A rebound host even with a clean first stop cannot replay either command. */
		h = first_stop;
		assert(!h.freeze_attempted && h.ram_stops == 1);
		assert(FREEZE("freeze-1-power\n") == -EBUSY && FREEZE("freeze-1\n") == -EBUSY);
#endif
		_exit(0);
	}
	assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status));
}

static void ordered_trials(void)
{
	for (unsigned int last = 0; last < SHIBA_PHOSH_IDLE_CYCLES; last++)
		for (int scenario = REBOOTING; scenario < OK; scenario++)
			sequence(last, scenario, false);
	sequence(SHIBA_PHOSH_IDLE_CYCLES - 1, OK, false);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
	for (unsigned int last = 0; last < SHIBA_PHOSH_IDLE_CYCLES; last++)
		sequence(last, OK, true);
#else
	sequence(SHIBA_PHOSH_IDLE_CYCLES - 1, OK, true);
#endif
}
#endif
#endif

int main(void)
{
	unsigned int i = 0;
#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
	assert(shiba_host_attrs[i++] == &dev_attr_freezer_test.attr);
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	for (unsigned int n = 0; n < SHIBA_PHOSH_IDLE_CYCLES; n++)
		assert(snprintf(requests[n], sizeof(requests[n]), "freeze-%u\n",
				n + 1) == (n < 9 ? 9 : 10));
	ordered_trials();
#ifdef TEST_POWER_REQUEST
	power_first = true;
	ordered_trials();
	puts("Only the first callback freeze accepted Power. The request cleared on every exit.");
#endif
	puts("Ordered Phosh idle cycles passed command, failure, rebind and boot-wide limit checks.");
#ifdef CONFIG_SHIBA_PHOSH_WIFI_RESUME_TEST
	assert(shiba_host_attrs[i++] == &dev_attr_ram_idle.attr);
#ifdef CONFIG_SHIBA_PHOSH_WIFI_ENDURANCE_TEST
	assert(SHIBA_RAM_LINK_CYCLES == 31);
	puts("Thirty ordered Phosh wakes passed with one Wi-Fi restart each and 31 verified stops.");
#elif defined(CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST)
	assert(SHIBA_RAM_LINK_CYCLES == 4);
	puts("Each Phosh thaw earned one Wi-Fi restart. Four stops exhausted the radio budget.");
#else
	assert(SHIBA_RAM_LINK_CYCLES == 2);
	puts("Wi-Fi stopped before three Phosh freezes, restarted once and reported two clean stops.");
#endif
#elif defined(CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST)
	puts("Post-thaw Wi-Fi stop required master activity, drain, MSI event and released resources.");
#elif defined(CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST)
	puts("One post-thaw PCIe start passed isolation, failure and teardown checks.");
#endif
#else
	preconditions();
	for (int scenario = REBOOTING; scenario <= OK; scenario++) {
		h = (struct shiba_host){};
		attempt(scenario);
	}
	puts("Phosh freezer passed preconditions, radio exclusion, error unwind and one-shot checks.");
#endif
#else
	assert(LINK("start") == 5 && trained == 1 && !h.lock.held);
	puts("Regular host retained link startup without exposing the Phosh freezer.");
#endif
	assert(shiba_host_attrs[i++] == &dev_attr_link.attr);
	assert(shiba_host_attrs[i++] == &dev_attr_chip_id.attr);
	assert(!shiba_host_attrs[i]);
	return 0;
}

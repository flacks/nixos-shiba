// SPDX-License-Identifier: GPL-2.0-only
/* Host model of the two sysfs controls sharing the Shiba PCI host. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

#define CONFIG_SHIBA_WLAN_CLIENT 1
#define CONFIG_SHIBA_WLAN_MSI 1
#define CONFIG_PCIEASPM 1
#define IS_ENABLED(x) (x)
#define READ_ONCE(x) (x)
#define atomic_t int
#define ATOMIC_INIT(x) (x)
#define atomic_xchg(p, v) __atomic_exchange_n(p, v, __ATOMIC_SEQ_CST)
#define pcie_aspm_support_enabled() false
#define of_machine_is_compatible(s) (!strcmp(s, "google,ZUMA SHIBA"))
#define dev_get_drvdata(d) ((d)->drvdata)
#define to_platform_device(d) (d)
#define dev_err(...) ((void)0)
#define sysfs_streq(a, b) (!strcmp(a, b))
#define DEVICE_ATTR_WO(name) struct device_attribute dev_attr_##name = { .store = name##_store }
#define DEVICE_ATTR_ADMIN_RO(name) struct device_attribute dev_attr_##name
#define ATTRIBUTE_GROUPS(name)

typedef uint32_t u32;
struct device { void *drvdata, *of_node; };
struct attribute { int unused; };
struct device_attribute {
	struct attribute attr;
	ssize_t (*store)(struct device *, struct device_attribute *, const char *, size_t);
};
struct mutex { bool held; };
struct notifier_block { int unused; };
struct shiba_route { int unused; };
struct shiba_wlan_link { bool attempted; void *port, *ufs; };
struct shiba_wlan_msi { struct { struct { void *irq_domain; } pp; } pci; };

static void mutex_lock(struct mutex *m)
{
	assert(!m->held);
	m->held = true;
}

static void mutex_unlock(struct mutex *m)
{
	assert(m->held);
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
#define shiba_host_train(dev, host) (++trained, 0)
#define shiba_host_stop(host) (-EIO)
#include "host.h"

static struct shiba_host h;
static struct device dev = { .drvdata = &h, .of_node = &h };
#define LINK(s) dev_attr_link.store(&dev, &dev_attr_link, s, sizeof(s) - 1)

#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
static bool admin = true, domain, pm_freezing, pm_nosig_freezing;
static unsigned int freeze_timeout_msecs = 2000;
static enum { SYSTEM_RUNNING, SYSTEM_RESTART } system_state;
static struct mutex system_transition_mutex;
static u32 pmu = SHIBA_PHY_ISOLATED;
static int pmu_error;
static unsigned int checks, begins, users, threads, storage, thaws, notices;
static enum failure {
	REBOOTING, USERS_BUSY, THREADS_BUSY, BAD_TIMEOUT, USERS_FAIL,
	THREADS_FAIL, STORAGE_FAIL, PMU_ERROR, PMU_CHANGED, DOMAIN_ADDED, HOST_STARTED, OK,
} fault;

#define CAP_SYS_ADMIN 21
#define capable(cap) ((cap) == CAP_SYS_ADMIN && admin)
#define mutex_trylock(m) (!(m)->held && acquire(m))
#define DOMAIN_BUS_PCI_MSI 1
static bool irq_find_matching_host(void *node, int type)
{
	assert(node == dev.of_node && type == DOMAIN_BUS_PCI_MSI);
	assert(system_transition_mutex.held && h.lock.held);
	return domain;
}

static int shiba_wlan_check(struct device *d, u32 *word)
{
	assert(d == &dev && system_transition_mutex.held && h.lock.held);
	assert(!pm_freezing || fault == USERS_BUSY);
	assert(!pm_nosig_freezing || fault == THREADS_BUSY);
	checks++;
	*word = pmu;
	return pmu_error;
}

static void dev_info(struct device *d, const char *msg)
{
	assert(d == &dev && system_transition_mutex.held && h.freeze_attempted);
	if (!strcmp(msg, "phosh freezer begin host idle\n")) {
		assert(!h.lock.held && !begins++ && checks == 1);
	} else {
		assert(!strcmp(msg, "phosh freezer thawed host idle\n"));
		assert(h.lock.held && !notices++ && checks == 2 && thaws == 1);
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

static void thaw_processes(void)
{
	check_freezing();
	assert(pm_freezing && pm_nosig_freezing == (fault != THREADS_FAIL) && !thaws++);
	pm_freezing = pm_nosig_freezing = false;
	/* Change the hardware while the host mutex is dropped. */
	pmu_error = fault == PMU_ERROR ? -EAGAIN : 0;
	if (fault == PMU_CHANGED)
		pmu |= 1U << 10;
	domain = fault == DOMAIN_ADDED;
	h.link.attempted = fault == HOST_STARTED;
}
#endif

#include "freezer.h"

#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
#define FREEZE(s) dev_attr_freezer_test.store(&dev, &dev_attr_freezer_test, s, sizeof(s) - 1)

static void radio_blocked(void)
{
	assert(LINK("start") == -EOPNOTSUPP && LINK("restart") == -EINVAL);
	assert(!h.lock.held && !trained);
}

static void check_freezing(void)
{
	assert(begins == 1 && h.freeze_attempted && !h.lock.held);
	assert(system_transition_mutex.held && FREEZE("freeze\n") == -EBUSY);
	radio_blocked();
	assert(system_transition_mutex.held);
}

static void reject_busy(void)
{
	assert(FREEZE("freeze\n") == -EBUSY);
	assert(!h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
	assert(!begins && !users && !thaws);
}

static void preconditions(void)
{
	admin = false;
	assert(FREEZE("freeze\n") == -EPERM);
	admin = true;
	assert(FREEZE("freeze") == -EINVAL);
	assert(FREEZE("freeze\0") == -EINVAL);
	assert(FREEZE("freeze\n\n") == -EINVAL);
	mutex_lock(&system_transition_mutex);
	assert(FREEZE("freeze\n") == -EBUSY);
	mutex_unlock(&system_transition_mutex);
	assert(!checks);

#define BUSY(member, value) do { member = value; reject_busy(); member = 0; } while (0)
	BUSY(h.closing, true);
	BUSY(h.online, true);
	BUSY(h.msi.pci.pp.irq_domain, &dev);
	BUSY(h.link.attempted, true);
	BUSY(h.link.port, &dev);
	BUSY(h.link.ufs, &dev);
	BUSY(h.root, (void *)&dev);
	BUSY(h.child, (void *)&dev);
	BUSY(h.client, (void *)&dev);
	BUSY(h.master_attempted, true);
	BUSY(h.fault, true);
	BUSY(h.quarantined, true);
	BUSY(domain, true);
	BUSY(pmu_error, -EIO);
#undef BUSY
	pmu |= 1U << 10;
	reject_busy();
	pmu = SHIBA_PHY_ISOLATED;
}

static void attempt(enum failure scenario)
{
	h = (struct shiba_host){};
	checks = begins = users = threads = storage = thaws = notices = 0;
	fault = scenario;
	system_state = fault == REBOOTING ? SYSTEM_RESTART : SYSTEM_RUNNING;
	pm_freezing = fault == USERS_BUSY;
	pm_nosig_freezing = fault == THREADS_BUSY;
	freeze_timeout_msecs = fault == BAD_TIMEOUT ? 20000 : 2000;
	radio_blocked();
	int expected = fault == OK ? 7 : fault >= PMU_ERROR ? -EIO :
		fault == USERS_FAIL ? -EAGAIN : fault == THREADS_FAIL ? -ETIMEDOUT : -EBUSY;
	assert(FREEZE("freeze\n") == expected);
	assert(h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
	assert(pm_freezing == (fault == USERS_BUSY) && pm_nosig_freezing == (fault == THREADS_BUSY));
	assert(users == (fault >= USERS_FAIL) && threads == (fault >= THREADS_FAIL));
	assert(storage == (fault >= STORAGE_FAIL) && thaws == threads);
	assert(begins == 1 && notices == (fault == OK));

	/* Restoring the environment must never rearm a consumed attempt. */
	unsigned int before = checks;
	system_state = SYSTEM_RUNNING;
	pm_freezing = pm_nosig_freezing = domain = h.link.attempted = false;
	freeze_timeout_msecs = 2000;
	pmu_error = 0;
	pmu = SHIBA_PHY_ISOLATED;
	fault = OK;
	assert(FREEZE("freeze\n") == -EBUSY && checks == before);
	assert(h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
	radio_blocked();
}
#endif

int main(void)
{
	unsigned int i = 0;
#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
	assert(shiba_host_attrs[i++] == &dev_attr_freezer_test.attr);
	preconditions();
	for (int scenario = REBOOTING; scenario <= OK; scenario++)
		attempt(scenario);
	puts("Phosh freezer passed preconditions, radio exclusion, error unwind and one-shot checks.");
#else
	assert(LINK("start") == 5 && trained == 1 && !h.lock.held);
	puts("Regular host retained link startup without exposing the Phosh freezer.");
#endif
	assert(shiba_host_attrs[i++] == &dev_attr_link.attr);
	assert(shiba_host_attrs[i++] == &dev_attr_chip_id.attr);
	assert(!shiba_host_attrs[i]);
	return 0;
}

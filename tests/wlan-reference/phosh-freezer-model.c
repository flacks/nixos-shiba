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
#define IS_ENABLED(x) (x)
#define READ_ONCE(x) (x)
#define BIT(n) (1U << (n))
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
struct shiba_wlan_link {
	bool attempted, stop_error;
	void *port, *ufs;
	struct { u32 retained; bool uncertain; } regs;
};
struct shiba_wlan_msi {
	struct { struct { void *irq_domain; } pp; } pci;
	bool armed, event;
};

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
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
static void *shiba_live_io;
static struct { void *owner, *bus; } shiba_root, shiba_ep;
static struct { unsigned int depth; } shiba_config;
static struct { void *parent, *child; } shiba_aperture;
static unsigned int starts, stops, stopped;
enum link_fault {
	BUSY_DOMAIN, BUSY_PMU, BUSY_CLIENT, BAD_READ, TRAIN_FAIL, STOP_FAIL,
	LEFT_DOMAIN, WRONG_MASTER, WRONG_EVENT, WRONG_PMU,
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
	NO_DRAIN,
#endif
	CLEAN,
};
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
static struct mutex system_transition_mutex;
static u32 pmu = SHIBA_PHY_ISOLATED;
static int pmu_error;
static unsigned int checks, begins, users, threads, storage, thaws, notices;
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
static const char requests[][10] = { "freeze-1\n", "freeze-2\n", "freeze-3\n" };
static unsigned int step, markers;
#define REQUEST requests[step]
#define ANOTHER (step < 2)
#else
#define REQUEST "freeze\n"
#define ANOTHER false
#endif
static enum failure {
	REBOOTING, USERS_BUSY, THREADS_BUSY, BAD_TIMEOUT, USERS_FAIL,
	THREADS_FAIL, STORAGE_FAIL, PMU_ERROR, PMU_CHANGED, DOMAIN_ADDED, HOST_STARTED, OK,
} fault;

#define CAP_SYS_ADMIN 21
#define capable(cap) ((cap) == CAP_SYS_ADMIN && admin)
#define mutex_trylock(m) (!(m)->held && acquire(m))
static bool access_locked(void)
{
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
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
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
	int before = trained;

	assert(LINK("start") == -EOPNOTSUPP && LINK("restart") == -EINVAL);
	assert(!h.lock.held && trained == before);
}

static void check_freezing(void)
{
	assert(begins == 1 && h.freeze_attempted && !h.lock.held);
	assert(system_transition_mutex.held && FREEZE(REQUEST) == -EBUSY);
	radio_blocked();
	assert(system_transition_mutex.held);
}

static void reject_busy(void)
{
	assert(FREEZE(REQUEST) == -EBUSY);
	assert(!h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
	assert(!begins && !users && !thaws);
}

static void preconditions(void)
{
	admin = false;
	assert(FREEZE(REQUEST) == -EPERM);
	admin = true;
	assert(FREEZE("freeze") == -EINVAL);
	assert(FREEZE("freeze\0") == -EINVAL);
	assert(FREEZE("freeze\n\n") == -EINVAL);
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	assert(FREEZE("freeze\n") == -EINVAL);
	assert(FREEZE("freeze-0\n") == -EINVAL);
	assert(FREEZE("freeze-4\n") == -EINVAL);
	assert(FREEZE("freeze-1") == -EINVAL);
	assert(FREEZE("freeze-1\0") == -EINVAL);
	assert(FREEZE("freeze-1\n\n") == -EINVAL);
	assert(FREEZE("freeze-01\n") == -EINVAL);
	assert(FREEZE("freeze+1\n") == -EINVAL);
	assert(FREEZE("free\0e-1\n") == -EINVAL);
#else
	assert(FREEZE("freeze-1\n") == -EINVAL);
#endif
	mutex_lock(&system_transition_mutex);
	assert(FREEZE(REQUEST) == -EBUSY);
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
	checks = begins = users = threads = storage = thaws = notices = 0;
	fault = scenario;
	system_state = fault == REBOOTING ? SYSTEM_RESTART : SYSTEM_RUNNING;
	pm_freezing = fault == USERS_BUSY;
	pm_nosig_freezing = fault == THREADS_BUSY;
	freeze_timeout_msecs = fault == BAD_TIMEOUT ? 20000 : 2000;
	radio_blocked();
	int expected = fault == OK ? (int)strlen(REQUEST) : fault >= PMU_ERROR ? -EIO :
		fault == USERS_FAIL ? -EAGAIN : fault == THREADS_FAIL ? -ETIMEDOUT : -EBUSY;
	assert(FREEZE(REQUEST) == expected);
	assert(h.freeze_attempted == !(fault == OK && ANOTHER));
	assert(!h.lock.held && !system_transition_mutex.held);
	assert(pm_freezing == (fault == USERS_BUSY) && pm_nosig_freezing == (fault == THREADS_BUSY));
	assert(users == (fault >= USERS_FAIL) && threads == (fault >= THREADS_FAIL));
	assert(storage == (fault >= STORAGE_FAIL) && thaws == threads);
	assert(begins == 1 && notices == (fault == OK));

	/* Restoring the environment must never rearm a consumed attempt. */
	system_state = SYSTEM_RUNNING;
	pm_freezing = pm_nosig_freezing = domain = h.link.attempted = false;
	freeze_timeout_msecs = 2000;
	pmu_error = 0;
	pmu = SHIBA_PHY_ISOLATED;
	fault = OK;
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	assert(markers == 1);
	markers = 0;
#else
	unsigned int before = checks;
	assert(FREEZE(REQUEST) == -EBUSY && checks == before);
	assert(h.freeze_attempted && !h.lock.held && !system_transition_mutex.held);
#endif
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
	assert(h.phosh_pcie_ready == (scenario == OK && !ANOTHER));
	if (h.phosh_pcie_ready)
		return;
#endif
	radio_blocked();
}

#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
static void reject_others(unsigned int allowed)
{
	for (unsigned int i = 0; i < 3; i++) {
		if (i != allowed)
			assert(FREEZE(requests[i]) == -EBUSY);
	}
	assert(!markers && !h.lock.held && !system_transition_mutex.held);
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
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
		reject_others(3);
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
	reject_others(3);
	h = (struct shiba_host){};
	reject_others(3);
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
#endif

static void sequence(unsigned int last, enum failure scenario, bool rebind)
{
	/* Each child starts with the driver's original boot-wide state. */
	pid_t child = fork();
	int status;

	assert(child >= 0);
	if (!child) {
		for (step = 0; step <= last; step++) {
			checks = begins = users = threads = storage = thaws = notices = 0;
			preconditions();
			reject_others(step);
			attempt(step == last ? scenario : OK);
			if (rebind)
				h = (struct shiba_host){};
		}
		/* Neither failure nor cycle 3 permits a fourth command. */
		reject_others(3);
#ifdef CONFIG_SHIBA_PHOSH_THAW_PCIE_TEST
		if (!rebind && scenario == OK)
			trial_links();
#endif
		h = (struct shiba_host){};
		reject_others(3);
		_exit(0);
	}
	assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status));
}
#endif
#endif

int main(void)
{
	unsigned int i = 0;
#ifdef CONFIG_SHIBA_PHOSH_FREEZER_TEST
	assert(shiba_host_attrs[i++] == &dev_attr_freezer_test.attr);
#ifdef CONFIG_SHIBA_PHOSH_IDLE_CYCLES_TEST
	for (unsigned int last = 0; last < 3; last++)
		for (int scenario = REBOOTING; scenario < OK; scenario++)
			sequence(last, scenario, false);
	sequence(2, OK, false);
	sequence(2, OK, true);
	puts("Ordered Phosh idle cycles passed command, failure, rebind and boot-wide limit checks.");
#ifdef CONFIG_SHIBA_PHOSH_THAW_WIFI_TEST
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

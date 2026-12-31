// SPDX-License-Identifier: GPL-2.0-only
/* Model the alert IRQ, TCPM worker and retained gadget on one test boot. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define CONFIG_SHIBA_PHOSH_DEVPM_TEST 1
#define CONFIG_SHIBA_PHOSH_NOIRQ_TEST 1
#define CONFIG_SHIBA_PHOSH_WIFI_CYCLES_TEST 1
#define BIT(n) (1U << (n))
#include "registers.h"

enum { ATTACH_ARMED, ATTACH_MANAGING, ATTACH_ERROR };
enum { SNK_UNATTACHED, SNK_READY, TYPEC_PORT_SNK, TYPEC_SINK, TYPEC_DEVICE,
       TYPEC_CC_OPEN, INVALID_STATE, PD_MSG_NONE };
enum { USB_DR_MODE_PERIPHERAL, DWC3_GCTL_PRTCAP_DEVICE, USB_ROLE_NONE, USB_ROLE_DEVICE,
       USB_STATE_NOTATTACHED, USB_STATE_CONFIGURED, USB_SPEED_HIGH, USB_SPEED_UNKNOWN, SHIBA_DPM_USB };
struct device { void *data; const char *of_node; bool active; };
struct tcpm_port {
	bool lock, pd_event_lock, registered, attached, connected, partner;
	bool vbus_present, vbus_source, vbus_charge, pd_supported, pd_capable;
	bool explicit_contract, swap_pending, state_machine_running, vdm_sm_running;
	bool state_machine_timer, vdm_state_machine_timer, enable_frs_timer, vdm_discovery_timer;
	int pd_events, state, port_type, pwr_role, data_role, cc1, cc2;
	int vbus_status, delayed_state, queued_message, wq;
};
struct shiba_attach {
	bool lock, stopping, irq_enabled, irq_faulted, have_sample;
	unsigned int irq_calls, io_errors, cc_events, power_events;
	int phase, irq, cc, power;
	struct tcpm_port *tcpci;
};
struct gadget { bool connected; int state, speed; };
struct events { unsigned int flags, count; };
struct dwc3 {
	bool lock, connect_mutex, connected, softconnect, pullups_connected;
	bool pending_events, gadget_connect_failed, gadget_driver;
	int dr_mode, current_dr_role, *role_sw;
	struct gadget *gadget;
	struct events *ev_buf;
};

static struct tcpm_port port = {
	.wq = 7, .registered = true, .state = SNK_UNATTACHED, .port_type = TYPEC_PORT_SNK,
	.pwr_role = TYPEC_SINK, .data_role = TYPEC_DEVICE, .cc1 = TYPEC_CC_OPEN,
	.cc2 = TYPEC_CC_OPEN, .delayed_state = INVALID_STATE, .queued_message = PD_MSG_NONE,
};
static struct shiba_attach chip = { .irq_enabled = true, .irq = 18, .phase = ATTACH_ARMED };
static struct device alert = { .data = &chip };
static struct { int driver; } shiba_tcpm_driver;
static int role = USB_ROLE_DEVICE;
static struct gadget gadget = {
	.connected = true, .state = USB_STATE_CONFIGURED, .speed = USB_SPEED_HIGH,
};
static struct events events;
static struct dwc3 dwc = {
	.dr_mode = USB_DR_MODE_PERIPHERAL, .current_dr_role = DWC3_GCTL_PRTCAP_DEVICE,
	.gadget = &gadget, .gadget_driver = true, .ev_buf = &events, .role_sw = &role,
	.connected = true, .softconnect = true, .pullups_connected = true,
};
static struct device usb = {
	.data = &dwc, .of_node = "/shiba-usb-handoff/usb@11210000", .active = true,
};
static bool present, referenced, paused;
static int disables, enables, marks[2], mark_error;
#ifdef CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST
static enum { START, CLIENT_LOCK, DRAIN, POLICY_LOCK } step;
#endif

static void unlocked(void)
{
	assert(!chip.lock && !port.lock && !port.pd_event_lock && !dwc.lock && !dwc.connect_mutex);
}

static struct device *driver_find_next_device(int *driver, struct device *prev)
{
	assert(driver == &shiba_tcpm_driver.driver && !prev && !referenced && !paused);
	referenced = present;
	return present ? &alert : NULL;
}

static void put_device(struct device *dev)
{
	unlocked();
	assert(dev == &alert && referenced && !paused);
	referenced = false;
}

static void disable_irq(int irq)
{
	unlocked();
	assert(irq == 18 && referenced && !paused);
	paused = true;
	disables++;
}

static void enable_irq(int irq)
{
	unlocked();
	assert(irq == 18 && referenced && paused);
	paused = false;
	enables++;
}

static void mutex_lock(bool *lock)
{
	unlocked();
	assert(referenced && paused && (lock == &chip.lock || lock == &port.lock));
#ifdef CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST
	assert(step == (lock == &chip.lock ? START : DRAIN));
	step = lock == &chip.lock ? CLIENT_LOCK : POLICY_LOCK;
#endif
	*lock = true;
}

static void mutex_unlock(bool *lock)
{
	assert(*lock && !port.pd_event_lock && !dwc.lock);
	*lock = false;
}

#define dev_get_drvdata(d) ((d)->data)
#define of_machine_is_compatible(s) (!strcmp(s, "google,ZUMA SHIBA"))
#define of_device_is_compatible(n, s) ((n) && !strcmp(s, "google,shiba-dwc3-handoff"))
#define of_node_full_name(n) (n)
#define pm_runtime_active(d) ((d)->active)

static int shiba_dpm_mark(int path, bool resume)
{
	unlocked();
	assert(path == SHIBA_DPM_USB && !paused);
	marks[resume]++;
	return mark_error;
}

#ifdef CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST
static unsigned int drains, messages;
static bool timer_on_flush;
static char last[80];
static uint32_t regs[DWC3_DSTS / 4 + 1];

static void pr_info(const char *format, unsigned int value)
{
	unlocked();
	assert(snprintf(last, sizeof(last), format, value) < (int)sizeof(last));
	messages++;
}

static void kthread_flush_worker(int wq)
{
	unlocked();
	assert(paused && referenced && wq == 7 && step == CLIENT_LOCK);
	step = DRAIN;
	if (timer_on_flush)
		port.state_machine_timer = true;
	drains++;
}

static bool mutex_trylock(bool *lock)
{
	assert(lock == &dwc.connect_mutex && !dwc.lock);
	if (*lock)
		return false;
	*lock = true;
	return true;
}

static uint32_t dwc3_readl(struct dwc3 *controller, unsigned int offset)
{
	assert(controller == &dwc && dwc.connect_mutex && dwc.lock && usb.active);
	assert(offset == DWC3_DCTL || offset == DWC3_DSTS ||
	       offset == DWC3_DEVTEN || offset == DWC3_GEVNTCOUNT(0));
	return regs[offset / 4];
}

static unsigned long take_spinlock(bool *lock)
{
	assert(!*lock);
	assert((lock == &port.pd_event_lock && port.lock && paused) ||
	       (lock == &dwc.lock && dwc.connect_mutex));
	*lock = true;
	return 1;
}

#define spin_lock_irqsave(p, f) ((f) = take_spinlock(p))
#define spin_unlock_irqrestore(p, f) do { assert(*(p) && (f) == 1); *(p) = false; } while (0)
#define hrtimer_active(t) (*(t))
#define tcpci_get_tcpm_port(t) (assert((t) == &port && paused), (t))
#define IS_ERR_OR_NULL(p) (!(p))
#define usb_role_switch_get_role(sw) (*(sw))
#define pr_warn(...) ((void)0)
#endif

#include "drivers.h"

static void balanced(void)
{
	unlocked();
	assert(!paused && !referenced && disables == enables);
	assert(shiba_tcpm_quiesce(false) == -ENODEV);
}

static void unplug(void)
{
	chip.phase = ATTACH_MANAGING;
	chip.tcpci = &port;
	chip.irq_calls = 5;
	chip.cc_events = 1;
	chip.power_events = 2;
	chip.have_sample = true;
	chip.cc = TCPC_CC_STATUS_TERM;
	chip.power = TCPC_POWER_STATUS_VBUS_DET;
	role = USB_ROLE_NONE;
	dwc.connected = dwc.softconnect = dwc.pullups_connected = false;
	gadget.connected = false;
	gadget.state = USB_STATE_NOTATTACHED;
}

#ifdef CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST
static void check_tcpm(bool hold, int result)
{
	unsigned int before = messages, drained = drains;
	int old = disables;

	step = START;
	assert(shiba_tcpm_quiesce(hold) == result);
	unlocked();
	assert(disables == old + hold);
	assert(messages == before + !result);
	assert(step == POLICY_LOCK || (result && step == CLIENT_LOCK));
	if (!result) {
		assert(drains == drained + 1);
		assert(!strcmp(last, hold ? "shiba-unplugged: tcpm idle hold=1\n" :
					    "shiba-unplugged: tcpm idle hold=0\n"));
	}
	if (hold && !result) {
		assert(paused && referenced && disables == enables + 1);
		assert(shiba_tcpm_quiesce(true) == -EBUSY);
	} else {
		balanced();
	}
}

static void test_cc_power(void)
{
	int saved_cc = chip.cc, saved_power = chip.power;

	/* Exercise both boundaries for every pair of raw MAX77759 status bytes. */
	for (int cc = 0; cc <= UINT8_MAX; cc++) {
		for (int power = 0; power <= UINT8_MAX; power++) {
			chip.cc = cc;
			chip.power = power;
			if ((cc == 0x10 || cc == 0x30) && power == 0x08) {
				check_tcpm(true, 0);
				check_tcpm(false, 0);
				continue;
			}
			check_tcpm(true, -EBUSY);
			chip.cc = TCPC_CC_STATUS_TERM;
			chip.power = TCPC_POWER_STATUS_VBUS_DET;
			check_tcpm(true, 0);
			chip.cc = cc;
			chip.power = power;
			check_tcpm(false, -EBUSY);
		}
	}
	chip.cc = saved_cc;
	chip.power = saved_power;
}

static void test_tcpm(void)
{
	/* Reject a bad entry and independently detect a change on the way out. */
#define REJECT(field, bad) do { \
	__auto_type saved = (field); \
	(field) = (bad); \
	check_tcpm(true, -EBUSY); \
	(field) = saved; \
	check_tcpm(true, 0); \
	(field) = (bad); \
	check_tcpm(false, -EBUSY); \
	(field) = saved; \
} while (0)
	REJECT(chip.phase, ATTACH_ARMED);
	REJECT(chip.phase, ATTACH_ERROR);
	REJECT(chip.tcpci, NULL);
	REJECT(chip.stopping, true);
	REJECT(chip.irq_enabled, false);
	REJECT(chip.irq_faulted, true);
	REJECT(chip.io_errors, 1);
	REJECT(chip.have_sample, false);
	REJECT(chip.cc_events, 0);
	REJECT(chip.power_events, 0);
	REJECT(chip.cc_events, chip.irq_calls + 1);
	REJECT(chip.power_events, chip.irq_calls + 1);
	REJECT(chip.irq_calls, 0);
	REJECT(chip.irq_calls, chip.irq_calls + 1);
	REJECT(port.registered, false);
	REJECT(port.state, SNK_READY);
	REJECT(port.attached, true);
	REJECT(port.connected, true);
	REJECT(port.partner, true);
	REJECT(port.port_type, -1);
	REJECT(port.pwr_role, -1);
	REJECT(port.data_role, -1);
	REJECT(port.cc1, -1);
	REJECT(port.cc2, -1);
	REJECT(port.vbus_status, -EIO);
	REJECT(port.vbus_status, 1);
	REJECT(port.vbus_present, true);
	REJECT(port.vbus_source, true);
	REJECT(port.vbus_charge, true);
	REJECT(port.pd_events, 1);
	REJECT(port.pd_supported, true);
	REJECT(port.pd_capable, true);
	REJECT(port.explicit_contract, true);
	REJECT(port.swap_pending, true);
	REJECT(port.state_machine_running, true);
	REJECT(port.vdm_sm_running, true);
	REJECT(port.delayed_state, SNK_READY);
	REJECT(port.queued_message, -1);
	REJECT(port.state_machine_timer, true);
	REJECT(port.vdm_state_machine_timer, true);
	REJECT(port.enable_frs_timer, true);
	REJECT(port.vdm_discovery_timer, true);
#undef REJECT
	timer_on_flush = true;
	check_tcpm(true, -EBUSY);
	assert(port.state_machine_timer);
}

static void check_usb(bool resume, int result)
{
	unsigned int before = messages;
	int marked = marks[resume];

	assert(dwc3_shiba_retain(&usb, resume) == result);
	assert(marks[resume] == marked + (result != -EBUSY));
	assert(messages == before + !result);
	if (!result)
		assert(!strcmp(last, resume ? "shiba-unplugged: dwc3 retained resume=1\n" :
					      "shiba-unplugged: dwc3 retained resume=0\n"));
}

static void test_usb(void)
{
#define REJECT(field, bad) do { \
	__auto_type saved = (field); \
	(field) = (bad); \
	check_usb(false, -EBUSY); \
	check_usb(true, -EBUSY); \
	assert((field) == (bad)); \
	(field) = saved; \
	unlocked(); \
} while (0)
	REJECT(usb.active, false);
	REJECT(dwc.dr_mode, -1);
	REJECT(dwc.current_dr_role, -1);
	REJECT(dwc.gadget, NULL);
	REJECT(dwc.role_sw, NULL);
	REJECT(role, USB_ROLE_DEVICE);
	REJECT(dwc.connect_mutex, true);
	REJECT(dwc.gadget_driver, false);
	REJECT(dwc.gadget_connect_failed, true);
	REJECT(dwc.connected, true);
	REJECT(dwc.softconnect, true);
	REJECT(dwc.pullups_connected, true);
	REJECT(gadget.connected, true);
	REJECT(gadget.state, USB_STATE_CONFIGURED);
	REJECT(regs[DWC3_DCTL / 4], DWC3_DCTL_RUN_STOP);
	REJECT(regs[DWC3_DSTS / 4], 0);
	REJECT(regs[DWC3_DEVTEN / 4], 1);
	REJECT(regs[DWC3_GEVNTCOUNT(0) / 4], 4);
	REJECT(dwc.ev_buf, NULL);
	REJECT(dwc.pending_events, true);
	REJECT(events.count, 4);
	REJECT(events.flags, DWC3_EVENT_PENDING);
#undef REJECT
	mark_error = -EIO;
	check_usb(false, -EIO);
}
#endif

int main(void)
{
	assert(shiba_tcpm_quiesce(true) == -ENODEV);
	balanced();
	present = true;
#ifdef CONFIG_SHIBA_PHOSH_WIFI_UNPLUGGED_TEST
	check_usb(false, -EBUSY);
	check_tcpm(true, -EBUSY);
	assert(!drains);
	unplug();
	chip.cc |= TCPC_CC_STATUS_TOGGLING;
	regs[DWC3_DSTS / 4] = DWC3_DSTS_DEVCTRLHLT;
	for (int i = 0; i < 3; i++) {
		/* An IRQ can clear the cached speed after a soft disconnect. */
		gadget.speed = i ? USB_SPEED_UNKNOWN : USB_SPEED_HIGH;
		check_usb(false, 0);
		check_tcpm(true, 0);
		check_tcpm(false, 0);
		check_usb(true, 0);
	}
	assert(marks[0] == 3 && marks[1] == 3 && drains == 6 && messages == 12);
	test_usb();
	test_cc_power();
	test_tcpm();
#else
	assert(!dwc3_shiba_retain(&usb, false));
	assert(!shiba_tcpm_quiesce(true));
	assert(!shiba_tcpm_quiesce(false));
	assert(!dwc3_shiba_retain(&usb, true));
	unplug();
	assert(dwc3_shiba_retain(&usb, false) == -EBUSY);
	assert(shiba_tcpm_quiesce(true) == -EBUSY);
	assert(marks[0] == 1 && marks[1] == 1);
#endif
	balanced();
	return 0;
}

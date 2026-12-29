// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

enum { USB_SPEED_UNKNOWN, USB_SPEED_HIGH, USB_DR_MODE_PERIPHERAL, DWC3_GCTL_PRTCAP_DEVICE };
enum { USB_STATE_NOTATTACHED, USB_STATE_ADDRESS, USB_STATE_CONFIGURED };
struct device { const char *of_node; bool active; };
struct gadget { unsigned int speed, max_speed, state; };
struct usb_gadget_driver {
	const char *function;
	struct { const char *name; } driver;
};
struct dwc3 {
	struct device *dev;
	struct gadget *gadget;
	struct usb_gadget_driver *gadget_driver;
	void *usb2_generic_phy[1];
	unsigned int current_dr_role, dr_mode, num_usb2_ports, shiba_cycles;
	bool connected, pullups_connected, softconnect, shiba_suspended;
};

static bool owner = true, shiba = true;
static unsigned int enters, exits, markers;
static int failure;
#define __maybe_unused __attribute__((unused))
#define of_machine_is_compatible(name) (shiba && !strcmp(name, "google,ZUMA SHIBA"))
#define of_node_full_name(node) (node)
#define pm_runtime_active(dev) ((dev)->active)
#define shiba_ram_s2idle_active() owner
#ifdef CONFIG_SHIBA_RAM_USB_LOOPBACK
#define PREFIX "shiba-ram-usb: loopback "
#define BOUND_GADGET
#elif defined(CONFIG_SHIBA_RAM_USB_RNDIS)
#define PREFIX "shiba-ram-usb: rndis "
#define BOUND_GADGET
#else
#define PREFIX "shiba-ram-usb: "
#endif
static void pr_info(const char *fmt, unsigned int cycle)
{
	assert(!strcmp(fmt, markers % 2 ? PREFIX "resume cycle=%u\n" : PREFIX "suspend cycle=%u\n"));
	assert(cycle == (++markers + 1) / 2);
}

static int dwc3_pm_suspend(struct dwc3 *dwc)
{
	assert(!dwc->shiba_suspended);
	enters++;
	return failure;
}

static int dwc3_pm_resume(struct dwc3 *dwc)
{
	assert(dwc);
	exits++;
	return failure;
}

/* ACTUAL_SOURCE */

/* The original idle-only kernel used the same predicate for probe and PM. */
#ifndef SHIBA_UDC_LOG
#define dwc3_shiba_ready dwc3_shiba_idle
#endif

#define REFUSE(field, bad) do {					\
	__auto_type saved = (field);				\
	(field) = (bad);						\
	assert(dwc3_shiba_suspend(&d) == -EBUSY);			\
	(field) = saved;						\
} while (0)

#define BAD_RESUME(field, bad) do {				\
	__auto_type saved = (field);				\
	unsigned int before = exits;				\
	(field) = (bad);					\
	assert(dwc3_shiba_resume(&d) == -EIO);			\
	assert(d.shiba_suspended && exits == before + 1 && markers == 10); \
	(field) = saved;					\
} while (0)

int main(void)
{
	struct device dev = { "/shiba-usb-handoff/usb@11210000", true };
	struct gadget gadget = { USB_SPEED_UNKNOWN, USB_SPEED_HIGH, USB_STATE_NOTATTACHED };
	struct usb_gadget_driver zero = { "zero", { "zero" } };
#ifdef CONFIG_SHIBA_RAM_USB_RNDIS
	struct usb_gadget_driver g1 = { "g1", { "configfs-gadget.g1" } };
#endif
	struct dwc3 d = {
		.dev = &dev, .gadget = &gadget, .usb2_generic_phy = { &dev },
		.num_usb2_ports = 1, .current_dr_role = DWC3_GCTL_PRTCAP_DEVICE,
		.dr_mode = USB_DR_MODE_PERIPHERAL,
	};

	assert(dwc3_shiba_ready(&d));
#ifdef BOUND_GADGET
	assert(dwc3_shiba_suspend(&d) == -EBUSY);
#endif
	d.connected = true;
	assert(!dwc3_shiba_ready(&d));
	d.connected = false;
	d.gadget_driver = &zero;
#ifdef CONFIG_SHIBA_RAM_USB_LOOPBACK
	/* Probe can precede host enumeration, but suspend cannot. */
	assert(dwc3_shiba_ready(&d));
	assert(dwc3_shiba_suspend(&d) == -EBUSY);
	dev.active = false;
	assert(!dwc3_shiba_ready(&d));
	dev.active = true;
	zero.function = NULL;
	assert(!dwc3_shiba_ready(&d));
	zero.function = "other";
	assert(!dwc3_shiba_ready(&d));
	zero.function = "zero";
#elif defined(CONFIG_SHIBA_RAM_USB_RNDIS)
	/* Only PID 1 can create g1, after the unbound DWC3 probe. */
	assert(!dwc3_shiba_ready(&d));
	d.gadget_driver = &g1;
	assert(!dwc3_shiba_ready(&d));
	assert(dwc3_shiba_suspend(&d) == -EBUSY);
#else
	assert(!dwc3_shiba_ready(&d));
	d.gadget_driver = NULL;
	REFUSE(d.gadget_driver, &zero);
	REFUSE(d.connected, true);
	REFUSE(d.pullups_connected, true);
	REFUSE(d.softconnect, true);
	REFUSE(gadget.speed, USB_SPEED_HIGH);
#endif
#ifdef BOUND_GADGET
	d.connected = d.pullups_connected = d.softconnect = true;
	gadget.speed = USB_SPEED_HIGH;
	gadget.state = USB_STATE_CONFIGURED;
	REFUSE(d.gadget_driver, NULL);
#ifdef CONFIG_SHIBA_RAM_USB_RNDIS
	assert(!dwc3_shiba_ready(&d));
	REFUSE(d.gadget_driver, &zero);
	REFUSE(g1.function, NULL);
	REFUSE(g1.function, "g10");
	REFUSE(g1.driver.name, NULL);
	REFUSE(g1.driver.name, "configfs-gadget.g10");
#else
	assert(dwc3_shiba_ready(&d));
	REFUSE(zero.function, NULL);
	REFUSE(zero.function, "other");
#endif
	REFUSE(d.connected, false);
	REFUSE(d.pullups_connected, false);
	REFUSE(d.softconnect, false);
	REFUSE(gadget.speed, USB_SPEED_UNKNOWN);
	REFUSE(gadget.state, USB_STATE_ADDRESS);
#endif
	REFUSE(owner, false);
	REFUSE(shiba, false);
	REFUSE(dev.of_node, NULL);
	REFUSE(dev.of_node, "/usb@11210000/dwc3");
	REFUSE(dev.active, false);
	REFUSE(d.current_dr_role, 0);
	REFUSE(d.dr_mode, 0);
	REFUSE(d.num_usb2_ports, 2);
	REFUSE(d.usb2_generic_phy[0], NULL);
	REFUSE(d.gadget, NULL);
	REFUSE(gadget.max_speed, USB_SPEED_UNKNOWN);
	assert(!enters && !markers);
	failure = -ETIMEDOUT;
	assert(dwc3_shiba_suspend(&d) == failure);
	assert(!d.shiba_suspended && !d.shiba_cycles && !markers);
	failure = 0;
	for (unsigned int i = 1; i <= 5; ++i) {
		assert(!dwc3_shiba_suspend(&d));
		assert(d.shiba_suspended && d.shiba_cycles == i);
		assert(dwc3_shiba_suspend(&d) == -EBUSY);
#ifdef BOUND_GADGET
		if (i == 2) {
			/* The link is ready before the host has assigned an address. */
			d.connected = false;
			gadget.speed = USB_SPEED_UNKNOWN;
			gadget.state = USB_STATE_NOTATTACHED;
		}
#endif
		assert(!dwc3_shiba_resume(&d));
		assert(!d.shiba_suspended && markers == 2 * i);
#ifdef BOUND_GADGET
		if (i == 2) {
			assert(dwc3_shiba_suspend(&d) == -EBUSY);
			d.connected = true;
			gadget.speed = USB_SPEED_HIGH;
			gadget.state = USB_STATE_ADDRESS;
			assert(dwc3_shiba_suspend(&d) == -EBUSY);
			gadget.state = USB_STATE_CONFIGURED;
		}
#endif
	}
	assert(dwc3_shiba_suspend(&d) == -EBUSY);
	assert(enters == 6 && exits == 5);
	assert(dwc3_shiba_resume(&d) == -EIO);
	d.shiba_suspended = true;
	failure = -ETIMEDOUT;
	assert(dwc3_shiba_resume(&d) == failure);
	failure = 0;
	BAD_RESUME(d.softconnect, !d.softconnect);
	owner = false;
	assert(dwc3_shiba_resume(&d) == -EIO);
	assert(d.shiba_suspended && exits == 9 && markers == 10);
	owner = true;
	BAD_RESUME(dev.active, false);
	BAD_RESUME(d.pullups_connected, !d.pullups_connected);
#ifdef CONFIG_SHIBA_RAM_USB_LOOPBACK
	BAD_RESUME(d.gadget_driver, NULL);
	BAD_RESUME(zero.function, NULL);
	BAD_RESUME(zero.function, "other");
#elif defined(CONFIG_SHIBA_RAM_USB_RNDIS)
	BAD_RESUME(d.gadget_driver, NULL);
	BAD_RESUME(d.gadget_driver, &zero);
	BAD_RESUME(g1.function, NULL);
	BAD_RESUME(g1.function, "g2");
	BAD_RESUME(g1.driver.name, NULL);
	BAD_RESUME(g1.driver.name, "configfs-gadget.g2");
#else
	BAD_RESUME(d.connected, true);
	BAD_RESUME(d.gadget_driver, &zero);
#endif
	puts(PREFIX "controller, probe, PM ordering and callback errors passed");
}

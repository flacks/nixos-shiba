// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

enum { USB_SPEED_UNKNOWN, USB_SPEED_HIGH, USB_DR_MODE_PERIPHERAL, DWC3_GCTL_PRTCAP_DEVICE };
struct device { const char *of_node; bool active; };
struct gadget { unsigned int speed, max_speed; };
struct dwc3 {
	struct device *dev;
	struct gadget *gadget;
	void *gadget_driver, *usb2_generic_phy[1];
	unsigned int current_dr_role, dr_mode, num_usb2_ports, shiba_cycles;
	bool connected, pullups_connected, softconnect, shiba_suspended;
};

static bool owner = true, shiba = true;
static unsigned int enters, exits, markers;
static int failure;
#define of_machine_is_compatible(name) (shiba && !strcmp(name, "google,ZUMA SHIBA"))
#define of_node_full_name(node) (node)
#define pm_runtime_active(dev) ((dev)->active)
#define shiba_ram_s2idle_active() owner
#define pr_info(fmt, n) assert((n) == (++markers + 1) / 2)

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

#define REFUSE(field, bad) do {					\
	__auto_type saved = (field);				\
	(field) = (bad);						\
	assert(dwc3_shiba_suspend(&d) == -EBUSY);			\
	(field) = saved;						\
} while (0)

int main(void)
{
	struct device dev = { "/shiba-usb-handoff/usb@11210000", true };
	struct gadget gadget = { USB_SPEED_UNKNOWN, USB_SPEED_HIGH };
	struct dwc3 d = {
		.dev = &dev, .gadget = &gadget, .usb2_generic_phy = { &dev },
		.num_usb2_ports = 1, .current_dr_role = DWC3_GCTL_PRTCAP_DEVICE,
		.dr_mode = USB_DR_MODE_PERIPHERAL,
	};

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
	REFUSE(d.gadget_driver, &dev);
	REFUSE(d.connected, true);
	REFUSE(d.pullups_connected, true);
	REFUSE(d.softconnect, true);
	REFUSE(gadget.speed, USB_SPEED_HIGH);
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
		assert(!dwc3_shiba_resume(&d));
		assert(!d.shiba_suspended && markers == 2 * i);
	}
	assert(dwc3_shiba_suspend(&d) == -EBUSY);
	assert(enters == 6 && exits == 5);
	assert(dwc3_shiba_resume(&d) == -EIO);
	d.shiba_suspended = true;
	failure = -ETIMEDOUT;
	assert(dwc3_shiba_resume(&d) == failure);
	failure = 0;
	d.connected = true;
	assert(dwc3_shiba_resume(&d) == -EIO);
	d.connected = false;
	owner = false;
	assert(dwc3_shiba_resume(&d) == -EIO);
	assert(d.shiba_suspended && exits == 9 && markers == 10);
	puts("Shiba UDC controller, PM ordering and callback errors passed");
}

// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef int irqreturn_t;
struct i2c_client;
struct tcpm_port;
struct tcpci;
struct tcpci_data { void *regmap; };
struct device_attribute;
struct device { void *data; };
struct mutex { bool locked; };
struct dwc3 { void *gadget; };
struct usb_role_switch { struct dwc3 *dwc; };
enum usb_role { USB_ROLE_NONE, USB_ROLE_HOST, USB_ROLE_DEVICE };
static u8 regs[256];
static int reads, writes, registrations, fail_read, change_cc, cc, vbus;
static bool irq_on, registration_failed, connected;

#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((BIT((h) + 1) - 1) & ~(BIT(l) - 1))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define HZ 100
#define jiffies 1000UL
#define time_after_eq(a, b) ((a) >= (b))
#define IRQ_HANDLED 1
#define mutex_lock(m) do { assert(!(m)->locked); (m)->locked = true; } while (0)
#define mutex_unlock(m) do { assert((m)->locked); (m)->locked = false; } while (0)
#define dev_get_drvdata(d) ((d)->data)
#define dev_err(...) ((void)0)
#define dev_info(...) ((void)0)
#define sysfs_streq(a, b) (!strcmp(a, b))
#define get_unaligned_le16(p) ((p)[0] | (p)[1] << 8)
#define put_unaligned_le16(v, p) do { (p)[0] = (v); (p)[1] = (v) >> 8; } while (0)
#define GFP_KERNEL 0
#define devres_open_group(...) true
#define devres_close_group(...) ((void)0)
#define devres_release_group(...) ((void)0)
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENOMEM)
#define enable_irq(n) do { assert(!irq_on); irq_on = true; } while (0)
#define disable_irq_nosync(n) do { assert(irq_on); irq_on = false; } while (0)
#define usleep_range(...) ((void)0)
#define tcpci_get_tcpm_port(p) ((struct tcpm_port *)(p))
#define tcpm_cc_change(p) do { assert(p); cc++; } while (0)
#define tcpm_vbus_change(p) do { assert(p); vbus++; } while (0)
#define tcpci_register_port(dev, data) fake_register()
#define usb_role_switch_get_drvdata(sw) ((sw)->dwc)
#define usb_udc_vbus_handler_sync(g, state) ((void)(g), connected = (state), 0)

static struct tcpci *fake_register(void)
{
	registrations++;
	regs[0x1a] = 0x0e;
	return registration_failed ? NULL : (struct tcpci *)regs;
}

static int shiba_usb_read(struct i2c_client *client, u8 reg, u8 *buf, u16 size)
{
	if (++reads == fail_read)
		return -EIO;
	if (reads == change_cc)
		regs[0x1d] ^= 1;
	memcpy(buf, regs + reg, size);
	return 0;
}

static int regmap_write(void *map, u8 reg, u8 bits)
{
	assert(reg == 0x80);
	regs[reg] &= ~bits;
	writes++;
	return 0;
}

static int regmap_raw_write(void *map, u8 reg, const u8 *data, u16 size)
{
	writes++;
	if (reg == 0x10) {
		assert(size == 2);
		regs[reg] &= ~data[0];
		regs[reg + 1] &= ~data[1];
	} else {
		assert(reg == 0x1a && size == 1);
		regs[reg] = data[0];
	}
	return 0;
}

#include "handoff.h"

static void cable(bool present)
{
	regs[TCPC_CC_STATUS] = present ? 0x13 : 0x10;
	regs[TCPC_CC_STATUS + 1] = TCPC_POWER_STATUS_VBUS_DET |
		(present ? TCPC_POWER_STATUS_VBUS_PRES | TCPC_POWER_STATUS_SINKING_VBUS : 0);
	regs[MAX77759_BC_CTRL1] = 0x81;
	regs[MAX77759_BC_STATUS1] = present ? 1 : 0;
	regs[MAX77759_USBSW_CTRL] = present ? 9 : 0;
}

int main(void)
{
	struct shiba_attach a = { .irq = 1 };
	struct device dev = { &a };
	struct dwc3 dwc = {};
	struct usb_role_switch sw = { &dwc };

	assert(shiba_attach_init(NULL, NULL) > 0);
	assert(shiba_attach_vbus(NULL, NULL, false, true) > 0);
	assert(shiba_attach_vbus(NULL, NULL, true, false) == -EOPNOTSUPP);
	assert(shiba_attach_vconn(NULL, NULL, true) == -EOPNOTSUPP);
	assert(!dwc3_handoff_set_role(&sw, USB_ROLE_DEVICE) && connected);
	assert(dwc3_handoff_set_role(&sw, USB_ROLE_HOST) == -EOPNOTSUPP && connected);
	assert(!dwc3_handoff_set_role(&sw, USB_ROLE_NONE) && !connected);

	regs[TCPC_ROLE_CTRL] = 0x0a;
	cable(true);
	assert(arm_store(&dev, NULL, "other", 5) == -EINVAL);
	for (int n = 1; n <= 7; n++) {
		fail_read = reads + n;
		assert(arm_store(&dev, NULL, "arm", 3) == -EIO);
	}
	change_cc = reads + 6;
	assert(arm_store(&dev, NULL, "arm", 3) == -EAGAIN);
	cable(true);
	regs[TCPC_ALERT] = 1;
	assert(arm_store(&dev, NULL, "arm", 3) == -EBUSY);
	regs[TCPC_ALERT] = 0;
	for (int status = 0; status < 256; status++) {
		regs[TCPC_CC_STATUS] = status;
		bool allowed = status == 0x13 || status == 0x1c;
		assert((shiba_attach_identity(&a, true) == 0) == allowed);
		if (allowed)
			assert(a.initial_cc == status);
	}
	cable(true);
	for (int bc = 0; bc < 256; bc++) {
		regs[MAX77759_BC_STATUS1] = bc;
		bool allowed = !(bc & BIT(6)) && ((bc & 3) == 1 || (bc & 3) == 2);
		assert((shiba_attach_identity(&a, true) == 0) == allowed);
	}
	cable(true);
	regs[TCPC_CC_STATUS + 1] |= TCPC_POWER_STATUS_SOURCING_VBUS;
	assert(arm_store(&dev, NULL, "arm", 3) == -ENOLINK);
	assert(!writes && !irq_on && !registrations);
	cable(true);
	regs[TCPC_CC_STATUS] = 0x1c;
	assert(arm_store(&dev, NULL, "arm", 3) == 3 && irq_on);
	assert(a.initial_cc == 0x1c);
	assert(arm_store(&dev, NULL, "arm", 3) == -EBUSY);
	shiba_tcpc_irq_thread(1, &a);
	assert(!registrations && !writes);
	cable(false);
	regs[TCPC_CC_STATUS + 1] |= TCPC_POWER_STATUS_SINKING_VBUS;
	shiba_tcpc_irq_thread(1, &a);
	assert(!registrations && !writes);
	cable(false);
	regs[TCPC_ALERT] = 0x83;
	regs[TCPC_ALERT + 1] = 0x80;
	regs[MAX77759_BC_ALERT1] = 0x41;
	shiba_tcpc_irq_thread(1, &a);
	assert(a.phase == ATTACH_MANAGING && registrations == 1 && cc == 1 && vbus == 1);
	assert(regs[TCPC_ALERT] == 0x80 && regs[TCPC_ALERT + 1] == 0x80);
	assert(regs[MAX77759_BC_ALERT1] == 0x40);
	for (int n = 0; n < 5; n++) {
		cable(!(n % 2));
		shiba_tcpc_irq_thread(1, &a);
	}
	assert(cc == 6 && vbus == 6 && registrations == 1 && !a.io_errors);
	for (int n = 0; n < 3; n++) {
		fail_read = reads + 1;
		shiba_tcpc_irq_thread(1, &a);
		assert(irq_on == (n < 2));
	}
	assert(a.irq_faulted && a.io_errors == 3);
	assert(!shiba_attach_restore(&a) && regs[TCPC_ROLE_CTRL] == 0x0a);
	memset(regs, 0, sizeof(regs));
	regs[TCPC_ROLE_CTRL] = 0x0a;
	a = (struct shiba_attach){ .irq = 1, .phase = ATTACH_ARMED };
	shiba_irq_enable(&a);
	cable(false);
	registration_failed = true;
	shiba_tcpc_irq_thread(1, &a);
	assert(!irq_on && a.irq_faulted && !a.saved && a.phase == ATTACH_ERROR);
	assert(regs[TCPC_ROLE_CTRL] == 0x0a);
	puts("Fixed-sink registration, USB role, alert, repeated reattach and fault cases passed");
}

/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only peripheral controller checks across the UFS sleep stages. */
#if !defined(SHIBA_CORE_WATCHDOG) || !defined(SHIBA_PINCTRL) || !defined(SHIBA_UFS) || \
    !defined(SHIBA_UFS_HIBERN8) || !defined(SHIBA_UFS_DEVICE_SLEEP) || \
    (defined(SHIBA_RAM_SIDE_KEYS) && !defined(SHIBA_RAM_USB_TOUCH_WAKE)) || defined(SHIBA_WLAN_TEST)
#error "UDC test requires the isolated UFS device sleep profile"
#endif
#if defined(SHIBA_RAM_USB_TOUCH_WAKE) && (!defined(SHIBA_RAM_TOUCH_POWER_WAKE) || \
    !defined(SHIBA_RAM_SIDE_KEYS) || !defined(SHIBA_RAM_USB_TCPM) || defined(SHIBA_RAM_USB_REPLUG))
#error "Combined Power wake requires touch input and the inherited TCPM attachment"
#endif

#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>

#define USB_BUS "/sys/devices/platform/shiba-usb-handoff/"
#define USB_DRIVERS "/sys/bus/platform/drivers/"
#define USB_DWC3 USB_BUS "11210000.usb"
#define USB_LINK USB_BUS "11100000.phy"
#define USB_HS USB_BUS "11110000.phy"
#define UDC_CLASS "/sys/class/udc"
#define UDC UDC_CLASS "/11210000.usb"

#ifdef SHIBA_RAM_USB_RNDIS
#ifdef SHIBA_RAM_USB_LOOPBACK
#error "The RNDIS and Gadget Zero checks require separate boots"
#endif
#define UDC_WAIT_MS 6000
#define UDC_FUNCTION "g1\n"
#elif defined(SHIBA_RAM_USB_LOOPBACK)
#define UDC_WAIT_MS 5000
#define UDC_FUNCTION "zero\n"
#endif

/* Keep device identity across suspend, including the dynamically allocated
 * gadget and PHY devices. A replacement at the same path is a failure.
 */
static bool udc_node(struct stat *first, const char *path, bool initial)
{
	struct stat st;

	if (stat(path, &st) || !S_ISDIR(st.st_mode))
		return false;
	if (initial)
		*first = st;
	return st.st_dev == first->st_dev && st.st_ino == first->st_ino;
}

/* The UDC and gadget inventories must each contain exactly one device.
 * Check each PHY under its own parent; UFS shares the global PHY class.
 */
static bool udc_child(const char *directory, const char *other, const char *prefix,
		      struct stat *first, struct stat *parent, bool initial)
{
	DIR *dir = opendir(directory);
	bool found = false, ok = false;

	if (!dir)
		return false;
	for (;;) {
		char path[160];

		errno = 0;
		struct dirent *entry = readdir(dir);
		if (!entry) {
			ok = !errno && found;
			break;
		}
		const char *name = entry->d_name;
		if (!strcmp(name, ".") || !strcmp(name, ".."))
			continue;
		if (found)
			break;
		if (prefix) {
			size_t n = strlen(prefix);
			if (strncmp(name, prefix, n) || !name[n] ||
			    name[n + strspn(name + n, "0123456789")])
				break;
		} else if (strcmp(name, "11210000.usb")) {
			break;
		}
		int n = snprintf(path, sizeof(path), "%s/%s", directory, name);
		if (n < 0 || (size_t)n >= sizeof(path) || !udc_node(first, path, initial))
			break;
		n = snprintf(path, sizeof(path), "%s/%s", other, name);
		if (n < 0 || (size_t)n >= sizeof(path) || !udc_node(first, path, false))
			break;
		if (parent) {
			n = snprintf(path, sizeof(path), "%s/%s/device", other, name);
			if (n < 0 || (size_t)n >= sizeof(path) || !udc_node(parent, path, false))
				break;
		}
		found = true;
	}
	closedir(dir);
	return ok;
}

static bool udc_inventory(unsigned int step)
{
	static const struct {
		const char *path, *driver, *bound, *reverse;
	} parts[] = {
		{ USB_DWC3, USB_DRIVERS "dwc3", USB_DRIVERS "dwc3/11210000.usb", USB_DWC3 "/driver" },
		{ USB_LINK, USB_DRIVERS "exynos5_usb3drd_phy",
		  USB_DRIVERS "exynos5_usb3drd_phy/11100000.phy", USB_LINK "/driver" },
		{ USB_HS, USB_DRIVERS "snps-eusb2-hsphy",
		  USB_DRIVERS "snps-eusb2-hsphy/11110000.phy", USB_HS "/driver" },
	};
	static struct stat core[sizeof(parts) / sizeof(parts[0])], udc, gadget, link, hs;
#ifdef SHIBA_RAM_USB_LOOPBACK
	static struct stat zero;
#endif
	struct stat st;

	for (size_t i = 0; i < sizeof(parts) / sizeof(parts[0]); ++i) {
		if (!udc_node(&core[i], parts[i].path, !step) ||
		    !udc_node(&core[i], parts[i].bound, false) ||
		    !udc_node(&st, parts[i].driver, true) ||
		    !udc_node(&st, parts[i].reverse, false))
			return false;
	}
	return udc_child(UDC_CLASS, USB_DWC3 "/udc", NULL, &udc, &core[0], !step) &&
	       udc_child("/sys/bus/gadget/devices", USB_DWC3, "gadget.", &gadget, NULL, !step) &&
	       udc_node(&gadget, UDC "/gadget", false) &&
	       udc_child(USB_LINK "/phy", "/sys/class/phy", "phy-11100000.phy.", &link, &core[1], !step) &&
	       udc_child(USB_HS "/phy", "/sys/class/phy", "phy-11110000.phy.", &hs, &core[2], !step) &&
#ifdef SHIBA_RAM_USB_LOOPBACK
	       udc_node(&zero, "/sys/bus/gadget/drivers/zero", !step) &&
	       udc_node(&zero, UDC "/gadget/driver", false);
#elif defined(SHIBA_RAM_USB_RNDIS)
	       /* Save the unbound device first, then check usb0 belongs to it. */
	       (step ? udc_node(&gadget, "/sys/class/net/usb0/device", false) :
		       lstat(UDC "/gadget/driver", &st) < 0 && errno == ENOENT);
#else
	       lstat(UDC "/gadget/driver", &st) < 0 && errno == ENOENT;
#endif
}

#ifdef SHIBA_RAM_USB_RNDIS
#include "usb-rndis.h"
#endif

#ifdef UDC_WAIT_MS
/* Allow host enumeration after each wake. Transient states are expected,
 * so keep the console quiet until the deadline or a configured device.
 */
static bool udc_configured(void)
{
	const char expected[] = "configured\n";
	long start = now_ms();

	if (start < 0)
		return false;
	for (int i = 0; i < UDC_WAIT_MS / 10; ++i) {
		char buf[sizeof(expected)];
		int fd = open(UDC "/state", O_RDONLY);
		ssize_t n = -1;

		if (fd >= 0) {
			n = read(fd, buf, sizeof(buf));
			close(fd);
		}
		long elapsed = now_ms() - start;
		if (elapsed < 0 || elapsed >= UDC_WAIT_MS)
			break;
		if (n == (ssize_t)sizeof(expected) - 1 && !memcmp(buf, expected, n))
			return true;
		if (elapsed >= UDC_WAIT_MS - 10 || usleep(10000))
			break;
	}
	return false;
}
#endif

static bool check_udc(unsigned int step)
{
#ifdef UDC_WAIT_MS
	if (!udc_configured()) {
		dprintf(logfd, "<5>shiba-ram-init: UDC configuration failed step=%u\n", step);
		return false;
	}
#else
	/* usb_add_gadget() creates the gadget link last. Wait only at boot. */
	if (!step)
		for (int i = 0; i < 200 && access(UDC "/gadget", F_OK); ++i)
			usleep(10000);
#endif
#ifdef SHIBA_RAM_USB_RNDIS
	if (!udc_inventory(step + 1) || !rndis_check()) {
#else
	if (!udc_inventory(step)) {
#endif
		dprintf(logfd, "<5>shiba-ram-init: UDC inventory failed step=%u\n", step);
		return false;
	}
	/* DWC3 forbids runtime autosuspend. The unbound function returns EOF. */
#ifdef UDC_WAIT_MS
	if (!read_attr(UDC "/function", UDC_FUNCTION) ||
#else
	if (!read_attr(UDC "/function", "") || !read_attr(UDC "/state", "not attached\n") ||
#endif
	    !read_attr(UDC "/is_otg", "0\n") || !read_attr(UDC "/maximum_speed", "high-speed\n") ||
#ifdef UDC_WAIT_MS
	    !read_attr(UDC "/current_speed", "high-speed\n") ||
#else
	    !read_attr(UDC "/current_speed", "UNKNOWN\n") ||
#endif
	    !read_attr(USB_DWC3 "/power/control", "on\n") ||
	    !read_attr(USB_DWC3 "/power/runtime_status", "active\n"))
		return false;
#ifdef UDC_WAIT_MS
	dprintf(logfd, "<5>shiba-ram-init: udc step=%u devices=1 bound=1 active=1\n", step);
#ifdef SHIBA_RAM_USB_RNDIS
	return rndis_echo(step) && read_attr(UDC "/state", "configured\n") &&
	       read_attr("/sys/class/net/usb0/carrier", "1\n");
#else
	/* Keep the links up for a host bulk echo before advancing. */
	return !usleep(750000) && !usleep(750000) && read_attr(UDC "/state", "configured\n");
#endif
#else
	dprintf(logfd, "<5>shiba-ram-init: udc step=%u devices=1 bound=0 active=1\n", step);
	return true;
#endif
}

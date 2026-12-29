/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only peripheral controller checks across the six UFS sleep stages. */
#if !defined(SHIBA_CORE_WATCHDOG) || !defined(SHIBA_PINCTRL) || !defined(SHIBA_UFS) || \
    !defined(SHIBA_UFS_HIBERN8) || !defined(SHIBA_UFS_DEVICE_SLEEP) || \
    defined(SHIBA_RAM_SIDE_KEYS) || defined(SHIBA_WLAN_TEST)
#error "Unbound UDC test requires the isolated UFS device sleep profile"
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
	       lstat(UDC "/gadget/driver", &st) < 0 && errno == ENOENT;
}

static bool check_udc(unsigned int step)
{
	/* usb_add_gadget() creates the gadget link last. Wait only at boot. */
	if (!step)
		for (int i = 0; i < 200 && access(UDC "/gadget", F_OK); ++i)
			usleep(10000);
	if (!udc_inventory(step)) {
		dprintf(logfd, "<5>shiba-ram-init: UDC inventory failed step=%u\n", step);
		return false;
	}
	/* Unbound function returns EOF. DWC3 forbids runtime autosuspend. */
	if (!read_attr(UDC "/function", "") || !read_attr(UDC "/state", "not attached\n") ||
	    !read_attr(UDC "/is_otg", "0\n") || !read_attr(UDC "/maximum_speed", "high-speed\n") ||
	    !read_attr(UDC "/current_speed", "UNKNOWN\n") ||
	    !read_attr(USB_DWC3 "/power/control", "on\n") ||
	    !read_attr(USB_DWC3 "/power/runtime_status", "active\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: udc step=%u devices=1 bound=0 active=1\n", step);
	return true;
}

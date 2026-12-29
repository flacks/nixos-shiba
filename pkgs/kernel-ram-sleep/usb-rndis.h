/* SPDX-License-Identifier: GPL-2.0-only */
/* Isolated RAM boot. Build one RNDIS configuration before permitting SSH. */
#include <arpa/inet.h>
#include <net/if.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/socket.h>

#define RNDIS_GADGET "/config/usb_gadget/g1"
#define RNDIS_FUNCTION RNDIS_GADGET "/functions/rndis.usb0"
#define RNDIS_CONFIG RNDIS_GADGET "/configs/c.1"
#define RNDIS_DRIVER "/sys/bus/gadget/drivers/configfs-gadget.g1"
#define RNDIS_DEVICE "02:68:00:00:00:02\n"

static bool rndis_echo(unsigned int step);

static bool rndis_descriptors(bool setup)
{
	static const struct {
		const char *path, *value;
	} attrs[] = {
		{ RNDIS_GADGET "/idVendor", "0x1d6b\n" },
		{ RNDIS_GADGET "/idProduct", "0x0104\n" },
		{ RNDIS_GADGET "/bcdDevice", "0x0100\n" },
		{ RNDIS_GADGET "/bDeviceClass", "0xef\n" },
		{ RNDIS_GADGET "/bDeviceSubClass", "0x02\n" },
		{ RNDIS_GADGET "/bDeviceProtocol", "0x01\n" },
		{ RNDIS_GADGET "/strings/0x409/serialnumber", "shiba-mobile\n" },
		{ RNDIS_GADGET "/strings/0x409/manufacturer", "Mobile NixOS\n" },
		{ RNDIS_GADGET "/strings/0x409/product", "google-shiba\n" },
		{ RNDIS_CONFIG "/strings/0x409/configuration", "rndis\n" },
		{ RNDIS_CONFIG "/MaxPower", "100\n" },
		{ RNDIS_FUNCTION "/host_addr", "02:68:00:00:00:01\n" },
		{ RNDIS_FUNCTION "/dev_addr", RNDIS_DEVICE },
	};

	/* A device descriptor request may update bcdUSB to reflect LPM. */
	if (setup && (!write_attr(RNDIS_GADGET "/bcdUSB", "0x0200\n") ||
		      !read_attr(RNDIS_GADGET "/bcdUSB", "0x0200\n")))
		return false;
	for (size_t i = 0; i < sizeof(attrs) / sizeof(attrs[0]); i++)
		if ((setup && !write_attr(attrs[i].path, attrs[i].value)) ||
		    !read_attr(attrs[i].path, attrs[i].value))
			return false;
	return read_attr(RNDIS_GADGET "/os_desc/use", "0\n");
}

static bool rndis_ipv4(int fd, bool setup, unsigned long set, unsigned long get,
		      const char *value)
{
	struct ifreq req = { .ifr_name = "usb0" };
	struct sockaddr_in addr = { .sin_family = AF_INET }, actual;

	if (inet_pton(AF_INET, value, &addr.sin_addr) != 1)
		return false;
	if (setup) {
		memcpy(&req.ifr_addr, &addr, sizeof(addr));
		if (ioctl(fd, set, &req))
			return false;
		memset(&req.ifr_addr, 0, sizeof(req.ifr_addr));
	}
	if (ioctl(fd, get, &req))
		return false;
	memcpy(&actual, &req.ifr_addr, sizeof(actual));
	return actual.sin_family == AF_INET && actual.sin_addr.s_addr == addr.sin_addr.s_addr;
}

static bool rndis_network(bool setup)
{
	struct ifreq req = { .ifr_name = "usb0" };
	int fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);

	if (fd < 0)
		return false;
	bool ok = !ioctl(fd, SIOCGIFFLAGS, &req) && !(req.ifr_flags & IFF_LOOPBACK) &&
		  !!(req.ifr_flags & IFF_UP) == !setup &&
		  rndis_ipv4(fd, setup, SIOCSIFADDR, SIOCGIFADDR, "172.16.88.2") &&
		  rndis_ipv4(fd, setup, SIOCSIFNETMASK, SIOCGIFNETMASK, "255.255.255.252");
	if (ok && setup) {
		req.ifr_flags |= IFF_UP;
		ok = !ioctl(fd, SIOCSIFFLAGS, &req) && !ioctl(fd, SIOCGIFFLAGS, &req) &&
		     (req.ifr_flags & IFF_UP);
	}
	close(fd);
	return ok;
}

static bool rndis_binding(bool initial)
{
	static struct stat driver, net, function;

	return udc_node(&driver, RNDIS_DRIVER, initial) &&
	       udc_node(&driver, UDC "/gadget/driver", false) &&
	       udc_node(&net, "/sys/class/net/usb0", initial) &&
	       udc_node(&function, RNDIS_FUNCTION, initial) &&
	       udc_node(&function, RNDIS_CONFIG "/rndis.usb0", false) &&
	       read_attr(RNDIS_GADGET "/UDC", "11210000.usb\n") &&
	       read_attr(RNDIS_FUNCTION "/ifname", "usb0\n") &&
	       read_attr("/sys/class/net/usb0/address", RNDIS_DEVICE);
}

static bool rndis_start(void)
{
	/* Verify the ordinary unbound probe and pin the device identities before
	 * creating anything in configfs. Binding is the last configfs write.
	 */
	for (int i = 0; i < 200 && access(UDC "/gadget", F_OK); i++)
		usleep(10000);
	if (!udc_inventory(0) || !read_attr(UDC "/function", "") ||
	    !read_attr(UDC "/is_otg", "0\n") || !read_attr(UDC "/maximum_speed", "high-speed\n") ||
	    !read_attr(USB_DWC3 "/power/runtime_status", "active\n") ||
	    mount("configfs", "/config", "configfs", MS_NOSUID | MS_NOEXEC | MS_NODEV, NULL) ||
	    mkdir(RNDIS_GADGET, 0700) || mkdir(RNDIS_GADGET "/strings/0x409", 0700) ||
	    mkdir(RNDIS_CONFIG, 0700) || mkdir(RNDIS_CONFIG "/strings/0x409", 0700) ||
	    mkdir(RNDIS_FUNCTION, 0700) || !rndis_descriptors(true) ||
	    symlink(RNDIS_FUNCTION, RNDIS_CONFIG "/rndis.usb0") ||
	    !write_attr(RNDIS_GADGET "/UDC", "11210000.usb\n"))
		return false;
	return udc_inventory(1) && rndis_binding(true) && rndis_network(true);
}

static bool rndis_check(void)
{
	return rndis_binding(false) && rndis_descriptors(false) && rndis_network(false);
}

// SPDX-License-Identifier: GPL-2.0-only
/* One host-side Gadget Zero round trip on an explicitly selected USB port. */
#include <fcntl.h>
#include <linux/usbdevice_fs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

static void require(int ok, const char *what)
{
	if (!ok) {
		fprintf(stderr, "loopback check failed at %s\n", what);
		exit(1);
	}
}

static void check(const char *file, const char *expected)
{
	char buf[96];
	int fd = open(file, O_RDONLY);

	require(fd >= 0, file);
	ssize_t n = read(fd, buf, sizeof(buf));
	close(fd);
	require(n > 0 && (size_t)n == strlen(expected) && !memcmp(buf, expected, n), file);
}

static unsigned int number(const char *file)
{
	FILE *in = fopen(file, "r");
	unsigned int value;

	require(in && fscanf(in, "%u", &value) == 1 && value && value < 1000, file);
	fclose(in);
	return value;
}

static unsigned int endpoint(unsigned int direction)
{
	unsigned int found = 0;
	char path[48], hex[12];

	for (unsigned int i = 1; i <= 15; ++i) {
		unsigned int ep = i | direction;
		snprintf(path, sizeof(path), "ep_%02x/bEndpointAddress", ep);
		if (access(path, F_OK))
			continue;
		require(!found, "duplicate endpoint");
		snprintf(hex, sizeof(hex), "%02x\n", ep);
		check(path, hex);
		snprintf(path, sizeof(path), "ep_%02x/type", ep);
		check(path, "Bulk\n");
		snprintf(path, sizeof(path), "ep_%02x/wMaxPacketSize", ep);
		check(path, "0200\n");
		found = ep;
	}
	require(found, "missing endpoint");
	return found;
}

static void bulk(int fd, unsigned int ep, void *data)
{
	/* Match one f_loopback buffer. A short transfer must fail the trial. */
	struct usbdevfs_bulktransfer transfer = {
		.ep = ep, .len = 4096, .timeout = 350, .data = data,
	};
	require(ioctl(fd, USBDEVFS_BULK, &transfer) == 4096, "bulk transfer");
}

int main(int argc, char **argv)
{
	char path[128], dev[48];
	unsigned char tx[4096], rx[4096];
	struct stat st;
	struct usbdevfs_disconnect_claim claim = {
		.interface = 0, .flags = USBDEVFS_DISCONNECT_CLAIM_IF_DRIVER,
		.driver = "usbtest",
	};

	require(argc == 2 && *argv[1] >= '1' && *argv[1] <= '9' &&
		strchr(argv[1], '-') && strlen(argv[1]) < 48 &&
		strspn(argv[1], "0123456789-.") == strlen(argv[1]), "USB port");
	snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s", argv[1]);
	require(!chdir(path), "port directory");
	check("idVendor", "0525\n");
	check("idProduct", "a4a0\n");
	check("product", "Gadget Zero\n");
	check("serial", "0123456789.0123456789.0123456789\n");
	check("bConfigurationValue", "2\n");
	check("speed", "480\n");
	unsigned int bus = number("busnum"), address = number("devnum");
	snprintf(path, sizeof(path), "/dev/bus/usb/%03u/%03u", bus, address);
	int fd = open(path, O_RDWR | O_NOFOLLOW);
	require(fd >= 0 && !fstat(fd, &st) && S_ISCHR(st.st_mode), "USB device");
	snprintf(dev, sizeof(dev), "%u:%u\n", major(st.st_rdev), minor(st.st_rdev));
	check("dev", dev);
	/* The pinned sysfs directory must still describe this device. */
	require(address == number("devnum") && bus == number("busnum"), "device identity");
	snprintf(path, sizeof(path), "%s:2.0", argv[1]);
	require(!chdir(path), "loopback interface");
	check("bInterfaceNumber", "00\n");
	check("bInterfaceClass", "ff\n");
	check("bNumEndpoints", "02\n");
	unsigned int out = endpoint(0), in = endpoint(0x80);
	/* Only claim an unbound interface or the kernel's USB test driver. */
	require(!ioctl(fd, USBDEVFS_DISCONNECT_CLAIM, &claim), "claim usbtest");
	for (int i = 0; i < 16; ++i) {
		require(getrandom(tx, sizeof(tx), 0) == sizeof(tx), "payload");
		bulk(fd, out, tx);
		bulk(fd, in, rx);
		require(!memcmp(tx, rx, sizeof(tx)), "echo");
	}
	require(!ioctl(fd, USBDEVFS_RELEASEINTERFACE, &claim.interface), "release");
	close(fd);
	printf("%u\n", address);
	return 0;
}

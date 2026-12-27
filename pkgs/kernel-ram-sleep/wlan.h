/* SPDX-License-Identifier: GPL-2.0-only */
/* Probe only channel 1. Stop the link before PID 1 can request sleep. */
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>

#define WLAN_PORT "/sys/bus/platform/devices/13120000.pcie"
#define WLAN_DRIVER "/sys/bus/platform/drivers/shiba-wlan-host"
#define WLAN_PCI "/sys/bus/pci/devices"
#define WLAN_ROOT WLAN_PCI "/0000:00:00.0"
#define WLAN_EP WLAN_PCI "/0000:01:00.0"

static bool wlan_unbound(const char *path)
{
	struct stat st;

	return lstat(path, &st) < 0 && errno == ENOENT;
}

static bool wlan_pci(bool online)
{
	DIR *dir = opendir(WLAN_PCI);
	struct dirent *entry;
	unsigned int seen = 0;

	if (!dir)
		return false;
	errno = 0;
	while ((entry = readdir(dir))) {
		const char *name = entry->d_name;

		if (!strcmp(name, ".") || !strcmp(name, ".."))
			continue;
		if (!strcmp(name, "0000:00:00.0"))
			seen |= 1;
		else if (!strcmp(name, "0000:01:00.0"))
			seen |= 2;
		else
			seen |= 4;
	}
	bool ok = !errno && seen == (online ? 3U : 0U);
	closedir(dir);
	return ok;
}

/* The PCI command register must allow memory decoding only. */
static bool wlan_memory_only(const char *path)
{
	unsigned char command[2];
	int fd = open(path, O_RDONLY);

	if (fd < 0)
		return false;
	ssize_t n = pread(fd, command, sizeof(command), 4);
	close(fd);
	return n == 2 && command[0] == 2 && !command[1];
}

static bool check_wlan(unsigned int cycle)
{
	struct stat driver, bound;
	const char *stage = "bind";
	bool ok;

#ifdef SHIBA_WLAN_RESTART
	if (cycle != 1 && cycle != 2)
		goto fail;
#else
	if (cycle != 1)
		goto fail;
#endif
	if (!wlan_pci(false) || stat(WLAN_DRIVER, &driver) || !S_ISDIR(driver.st_mode))
		goto fail;
	if (cycle == 1 && (!wlan_unbound(WLAN_PORT "/driver") ||
	    !write_attr(WLAN_PORT "/driver_override", "shiba-wlan-host") ||
	    !write_attr("/sys/bus/platform/drivers_probe", "13120000.pcie")))
		goto fail;
	if (stat(WLAN_PORT "/driver", &bound) || bound.st_dev != driver.st_dev ||
	    bound.st_ino != driver.st_ino)
		goto fail;
	stage = "link";
	ok = write_attr(WLAN_PORT "/link", cycle == 1 ? "start" : "restart") &&
	     read_attr(WLAN_PORT "/chip_id", "60034398\n") && wlan_pci(true) &&
	     read_attr(WLAN_ROOT "/vendor", "0x144d\n") &&
	     read_attr(WLAN_ROOT "/device", "0xa5a5\n") &&
	     read_attr(WLAN_EP "/vendor", "0x14e4\n") &&
	     read_attr(WLAN_EP "/device", "0x4444\n") &&
	     wlan_unbound(WLAN_ROOT "/driver") && wlan_unbound(WLAN_EP "/driver") &&
	     wlan_memory_only(WLAN_ROOT "/config") && wlan_memory_only(WLAN_EP "/config");
	/* Try to stop even if startup or a live check failed. */
	if (!write_attr(WLAN_PORT "/link", "stop") || !ok)
		goto fail;
	stage = "idle";
	if (!wlan_pci(false) || !read_attr(WLAN_PORT "/ram_idle", cycle == 1 ? "1\n" : "2\n"))
		goto fail;
	dprintf(logfd, "<5>shiba-ram-init: wlan cycle=%u chip=60034398 idle=1\n", cycle);
	return true;
fail:
	dprintf(logfd, "<5>shiba-ram-init: wlan failed cycle=%u stage=%s\n", cycle, stage);
	return false;
}

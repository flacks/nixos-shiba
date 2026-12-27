/* SPDX-License-Identifier: GPL-2.0-only */
/* Probe only channel 1. Stop the link before PID 1 can request sleep. */
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>

#define WLAN_PORT "/sys/bus/platform/devices/13120000.pcie"
#define WLAN_DRIVER "/sys/bus/platform/drivers/shiba-wlan-host"
#define WLAN_PCI "/sys/bus/pci/devices"
#define WLAN_ROOT WLAN_PCI "/0000:00:00.0"
#define WLAN_BDF "0000:01:00.0"
#define WLAN_EP WLAN_PCI "/" WLAN_BDF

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

static bool wlan_commands(void)
{
	return wlan_memory_only(WLAN_ROOT "/config") && wlan_memory_only(WLAN_EP "/config");
}

#if defined(SHIBA_WLAN_ATTACH) || defined(SHIBA_WLAN_RADIO)
/* After release, no endpoint driver, MSI vector,
 * wireless PHY or station may survive either attempt.
 */
static bool wlan_entries(const char *path, const char *only, bool optional)
{
	DIR *dir = opendir(path);
	struct dirent *entry;
	bool clean;

	if (!dir)
		return optional && errno == ENOENT;
	errno = 0;
	while ((entry = readdir(dir))) {
		const char *name = entry->d_name;

		if (!strcmp(name, ".") || !strcmp(name, ".."))
			continue;
		if (!only || strcmp(name, only))
			break;
		only = NULL;
	}
	clean = !entry && !errno && !only;
	closedir(dir);
	return clean;
}

static bool wlan_detached(void)
{
	return wlan_unbound(WLAN_ROOT "/driver") && wlan_unbound(WLAN_EP "/driver") &&
	       wlan_unbound("/sys/bus/pci/drivers/pcieh") &&
	       wlan_entries(WLAN_EP "/msi_irqs", NULL, true) &&
	       wlan_entries("/sys/class/ieee80211", NULL, false) &&
	       wlan_entries("/sys/class/net", "lo", false) &&
	       wlan_pci(true) && wlan_commands();
}

#ifdef SHIBA_WLAN_ATTACH
static bool wlan_attach(unsigned int cycle)
{
	if (!wlan_detached() || !write_attr("/sys/kernel/shiba_wifi_activate", "preflight") ||
	    !wlan_detached())
		return false;
	dprintf(logfd, "<5>shiba-ram-init: attach cycle=%u released=1 master=0\n", cycle);
	return true;
}
#else
static bool wlan_station_down(void)
{
	struct stat driver, bound, phy;
	char buf[24], end;
	unsigned int flags;
	int fd, bytes = 0;
	ssize_t n;

	if (!wlan_pci(true) || stat("/sys/bus/pci/drivers/pcieh", &driver) ||
	    stat(WLAN_EP "/driver", &bound) || driver.st_dev != bound.st_dev ||
	    driver.st_ino != bound.st_ino || stat("/sys/class/net/wlan0/phy80211", &phy))
		return false;
	fd = open("/sys/class/net/wlan0/flags", O_RDONLY);
	if (fd < 0)
		return false;
	n = read(fd, buf, sizeof(buf) - 1);
	close(fd);
	if (n <= 0)
		return false;
	buf[n] = 0;
	/* Require IFF_UP clear at both boundaries of a station trial. */
	return sscanf(buf, "0x%8x%c%n", &flags, &end, &bytes) == 2 &&
	       bytes == n && end == '\n' && !(flags & 1);
}

static bool wlan_radio(unsigned int cycle)
{
	bool down;

	if (!wlan_detached() || !write_attr("/sys/kernel/shiba_wifi_activate", "US"))
		return false;
	down = wlan_station_down();
#ifdef SHIBA_WLAN_STATION
	down = down && wlan_station(cycle) && wlan_station_down();
	if (down)
		dprintf(logfd, "<5>shiba-ram-init: station cycle=%u associated=1 echoes=8 disconnected=1 down=1\n",
			cycle);
#endif
	/* Even if the live check failed, request synchronous client release. */
	if (!write_attr("/sys/kernel/shiba_wifi_activate", "stop") || !down || !wlan_detached())
		return false;
	dprintf(logfd, "<5>shiba-ram-init: radio cycle=%u down=1 released=1\n", cycle);
	return true;
}
#endif
#endif

#ifdef SHIBA_WLAN_RESOURCES
#ifndef SHIBA_WLAN_RESTART
#define SHIBA_WLAN_RESTART 1
#endif
#define WLAN_DMA "/sys/bus/pci/drivers/shiba-wlan-dma"
#define WLAN_OVERRIDE WLAN_EP "/driver_override"

static bool wlan_resources(unsigned int cycle)
{
	struct stat driver, bound;
	bool ok;

	if (stat(WLAN_DMA, &driver) || !S_ISDIR(driver.st_mode) ||
	    !read_attr(WLAN_OVERRIDE, "(null)\n"))
		return false;
	ok = write_attr(WLAN_OVERRIDE, "shiba-wlan-dma") &&
	     read_attr(WLAN_OVERRIDE, "shiba-wlan-dma\n");
	if (ok) {
		ok = write_attr(WLAN_DMA "/bind", WLAN_BDF);
		/* A failed write may still have attached the driver. */
		if (!stat(WLAN_EP "/driver", &bound) && bound.st_dev == driver.st_dev &&
		    bound.st_ino == driver.st_ino) {
			ok = ok && wlan_pci(true) && wlan_unbound(WLAN_ROOT "/driver") &&
			     wlan_commands();
			if (!write_attr(WLAN_DMA "/unbind", WLAN_BDF))
				ok = false;
		} else {
			ok = false;
		}
	}
	/* Clear our override even after a short write or failed probe. The
	 * host permits chip_id reads only with the endpoint detached.
	 */
	if (!write_attr(WLAN_OVERRIDE, "\n") || !ok || !read_attr(WLAN_OVERRIDE, "(null)\n") ||
	    !wlan_unbound(WLAN_EP "/driver") || !wlan_unbound(WLAN_ROOT "/driver") ||
	    !wlan_pci(true) || !wlan_commands() || !read_attr(WLAN_PORT "/chip_id", "60034398\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: resources cycle=%u unbound=1 master=0\n", cycle);
	return true;
}
#endif

#ifdef SHIBA_WLAN_REPEAT
#define WLAN_CYCLES 8
#endif

static bool check_wlan(unsigned int cycle)
{
	struct stat driver, bound;
	const char *stage = "bind";
	bool ok;

#ifdef SHIBA_WLAN_REPEAT
	char expected[16];

	if (!cycle || cycle > WLAN_CYCLES)
		goto fail;
	snprintf(expected, sizeof(expected), "%u\n", cycle);
#elif defined(SHIBA_WLAN_RESTART)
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
	     wlan_commands();
#ifdef SHIBA_WLAN_RESOURCES
	if (ok && !wlan_resources(cycle)) {
		stage = "resources";
		ok = false;
	}
#elif defined(SHIBA_WLAN_ATTACH)
	if (ok && !wlan_attach(cycle)) {
		stage = "attach";
		ok = false;
	}
#elif defined(SHIBA_WLAN_RADIO)
	if (ok && !wlan_radio(cycle)) {
		stage = "radio";
		ok = false;
	}
#endif
	/* Try to stop even if startup or a live check failed. */
	if (!write_attr(WLAN_PORT "/link", "stop") || !ok)
		goto fail;
	stage = "idle";
#ifndef SHIBA_WLAN_REPEAT
	const char *expected = cycle == 1 ? "1\n" : "2\n";
#endif
	if (!wlan_pci(false) || !read_attr(WLAN_PORT "/ram_idle", expected))
		goto fail;
	dprintf(logfd, "<5>shiba-ram-init: wlan cycle=%u chip=60034398 idle=1\n", cycle);
	return true;
fail:
	dprintf(logfd, "<5>shiba-ram-init: wlan failed cycle=%u stage=%s\n", cycle, stage);
	return false;
}

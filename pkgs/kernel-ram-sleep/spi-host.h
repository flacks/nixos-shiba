/* SPDX-License-Identifier: GPL-2.0-only */
/* SPI20 host only. Never open a peripheral or depend on its bus number. */
#ifndef SHIBA_RAM_DISPLAY
#error "SPI host test requires the display and read-only UFS profile"
#endif

#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>

#define SPI_PARENT "/sys/bus/platform/drivers/exynos-usi/111d00c0.usi/111d0000.spi"
#define SPI_BOUND "/sys/bus/platform/drivers/s3c64xx-spi/111d0000.spi"

#ifdef SHIBA_RAM_ACPM_MFD
#define ACPM_DRIVER "s2mpg14-regulator/s2mpg14-regulator"
#else
#define ACPM_DRIVER "shiba-ram-acpm/acpm_mfd_bus@15500000"
#endif
#define ACPM_ID "/sys/bus/platform/drivers/" ACPM_DRIVER "/shiba_ram_acpm_id"
#define TOUCH_CONSUMER "/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer"

/* A NULL host requires an empty directory, even for dangling symlinks. */
static bool spi_inventory(const char *path, const struct stat *host)
{
	DIR *dir = opendir(path);
	bool found = false, ok = false;

	if (!dir)
		return false;
	for (;;) {
		struct stat parent;
		char link[32];

		errno = 0;
		struct dirent *entry = readdir(dir);
		if (!entry) {
			ok = !errno && found == (host != NULL);
			break;
		}
		const char *name = entry->d_name;
		if (!strcmp(name, ".") || !strcmp(name, ".."))
			continue;
		if (!host || found || strncmp(name, "spi", 3) || !name[3] ||
		    name[3 + strspn(name + 3, "0123456789")])
			break;
		int n = snprintf(link, sizeof(link), "%s/device", name);
		if (n < 0 || (size_t)n >= sizeof(link) ||
		    fstatat(dirfd(dir), link, &parent, 0) ||
		    parent.st_dev != host->st_dev || parent.st_ino != host->st_ino)
			break;
		found = true;
	}
	closedir(dir);
	return ok;
}

static bool check_spi_host(unsigned int step)
{
	struct stat host, child;

	if (stat(SPI_BOUND, &host) || !S_ISDIR(host.st_mode) ||
	    stat(SPI_PARENT, &child) || child.st_dev != host.st_dev || child.st_ino != host.st_ino ||
	    !spi_inventory("/sys/class/spi_master", &host) ||
	    !spi_inventory("/sys/bus/spi/devices", NULL)) {
		dprintf(logfd, "<5>shiba-ram-init: SPI host inventory failed step=%u\n", step);
		return false;
	}
	dprintf(logfd, "<5>shiba-ram-init: spi step=%u hosts=1 devices=0\n", step);
#ifdef SHIBA_RAM_ACPM_READ
#ifdef SHIBA_RAM_ACPM_MFD
	/* Wait for the asynchronous parent probe without consuming a read. */
	if (!step)
		for (int i = 0; i < 100 && access(ACPM_ID, F_OK); ++i)
			usleep(10000);
#endif
#ifdef SHIBA_RAM_TOUCH_RAILS
	if (!read_attr(ACPM_ID, "match rails\n"))
		return false;
#ifdef SHIBA_RAM_TOUCH_PROVIDER
	dprintf(logfd, "<5>shiba-ram-init: acpm step=%u id=match rails=match provider=2\n", step);
#ifdef SHIBA_RAM_TOUCH_CONSUMER
	if (!step)
		for (int i = 0; i < 100 && access(TOUCH_CONSUMER, F_OK); ++i)
			usleep(10000);
#ifdef SHIBA_RAM_TOUCH_RELEASE
	if (!read_attr(TOUCH_CONSUMER, "reset-off\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: release step=%u off\n", step);
#elif defined(SHIBA_RAM_TOUCH_POWER)
	if (!read_attr(TOUCH_CONSUMER, "cycle-off\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: power step=%u off\n", step);
#elif defined(SHIBA_RAM_TOUCH_RESET)
	if (!read_attr(TOUCH_CONSUMER, "output-low\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: reset step=%u output-low\n", step);
#else
	if (!read_attr(TOUCH_CONSUMER, "match\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: consumer step=%u match\n", step);
#endif
#endif
#else
	dprintf(logfd, "<5>shiba-ram-init: acpm step=%u id=match rails=match\n", step);
#endif
#else
	if (!read_attr(ACPM_ID, "match\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: acpm step=%u id=match\n", step);
#endif
#endif
	return true;
}

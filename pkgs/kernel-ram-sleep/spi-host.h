/* SPDX-License-Identifier: GPL-2.0-only */
/* SPI20 only. Discover the bus number and check the expected target count. */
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
#if defined(SHIBA_RAM_TOUCH_IRQ) && !defined(SHIBA_RAM_TOUCH_IDENTITY)
#error "Touch IRQ requires the identity profile"
#endif
#ifdef SHIBA_RAM_TOUCH_IDENTITY
#ifndef SHIBA_RAM_TOUCH_RELEASE
#error "Touch identity requires the reset release profile"
#endif
#ifdef SHIBA_RAM_TOUCH_INPUT
#ifndef SHIBA_RAM_TOUCH_IRQ
#error "Input requires the Goodix IRQ profile"
#endif
#define SPI_DRIVER "/sys/bus/spi/drivers/goodix-berlin-spi"
static char touch_target[32];
static struct stat touch_spi;
static bool touch_devices(unsigned int step);
static bool touch_checkpoint(unsigned int step);
#else
#define SPI_DRIVER "/sys/bus/spi/drivers/shiba-ram-consumer"
static char touch_attr[128];
#define TOUCH_CONSUMER touch_attr
#endif

static bool same_spi_node(const struct stat *node, int dir, const char *path)
{
	struct stat found;

	return !fstatat(dir, path, &found, 0) &&
	       node->st_dev == found.st_dev && node->st_ino == found.st_ino;
}

/* Require both directions of the binding and a real child of this master. */
static bool spi_target(int dir, const char *master, unsigned int step)
{
	char target[32], bound[96];
	struct stat controller, driver, device;
	int n = snprintf(target, sizeof(target), "%s.0", master);

	if (n < 0 || (size_t)n >= sizeof(target) || fstatat(dir, master, &controller, 0))
		return false;
	snprintf(bound, sizeof(bound), SPI_DRIVER "/%s", target);
#ifdef SHIBA_RAM_TOUCH_INPUT
	if (!step)
		for (int i = 0; i < 300 && access(bound, F_OK); ++i)
			usleep(10000);
#else
	snprintf(touch_attr, sizeof(touch_attr), SPI_DRIVER "/%s/shiba_ram_consumer", target);
	if (!step)
		for (int i = 0; i < 100 && access(touch_attr, F_OK); ++i)
			usleep(10000);
#endif
	if (stat(SPI_DRIVER, &driver) || stat(bound, &device))
		return false;

	DIR *devices = opendir("/sys/bus/spi/devices");
	bool found = false, ok = false;

	if (!devices)
		return false;
	for (;;) {
		errno = 0;
		struct dirent *entry = readdir(devices);
		if (!entry) {
			ok = !errno && found;
			break;
		}
		const char *name = entry->d_name;
		if (!strcmp(name, ".") || !strcmp(name, ".."))
			continue;
		if (found || strcmp(name, target) || !same_spi_node(&device, dirfd(devices), name))
			break;
		int fd = openat(dirfd(devices), name, O_RDONLY | O_DIRECTORY);
		if (fd < 0)
			break;
		found = same_spi_node(&controller, fd, "..") && same_spi_node(&driver, fd, "driver");
		close(fd);
		if (!found)
			break;
	}
	closedir(devices);
#ifdef SHIBA_RAM_TOUCH_INPUT
	if (ok && !step) {
		memcpy(touch_target, target, n + 1);
		touch_spi = device;
	}
	return ok && !strcmp(touch_target, target) && same_spi_node(&touch_spi, AT_FDCWD, bound);
#else
	return ok;
#endif
}
#else
#define TOUCH_CONSUMER "/sys/bus/platform/drivers/shiba-ram-consumer/shiba-ram-consumer/shiba_ram_consumer"
#endif

/* Earlier profiles require an empty devices directory, even for dangling links. */
static bool spi_inventory(const char *path, const struct stat *host, unsigned int step)
{
	DIR *dir = opendir(path);
	bool found = false, ok = false;

	(void)step;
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
#ifdef SHIBA_RAM_TOUCH_IDENTITY
		if (!spi_target(dirfd(dir), name, step))
			break;
#endif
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
#ifndef SHIBA_RAM_TOUCH_IDENTITY
	    !spi_inventory("/sys/bus/spi/devices", NULL, step) ||
#endif
	    !spi_inventory("/sys/class/spi_master", &host, step)) {
		dprintf(logfd, "<5>shiba-ram-init: SPI host inventory failed step=%u\n", step);
		return false;
	}
#ifdef SHIBA_RAM_TOUCH_IDENTITY
	dprintf(logfd, "<5>shiba-ram-init: spi step=%u hosts=1 devices=1\n", step);
#else
	dprintf(logfd, "<5>shiba-ram-init: spi step=%u hosts=1 devices=0\n", step);
#endif
#ifdef SHIBA_RAM_ACPM_READ
#ifdef SHIBA_RAM_TOUCH_INPUT
	if (!touch_devices(step)) {
		dprintf(logfd, "<5>shiba-ram-init: input inventory failed step=%u\n", step);
		return false;
	}
#endif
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
#ifdef SHIBA_RAM_TOUCH_INPUT
	return touch_checkpoint(step);
#elif defined(SHIBA_RAM_TOUCH_IDENTITY)
#ifdef SHIBA_RAM_TOUCH_IRQ
	if (step > 2 || !read_attr(TOUCH_CONSUMER, step == 2 ? "tap-off\n" : "identity-off\n"))
#else
	if (!read_attr(TOUCH_CONSUMER, "identity-off\n"))
#endif
		return false;
	dprintf(logfd, "<5>shiba-ram-init: identity step=%u match off\n", step);
#ifdef SHIBA_RAM_TOUCH_IRQ
	if (step == 2)
		dprintf(logfd, "<5>shiba-ram-init: tap verified off\n");
#endif
#else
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

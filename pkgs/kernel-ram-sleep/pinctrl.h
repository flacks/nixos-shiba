/* SPDX-License-Identifier: GPL-2.0-only */
/* Compare device tree identities without requesting any GPIO line. */
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>

#define PIN_DRIVER "/sys/bus/platform/drivers/samsung-pinctrl"

struct provider {
	const char *name;
	unsigned int count;
	const char *banks[18];
};

static const struct provider providers[] = {
#include "pin-map.inc"
};

static bool check_banks(DIR *dir, const struct provider *provider)
{
	struct stat banks[18], node;
	unsigned int seen = 0;
	struct dirent *entry;
	char path[64];
	int fd = dirfd(dir);

	for (unsigned int i = 0; i < provider->count; i++)
		if (fstatat(fd, provider->banks[i], &banks[i], 0) || !S_ISDIR(banks[i].st_mode))
			return false;

	for (;;) {
		errno = 0;
		entry = readdir(dir);
		if (!entry)
			return !errno && seen == (1U << provider->count) - 1;
		if (strncmp(entry->d_name, "gpiochip", 8))
			continue;
		int len = snprintf(path, sizeof(path), "%s/of_node", entry->d_name);
		if (len < 0 || (size_t)len >= sizeof(path) || fstatat(fd, path, &node, 0))
			return false;

		unsigned int i;
		for (i = 0; i < provider->count; i++)
			if (node.st_dev == banks[i].st_dev && node.st_ino == banks[i].st_ino)
				break;
		if (i == provider->count || (seen & (1U << i)))
			return false;
		seen |= 1U << i;
	}
}

static bool check_pins(const char *driver, unsigned int step)
{
	const unsigned int count = sizeof(providers) / sizeof(providers[0]);
	unsigned int found = 0, total = 0;
	struct dirent *entry;
	DIR *root = opendir(driver);

	if (!root)
		return false;
	errno = 0;
	while ((entry = readdir(root))) {
		const char *suffix = strrchr(entry->d_name, '.');

		if (suffix && !strcmp(suffix, ".pinctrl"))
			found++;
	}
	if (errno || found != count) {
		dprintf(logfd, "<5>shiba-ram-init: bad provider count=%u\n", found);
		closedir(root);
		return false;
	}
	for (unsigned int i = 0; i < count; i++) {
		const struct provider *p = &providers[i];
		int fd = openat(dirfd(root), p->name, O_RDONLY | O_DIRECTORY);
		DIR *dir = fd < 0 ? NULL : fdopendir(fd);
		bool good = dir && check_banks(dir, p);

		if (dir)
			closedir(dir);
		else if (fd >= 0)
			close(fd);
		if (!good) {
			dprintf(logfd, "<5>shiba-ram-init: bad provider %s\n", p->name);
			closedir(root);
			return false;
		}
		total += p->count;
	}
	closedir(root);
	dprintf(logfd, "<5>shiba-ram-init: pins step=%u controllers=%u banks=%u\n",
		step, count, total);
	return count == 13 && total == 56;
}

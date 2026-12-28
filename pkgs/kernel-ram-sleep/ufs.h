/* SPDX-License-Identifier: GPL-2.0-only */
/* Read only LUN 0's primary GPT header, without relying on probe order. */
#include <dirent.h>
#include <errno.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>

#define UFS_HOST "/sys/devices/platform/shiba-ufs-handoff/13200000.ufs"
#define UFS_DRIVER "/sys/bus/platform/drivers/exynos-ufshc/13200000.ufs"

struct ufs_disk {
	char path[32];
	dev_t dev;
	unsigned long reads, sectors;
};

static bool ufs_attr(int dir, const char *name, char *buf, size_t size)
{
	int fd = openat(dir, name, O_RDONLY);
	ssize_t n;

	if (fd < 0)
		return false;
	n = read(fd, buf, size);
	close(fd);
	if (n < 2 || (size_t)n >= size || buf[n - 1] != '\n' || memchr(buf, 0, n))
		return false;
	buf[n - 1] = 0;
	return true;
}

static bool ufs_stats(int dir, struct ufs_disk *disk)
{
	char buf[384], *p = buf;

	if (!ufs_attr(dir, "stat", buf, sizeof(buf)))
		return false;
	for (unsigned int i = 0; i < 17; i++) {
		p += strspn(p, " ");
		if (*p < '0' || *p > '9')
			return false;
		errno = 0;
		unsigned long value = strtoul(p, &p, 10);
		/* No writes, outstanding I/O, discards or flushes. */
		if (errno || (value && ((i >= 4 && i <= 8) || i >= 11)))
			return false;
		if (disk && i == 0)
			disk->reads = value;
		if (disk && i == 2)
			disk->sectors = value;
	}
	return !*p;
}

static const char *ufs_disk_info(int dir, const char *name, struct ufs_disk *disk,
				 unsigned int *seen)
{
	static const char *const sizes[] = { "499490816", "65536", "65536", "8192" };
	struct stat device, lun;
	char path[128], buf[64];
	unsigned int n;

	if (fstatat(dir, "device", &device, 0))
		return "device";
	for (n = 0; n < 4; n++) {
		snprintf(path, sizeof(path), UFS_HOST "/host0/target0:0:0/0:0:0:%u", n);
		if (!stat(path, &lun) && device.st_dev == lun.st_dev && device.st_ino == lun.st_ino)
			break;
	}
	if (n == 4 || (*seen & (1U << n)))
		return "lun";
	*seen |= 1U << n;
	if (!ufs_attr(dir, "ro", buf, sizeof(buf)) || strcmp(buf, "1"))
		return "ro";
	if (!ufs_attr(dir, "size", buf, sizeof(buf)) || strcmp(buf, sizes[n]) ||
	    !ufs_attr(dir, "queue/logical_block_size", buf, sizeof(buf)) || strcmp(buf, "4096"))
		return "geometry";
	if (!ufs_stats(dir, n ? NULL : disk))
		return "stats";
	if (n)
		return NULL;
	if (snprintf(disk->path, sizeof(disk->path), "/dev/%s", name) >= (int)sizeof(disk->path) ||
	    lstat(disk->path, &device) || !S_ISBLK(device.st_mode))
		return "node";
	disk->dev = device.st_rdev;
	snprintf(path, sizeof(path), "%u:%u", major(disk->dev), minor(disk->dev));
	return ufs_attr(dir, "dev", buf, sizeof(buf)) && !strcmp(buf, path) ? NULL : "dev";
}

static const char *ufs_inventory(struct ufs_disk *disk)
{
	struct stat host, bound;
	unsigned int seen = 0;
	const char *error = NULL;
	DIR *root;

	if (stat(UFS_HOST, &host) || stat(UFS_DRIVER, &bound) ||
	    host.st_dev != bound.st_dev || host.st_ino != bound.st_ino)
		return "host";
	root = opendir("/sys/block");
	if (!root)
		return "block";
	for (;;) {
		errno = 0;
		struct dirent *entry = readdir(root);
		if (!entry) {
			if (errno || seen != 15)
				error = "inventory";
			break;
		}
		const char *name = entry->d_name;
		if (!strcmp(name, ".") || !strcmp(name, ".."))
			continue;
		int fd = openat(dirfd(root), name, O_RDONLY | O_DIRECTORY);
		if (fd < 0) {
			error = "disk";
			break;
		}
		error = ufs_disk_info(fd, name, disk, &seen);
		close(fd);
		if (error)
			break;
	}
	closedir(root);
	return error;
}

static bool check_ufs(unsigned int step)
{
	static _Alignas(4096) unsigned char data[4096];
	static unsigned char baseline[4096];
	struct ufs_disk before = {0}, after = {0};
	struct stat st;
	const char *error = ufs_inventory(&before);

	/* Only initial discovery is asynchronous. */
	for (int i = 0; !step && error && i < 100; i++) {
		usleep(50000);
		error = ufs_inventory(&before);
	}
	if (error)
		goto fail;
#ifdef SHIBA_UFS_HIBERN8
	/* A task freeze does not suspend the host. */
#ifdef SHIBA_WLAN_COMPARE
	unsigned int cycles = 0;
#elif defined(SHIBA_RAM_KEY_WAKE)
	/* Both the timer control and the Power trial suspend the host. */
	unsigned int cycles = step;
#else
	unsigned int cycles = step ? step - 1 : 0;
#endif
	char count[16], expected[16];

	snprintf(expected, sizeof(expected), "%u", cycles);
	error = "hibern8";
	if (!ufs_attr(AT_FDCWD, UFS_HOST "/shiba_h8_cycles", count, sizeof(count)) ||
	    strcmp(count, expected))
		goto fail;
	dprintf(logfd, "<5>shiba-ram-init: h8 step=%u cycles=%u\n", step, cycles);
#endif
#ifdef SHIBA_UFS_DEVICE_SLEEP
	char mode[16];

	error = "power";
	if (!ufs_attr(AT_FDCWD, UFS_HOST "/attributes/current_power_mode", mode, sizeof(mode)) ||
	    strcmp(mode, "0x00000011"))
		goto fail;
	dprintf(logfd, "<5>shiba-ram-init: power step=%u mode=0x11\n", step);
#endif
	int fd = open(before.path, O_RDONLY | O_DIRECT | O_NOFOLLOW);
	error = "open";
	if (fd < 0)
		goto fail;
	if (!fstat(fd, &st) && S_ISBLK(st.st_mode) && st.st_rdev == before.dev) {
		error = "read";
		if (pread(fd, data, sizeof(data), 4096) == sizeof(data))
			error = NULL;
	}
	close(fd);
	if (error)
		goto fail;
	error = "header";
	if (memcmp(data, "EFI PART", 8) || (step && memcmp(data, baseline, sizeof(data))))
		goto fail;
	error = ufs_inventory(&after);
	if (error)
		goto fail;
	error = "delta";
	if (before.dev != after.dev || after.reads != before.reads + 1 ||
	    after.sectors != before.sectors + 8)
		goto fail;
	if (!step)
		memcpy(baseline, data, sizeof(data));
	dprintf(logfd, "<5>shiba-ram-init: ufs step=%u disks=4 ro=4 read=4096\n", step);
	return true;
fail:
	dprintf(logfd, "<5>shiba-ram-init: ufs failed step=%u stage=%s\n", step, error);
	return false;
}

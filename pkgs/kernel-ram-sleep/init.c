// SPDX-License-Identifier: GPL-2.0-only
/* This is the only userspace program in the Shiba RAM sleep image. */
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <time.h>
#include <unistd.h>

#define WAKES "/sys/kernel/shiba_ram_wakes"
#define TEST "/sys/power/pm_test"

static int logfd;

static bool read_attr(const char *path, const char *expected)
{
	char buf[128];
	int fd = open(path, O_RDONLY);
	ssize_t n;

	if (fd >= 0) {
		n = read(fd, buf, sizeof(buf));
		close(fd);
		if (n == (ssize_t)strlen(expected) && !memcmp(buf, expected, n))
			return true;
	}
	dprintf(logfd, "<5>shiba-ram-init: read mismatch %s\n", path);
	return false;
}

static bool write_attr(const char *path, const char *value)
{
	int fd = open(path, O_WRONLY);
	ssize_t n;

	if (fd >= 0) {
		n = write(fd, value, strlen(value));
		close(fd);
		if (n == (ssize_t)strlen(value))
			return true;
	}
	dprintf(logfd, "<5>shiba-ram-init: write failed %s\n", path);
	return false;
}

static long now_ms(void)
{
	struct timespec ts;

	if (clock_gettime(CLOCK_BOOTTIME, &ts))
		return -1;
	return ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static bool run(void)
{
	static const struct {
		const char *mode;
		const char *selected;
		const char *after;
	} stages[] = {
		{ "freezer", "none core processors platform devices [freezer]\n", "0\n" },
		{ "devices", "none core processors platform [devices] freezer\n", "0\n" },
		{ "platform", "none core processors [platform] devices freezer\n", "0\n" },
		{ "none", "[none] core processors platform devices freezer\n", "1\n" },
		{ "none", "[none] core processors platform devices freezer\n", "2\n" },
		{ "none", "[none] core processors platform devices freezer\n", "3\n" },
	};

	if (mount("sysfs", "/sys", "sysfs", MS_NOSUID | MS_NOEXEC | MS_NODEV, NULL))
		return false;
	for (int i = 0; i < 5 && !read_attr(WAKES, "0\n"); i++)
		sleep(1);
	if (!read_attr(WAKES, "0\n") || !read_attr("/sys/power/state", "freeze mem\n") ||
	    !read_attr("/sys/devices/system/cpu/online", "0-8\n") ||
	    !write_attr("/sys/power/pm_async", "0") ||
	    !read_attr("/sys/power/pm_async", "0\n"))
		return false;

	for (unsigned int i = 0; i < sizeof(stages) / sizeof(stages[0]); i++) {
		long start, elapsed;
		bool idle = !strcmp(stages[i].mode, "none");

		dprintf(logfd, "<5>shiba-ram-init: step=%u test=%s\n", i + 1, stages[i].mode);
		if (!read_attr(WAKES, i ? stages[i - 1].after : "0\n") ||
		    !write_attr(TEST, stages[i].mode) || !read_attr(TEST, stages[i].selected))
			return false;
		start = now_ms();
		if (start < 0 || !write_attr("/sys/power/state", "freeze"))
			return false;
		elapsed = now_ms() - start;
		dprintf(logfd, "<5>shiba-ram-init: step=%u elapsed_ms=%ld\n", i + 1, elapsed);
		if (elapsed < (idle ? 1900 : 4500) || elapsed > 8500 ||
		    !read_attr(WAKES, stages[i].after) ||
		    !read_attr("/sys/devices/system/cpu/online", "0-8\n"))
			return false;
	}
	return true;
}

int main(void)
{
	if (getpid() != 1)
		return 2;
	logfd = open("/dev/kmsg", O_WRONLY);
	if (logfd >= 0) {
		dprintf(logfd, "<5>shiba-ram-init: start\n");
		dprintf(logfd, "<5>shiba-ram-init: result=%s\n", run() ? "pass" : "fail");
	}
	sleep(1);
	reboot(RB_AUTOBOOT);
	for (;;)
		pause();
}

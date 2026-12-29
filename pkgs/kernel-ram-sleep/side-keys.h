/* SPDX-License-Identifier: GPL-2.0-only */
/* The isolated evdev checks share the core watchdog and the same three inputs. */
#if !defined(SHIBA_CORE_WATCHDOG) || !defined(SHIBA_PINCTRL) || \
    defined(SHIBA_WLAN_TEST) || defined(SHIBA_WLAN_COMPARE)
#error "RAM side keys require pinctrl and watchdog without WLAN"
#endif
#if defined(SHIBA_UFS) && (!defined(SHIBA_RAM_KEY_WAKE) || \
    !defined(SHIBA_UFS_HIBERN8) || !defined(SHIBA_UFS_DEVICE_SLEEP))
#error "RAM side keys with UFS require Power wake and UFS device sleep"
#endif

#include <linux/input.h>
#include <poll.h>
#include <sys/ioctl.h>

#define KEYS_DEVICE "/sys/bus/platform/drivers/gpio-keys/gpio_keys"
#define KEYS_WAKEUP KEYS_DEVICE "/power/wakeup"
#define KEY_WINDOW_MS 30000
#define START_WAIT_MS 180000

#ifdef SHIBA_RAM_TOUCH_POWER_WAKE
#if !defined(SHIBA_RAM_TOUCH_INPUT) || !defined(SHIBA_RAM_KEY_WAKE)
#error "Touch after Power wake requires Goodix input and the Power wake profile"
#endif
#elif defined(SHIBA_RAM_SPI_HOST)
#define SHIBA_RAM_TWO_TIMERS 1
#endif

#ifndef SHIBA_RAM_TWO_TIMERS
/* No data is consumed until the caller checks the complete event stream.
 * A slow operator can never extend the absolute deadline by pressing a key.
 */
static bool wait_for_key(int fd, int watchdog, long start)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };

	for (int i = 0; i < 12; i++) {
		long left = start + START_WAIT_MS - now_ms();
		int ret;

		if (left <= 0 || left > START_WAIT_MS)
			return false;
		ret = poll(&p, 1, left > 15000 ? 15000 : left);
		if (ret)
			return ret == 1 && p.revents == POLLIN &&
			       now_ms() - start < START_WAIT_MS;
		if (i == 11 || write(watchdog, ".", 1) != 1 || time_left() < 58)
			return false;
	}
	return false;
}
#endif

static const unsigned short side_keys[] = { KEY_VOLUMEUP, KEY_VOLUMEDOWN, KEY_POWER };

/* gpio_keys_shutdown() also invokes its suspend callback. Do not ask the
 * runtime-only IRQ chip to program a wake mask, even during reboot.
 */
static bool keys_runtime_only(const char *path)
{
	char state[16] = {};
	int fd = open(path, O_RDONLY);

	if (fd < 0)
		return false;
	ssize_t n = read(fd, state, sizeof(state) - 1);
	close(fd);
	if (n < 1)
		return false;
	if (!strcmp(state, "\n") || !strcmp(state, "disabled\n"))
		return true;
	return !strcmp(state, "enabled\n") && write_attr(path, "disabled\n") &&
	       read_attr(path, "disabled\n");
}

static bool keys_released(const unsigned char *caps, const unsigned char *down)
{
	unsigned char expected[KEY_CNT / 8] = {};

	for (size_t i = 0; i < sizeof(side_keys) / sizeof(side_keys[0]); i++) {
		unsigned int key = side_keys[i];

		expected[key / 8] |= 1U << (key % 8);
	}
	for (size_t i = 0; i < sizeof(expected); i++)
		if (down[i] || caps[i] != expected[i])
			return false;
	return true;
}

#ifdef SHIBA_RAM_TOUCH_INPUT
#include "touch-input.h"
#else
/* This profile builds exactly one input device. Match the event node
 * through the bound platform driver before opening it on devtmpfs.
 */
static int keys_open(void)
{
	struct stat bound, event, node;
	unsigned char caps[KEY_CNT / 8] = {}, down[KEY_CNT / 8] = {};
	int fd;

	if (stat(KEYS_DEVICE "/input/input0/event0", &bound) ||
	    stat("/sys/class/input/event0", &event) ||
	    bound.st_dev != event.st_dev || bound.st_ino != event.st_ino ||
	    !access("/sys/class/input/event1", F_OK))
		return -1;
	fd = open("/dev/input/event0", O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
	if (fd < 0)
		return -1;
	if (fstat(fd, &node) || !S_ISCHR(node.st_mode) ||
	    ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(caps)), caps) < 16 ||
	    ioctl(fd, EVIOCGKEY(sizeof(down)), down) < 16 || !keys_released(caps, down)) {
		close(fd);
		return -1;
	}
	return fd;
}
#endif

#ifdef SHIBA_RAM_KEY_WAKE
#include "power-wake.h"
#else
/* Require one press and release per key, each in its own report.
 * Neither unrelated input nor a partial sequence extends the deadline.
 */
static bool keys_capture(int fd, long start)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	unsigned int transitions = 0;
	bool pending = false;

	while (transitions < 2 * sizeof(side_keys) / sizeof(side_keys[0])) {
		struct input_event event;
		long current = now_ms();

		if (current < start || current - start >= KEY_WINDOW_MS ||
		    poll(&p, 1, KEY_WINDOW_MS - (current - start)) != 1 ||
		    p.revents != POLLIN || read(fd, &event, sizeof(event)) != sizeof(event))
			return false;
		current = now_ms();
		if (current < start || current - start >= KEY_WINDOW_MS)
			return false;
		if (!pending) {
			if (event.type != EV_KEY || event.code != side_keys[transitions / 2] ||
			    event.value != 1 - (int)(transitions % 2))
				return false;
			pending = true;
		} else {
			if (event.type != EV_SYN || event.code != SYN_REPORT)
				return false;
			dprintf(logfd, "<5>shiba-ram-init: key code=%u value=%u\n",
				side_keys[transitions / 2], 1 - transitions % 2);
			transitions++;
			pending = false;
		}
	}
	return true;
}

static bool check_side_keys(int watchdog)
{
	if (!keys_runtime_only(KEYS_WAKEUP))
		return false;
	int fd = keys_open();

	if (fd < 0)
		return false;
	long start = now_ms();
	dprintf(logfd, "<5>shiba-ram-init: keys ready\n");
	bool ok = start >= 0 && start < 12000 && wait_for_key(fd, watchdog, start);

	start = now_ms();
	ok = ok && start >= 0 && write(watchdog, ".", 1) == 1 &&
	     time_left() >= 58 && keys_capture(fd, start);
	close(fd);
	long elapsed = now_ms() - start;
	if (!ok || elapsed < 0 || elapsed >= KEY_WINDOW_MS || time_left() < 26 ||
	    !read_attr(WDT "state", "active\n") || !read_attr(WAKES, "0\n") ||
	    !read_attr("/sys/devices/system/cpu/online", "0-8\n") || !check_pins(PIN_DRIVER, 1))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: keys done elapsed_ms=%ld wakes=0\n", elapsed);
	return true;
}
#endif

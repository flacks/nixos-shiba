/* SPDX-License-Identifier: GPL-2.0-only */
/* Exercise the normal Goodix evdev interface across both wakes. */
#include <sys/sysmacros.h>

#define TOUCH_NAME "Goodix Berlin Capacitive TouchScreen"
#define TOUCH_SLOTS 10
#ifdef SHIBA_RAM_TOUCH_POWER_WAKE
/* The Power fallback takes up to 22 seconds from this watchdog interval. */
#define TOUCH_WINDOW_MS 15000
#define TOUCH_READY_BEFORE_MS 230000
#define TOUCH_MIN_WATCHDOG 30
#else
#define TOUCH_WINDOW_MS 35000
#define TOUCH_READY_BEFORE_MS 16000
#define TOUCH_MIN_WATCHDOG 45
#endif

static int input_keys = -1, input_touch = -1;

/* Check both the evdev parent and the open character device. Event
 * numbers depend on probe order. Keep the same file descriptions across PM.
 */
static bool input_pair(unsigned int step)
{
	struct stat keys;
	bool found_touch = false, found_keys = false, ok = false;
	DIR *dir;

	if (stat(KEYS_DEVICE, &keys))
		return false;
	dir = opendir("/sys/class/input");
	if (!dir)
		return false;
	for (;;) {
		char path[64];
		struct stat node, event;
		int *fd;
		bool *found;

		errno = 0;
		struct dirent *entry = readdir(dir);
		if (!entry) {
			ok = !errno && found_touch && found_keys;
			break;
		}
		const char *name = entry->d_name;
		if (strncmp(name, "event", 5))
			continue;
		if (!name[5] || strlen(name) >= 24 || name[5 + strspn(name + 5, "0123456789")] ||
		    fstatat(dirfd(dir), name, &event, 0))
			break;
		int n = snprintf(path, sizeof(path), "%s/device/device", name);
		if (n < 0 || (size_t)n >= sizeof(path))
			break;
		if (same_spi_node(&touch_spi, dirfd(dir), path)) {
			fd = &input_touch;
			found = &found_touch;
		} else if (same_spi_node(&keys, dirfd(dir), path)) {
			fd = &input_keys;
			found = &found_keys;
		} else {
			break;
		}
		if (*found)
			break;
		*found = true;
		if (!step && *fd < 0) {
			n = snprintf(path, sizeof(path), "/dev/input/%s", name);
			if (n < 0 || (size_t)n >= sizeof(path))
				break;
			*fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
		}
		if (*fd < 0 || fstat(*fd, &node) || !S_ISCHR(node.st_mode))
			break;
		snprintf(path, sizeof(path), "/sys/dev/char/%u:%u", major(node.st_rdev),
			 minor(node.st_rdev));
		if (!same_spi_node(&event, AT_FDCWD, path))
			break;
	}
	closedir(dir);
	return ok;
}

static bool touch_devices(unsigned int step)
{
	unsigned char caps[KEY_CNT / 8] = {}, down[KEY_CNT / 8] = {};
	unsigned char axes[ABS_CNT / 8] = {};
	const unsigned int required[] = {
		ABS_MT_SLOT, ABS_MT_TRACKING_ID, ABS_MT_POSITION_X, ABS_MT_POSITION_Y,
	};
	char name[sizeof(TOUCH_NAME) + 1] = {};

	/* The driver's sysfs link can precede registration of its input device. */
	for (int i = 0; !input_pair(step); i++) {
		if (step || i >= 200)
			return false;
		usleep(10000);
	}
	struct pollfd p = { .fd = input_keys, .events = POLLIN };
	if (poll(&p, 1, 0) ||
	    ioctl(input_keys, EVIOCGBIT(EV_KEY, sizeof(caps)), caps) != sizeof(caps) ||
	    ioctl(input_keys, EVIOCGKEY(sizeof(down)), down) != sizeof(down) ||
	    !keys_released(caps, down))
		return false;
	if (ioctl(input_touch, EVIOCGNAME(sizeof(name)), name) != sizeof(TOUCH_NAME) ||
	    strcmp(name, TOUCH_NAME) ||
	    ioctl(input_touch, EVIOCGBIT(EV_KEY, sizeof(caps)), caps) != sizeof(caps) ||
	    !(caps[BTN_TOUCH / 8] & (1U << (BTN_TOUCH % 8))) ||
	    ioctl(input_touch, EVIOCGBIT(EV_ABS, sizeof(axes)), axes) != sizeof(axes))
		return false;
	for (size_t i = 0; i < sizeof(required) / sizeof(required[0]); i++)
		if (!(axes[required[i] / 8] & (1U << (required[i] % 8))))
			return false;
	return true;
}

static bool touch_idle(int fd, int quiet_ms)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	int slots[TOUCH_SLOTS + 1] = { ABS_MT_TRACKING_ID };
	unsigned char down[KEY_CNT / 8] = {};
	struct input_absinfo slot;

	/* Check the queue before EVIOCGKEY, which flushes pending key events. */
	if (poll(&p, 1, quiet_ms) || ioctl(fd, EVIOCGABS(ABS_MT_SLOT), &slot) ||
	    slot.minimum || slot.maximum != TOUCH_SLOTS - 1 ||
	    slot.value < 0 || slot.value >= TOUCH_SLOTS ||
	    ioctl(fd, EVIOCGMTSLOTS(sizeof(slots)), slots) ||
	    ioctl(fd, EVIOCGKEY(sizeof(down)), down) != sizeof(down) ||
	    (down[BTN_TOUCH / 8] & (1U << (BTN_TOUCH % 8))) || poll(&p, 1, 0))
		return false;
	for (int i = 1; i <= TOUCH_SLOTS; i++)
		if (slots[i] != -1)
			return false;
	return true;
}

/* The input core omits the initial slot when it has not changed. A
 * single finger cannot switch slots after its tracking ID is assigned.
 */
static unsigned int touch_capture(int fd, long start)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	bool tracking = false, button = false, pending = false;
	unsigned int reports = 0;

	for (unsigned int i = 0; i < 4096 && reports < 256; i++) {
		struct input_event e;
		long now = now_ms();

		if (now < start || now - start >= TOUCH_WINDOW_MS ||
		    poll(&p, 1, TOUCH_WINDOW_MS - (now - start)) != 1 ||
		    p.revents != POLLIN || read(fd, &e, sizeof(e)) != sizeof(e))
			return 0;
		now = now_ms();
		if (now < start || now - start >= TOUCH_WINDOW_MS)
			return 0;
		if (e.type == EV_SYN) {
			if (e.code != SYN_REPORT || !pending || button != tracking ||
			    (!tracking && !reports))
				return 0;
			reports++;
			if (!tracking)
				return reports;
			pending = false;
			continue;
		}
		if (e.type == EV_KEY) {
			if (e.code != BTN_TOUCH || e.value != tracking || button == tracking)
				return 0;
			button = tracking;
		} else if (e.type != EV_ABS) {
			return 0;
		} else if (e.code == ABS_MT_SLOT) {
			if (reports || pending || e.value < 0 || e.value >= TOUCH_SLOTS)
				return 0;
		} else if (e.code == ABS_MT_TRACKING_ID) {
			if (e.value == -1 && reports && tracking)
				tracking = false;
			else if (e.value >= 0 && e.value <= 65535 && !reports && !tracking)
				tracking = true;
			else
				return 0;
		} else if (!tracking ||
			   (e.code != ABS_MT_POSITION_X && e.code != ABS_MT_POSITION_Y &&
			    e.code != ABS_MT_TOUCH_MAJOR && e.code != ABS_X && e.code != ABS_Y)) {
			return 0;
		}
		pending = true;
	}
	return 0;
}

static bool touch_checkpoint(unsigned int step)
{
	if (step > 2 || !touch_idle(input_touch, step == 2 ? 100 : 0))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: input step=%u goodix=1 keys=1\n", step);
	if (step != 2)
		return true;

	long start = now_ms();
	if (start < 0 || start >= TOUCH_READY_BEFORE_MS || time_left() < TOUCH_MIN_WATCHDOG)
		return false;
	dprintf(logfd, "<5>shiba-ram-init: input ready step=2\n");
	unsigned int reports = touch_capture(input_touch, start);
	if (!reports || !touch_idle(input_touch, 0))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: input tap reports=%u press=1 release=1\n", reports);
	return true;
}

static bool touch_unbind(void)
{
	char binding[96], device[96], driver[96];
	struct stat st;

	if (input_touch >= 0)
		close(input_touch);
	if (input_keys >= 0)
		close(input_keys);
	/* Also covers setup failures before the first inventory. */
	if (stat(SPI_BOUND, &st) || !S_ISDIR(st.st_mode) ||
	    !same_spi_node(&st, AT_FDCWD, SPI_PARENT) ||
	    !spi_inventory("/sys/class/spi_master", &st, touch_target[0] ? 2 : 0))
		return false;
	snprintf(binding, sizeof(binding), SPI_DRIVER "/%s", touch_target);
	snprintf(device, sizeof(device), "/sys/bus/spi/devices/%s", touch_target);
	snprintf(driver, sizeof(driver), "/sys/bus/spi/devices/%s/driver", touch_target);
	if (!write_attr(SPI_DRIVER "/unbind", touch_target) ||
	    !same_spi_node(&touch_spi, AT_FDCWD, device) ||
	    !lstat(binding, &st) || errno != ENOENT || !lstat(driver, &st) || errno != ENOENT ||
	    !read_attr(ACPM_ID, "off\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: input unbound\n");
	return true;
}

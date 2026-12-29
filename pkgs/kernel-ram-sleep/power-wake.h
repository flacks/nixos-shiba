// SPDX-License-Identifier: GPL-2.0-only
/* Two suspend-to-idle attempts. The start button is a runtime event only. */
#define KEY_IRQ "/sys/kernel/shiba_ram_key_irq"
#define PM_IRQ "/sys/power/pm_wakeup_irq"

static bool no_key_pending(int fd)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	unsigned char down[KEY_CNT / 8] = {};

	if (poll(&p, 1, 0) || ioctl(fd, EVIOCGKEY(sizeof(down)), down) != sizeof(down))
		return false;
	for (size_t i = 0; i < sizeof(down); i++)
		if (down[i])
			return false;
	return true;
}

#ifndef SHIBA_RAM_TWO_TIMERS
/* A suspended gpio-key can report the initial press and a quick release
 * together on resume. Require the final SYN_REPORT in either case.
 */
static bool key_pair(int fd, int key, long start)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	bool synced = false;
	int count = 0;

	for (;;) {
		struct input_event e;
		long now = now_ms();

		if (now < start || now - start >= 2000 ||
		    poll(&p, 1, 2000 - (now - start)) != 1 || p.revents != POLLIN ||
		    read(fd, &e, sizeof(e)) != sizeof(e))
			return false;
		if (e.type == EV_SYN && e.code == SYN_REPORT) {
			if (count == 2)
				return now_ms() - start < 2000 && !poll(&p, 1, 0);
			if (!count || synced)
				return false;
			synced = true;
		} else if (e.type == EV_KEY && e.code == key && count < 2 &&
			   e.value == 1 - count &&
			   (!count || synced || key == KEY_POWER)) {
			count++;
		} else {
			return false;
		}
	}
}

static bool start_button(int fd, int watchdog)
{
	long start = now_ms();

	dprintf(logfd, "<5>shiba-ram-init: start ready\n");
	if (start < 0 || !wait_for_key(fd, watchdog, start) ||
	    !key_pair(fd, KEY_VOLUMEUP, now_ms()) || !no_key_pending(fd))
		return false;
	long elapsed = now_ms() - start;
	if (elapsed <= 0 || elapsed >= START_WAIT_MS)
		return false;
	dprintf(logfd, "<5>shiba-ram-init: start released elapsed_ms=%ld\n", elapsed);
	return true;
}
#endif

static bool key_sleep(int fd, int watchdog, int step)
{
#ifdef SHIBA_RAM_TWO_TIMERS
	bool power = false;
#else
	bool power = step == 2;
#endif

#ifdef SHIBA_RAM_TOUCH_POWER_WAKE
	/* A contact during the Volume Up wait must not survive into suspend. */
	if (!touch_idle(input_touch, 0))
		return false;
#endif
	if (!no_key_pending(fd) || !read_attr(WAKES, step == 2 ? "1\n" : "0\n") ||
	    !read_attr(KEY_IRQ, "0\n") ||
	    !read_attr(KEYS_WAKEUP, power ? "enabled\n" : "disabled\n") ||
	    !read_attr(TEST, "[none] core processors platform devices freezer\n"))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: step=%d test=none\n", step);
	if (write(watchdog, ".", 1) != 1)
		return false;
	int before = time_left();
	if (before < 58 || before > 60)
		return false;
	if (power)
		dprintf(logfd, "<5>shiba-ram-init: power ready\n");
	long start = now_ms();
	if (start < 0 || start >= (power ? 200000 : 12000) ||
	    !write_attr("/sys/power/state", "freeze"))
		return false;
	long elapsed = now_ms() - start;
	dprintf(logfd, "<5>shiba-ram-init: step=%d elapsed_ms=%ld\n", step, elapsed);
	int after = time_left();
	dprintf(logfd, "<5>shiba-ram-init: watchdog step=%d before=%d after=%d\n",
		step, before, after);
	if (elapsed < (power ? 1 : 1900) || elapsed > (power ? 25000 : 8500) ||
	    after < (power ? 30 : 45) || after > before ||
	    (before - after) * 1000L < elapsed - 1100 ||
	    (before - after) * 1000L > elapsed + 1100 ||
	    !read_attr(WDT "state", "active\n") ||
	    !read_attr(WAKES, step == 2 ? "2\n" : "1\n") ||
	    !read_attr("/sys/devices/system/cpu/online", "0-8\n") ||
	    !check_pins(PIN_DRIVER, step))
		return false;
#ifdef SHIBA_UFS
	if (!check_ufs(step))
		return false;
#endif
#ifdef SHIBA_RAM_DISPLAY
	if (!check_display(step))
		return false;
#endif
#ifdef SHIBA_RAM_SPI_HOST
	/* On Power wake, defer the inventory until the key pair is consumed. */
	if (!power && (!check_spi_host(step) || !read_attr(KEY_IRQ, "0\n") || !no_key_pending(fd)))
		return false;
#endif
#ifdef SHIBA_RAM_USB_TOUCH_WAKE
	/* Check the link before starting the operator wait. On Power wake
	 * consume both input events before waiting on the USB host.
	 */
	if (!power && (!check_udc(step) || !check_tcpm(step) || time_left() < 30 ||
		       !no_key_pending(fd)))
		return false;
#endif
	return true;
}

#ifndef SHIBA_RAM_TWO_TIMERS
static bool check_power_irq(void)
{
	char line[12] = {};
	int fd = open(KEY_IRQ, O_RDONLY);

	if (fd < 0)
		return false;
	ssize_t n = read(fd, line, sizeof(line) - 1);
	close(fd);
	if (n < 2 || line[0] == '0' || line[n - 1] != '\n' ||
	    strspn(line, "0123456789") != (size_t)n - 1 || !read_attr(PM_IRQ, line))
		return false;
	line[n - 1] = 0;
	dprintf(logfd, "<5>shiba-ram-init: power done irq=%s press=1 release=1\n", line);
	return true;
}
#endif

static bool check_side_keys(int watchdog)
{
	if (!keys_runtime_only(KEYS_WAKEUP))
		return false;
#ifdef SHIBA_RAM_TOUCH_INPUT
	int fd = input_keys;
#else
	int fd = keys_open();
#endif

	if (fd < 0)
		return false;
#ifdef SHIBA_RAM_TWO_TIMERS
	/* Keep gpio-keys in runtime-only mode across both timer wakes. */
	bool ok = key_sleep(fd, watchdog, 1) && key_sleep(fd, watchdog, 2);
#else
	bool ok = key_sleep(fd, watchdog, 1) && start_button(fd, watchdog) &&
		  write_attr(KEYS_WAKEUP, "enabled\n") && key_sleep(fd, watchdog, 2);

	/* Disable wake even if arming or the second suspend failed. */
	ok = keys_runtime_only(KEYS_WAKEUP) && ok && key_pair(fd, KEY_POWER, now_ms()) &&
	     no_key_pending(fd) && check_power_irq();
#ifdef SHIBA_RAM_TOUCH_POWER_WAKE
	ok = ok && check_spi_host(2) && no_key_pending(fd);
#ifdef SHIBA_RAM_USB_TOUCH_WAKE
	ok = ok && check_udc(2) && check_tcpm(2) && no_key_pending(fd);
#endif
#endif
#endif
#ifndef SHIBA_RAM_TOUCH_INPUT
	close(fd);
#endif
#if defined(SHIBA_RAM_DISPLAY) && !defined(SHIBA_RAM_SPI_HOST)
	if (ok)
		sleep(6); /* Leave the final frame visible before the automatic restart. */
#endif
	return ok;
}

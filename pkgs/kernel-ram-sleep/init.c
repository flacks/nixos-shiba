// SPDX-License-Identifier: GPL-2.0-only
/* PID 1 for the Shiba RAM sleep image. */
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

#ifdef SHIBA_PINCTRL
#include "pinctrl.h"
#endif
#ifdef SHIBA_UFS
#include "ufs.h"
#endif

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

#ifdef SHIBA_WLAN_STATION
#include "station.h"
#endif
#ifdef SHIBA_WLAN_TEST
#include "wlan.h"
#endif

#ifdef SHIBA_CORE_WATCHDOG
#define WDT "/sys/class/watchdog/watchdog0/"

#ifdef SHIBA_RAM_USB_RNDIS
static bool rndis_stdio(void);
#endif

static int acquire_watchdog(void)
{
	if (mount("devtmpfs", "/dev", "devtmpfs", MS_NOSUID | MS_NOEXEC, NULL))
		return -1;
#ifdef SHIBA_RAM_USB_RNDIS
	/* Reserve 0..2 before the watchdog can take a missing console fd. */
	if (!rndis_stdio())
		return -1;
#endif
	if (!read_attr(WDT "identity", "S3C2410 Watchdog\n") ||
	    !read_attr(WDT "timeout", "60\n") || !read_attr(WDT "nowayout", "1\n") ||
	    !read_attr(WDT "state", "inactive\n") || !access("/dev/watchdog1", F_OK))
		return -1;
	/* Own it until reboot. Only reload between stages. */
	return open("/dev/watchdog0", O_WRONLY | O_CLOEXEC);
}

static int time_left(void)
{
	char buf[4];
	int fd = open(WDT "timeleft", O_RDONLY);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = read(fd, buf, sizeof(buf));
	close(fd);
	if (n != 3 || buf[2] != '\n' || buf[0] < '0' || buf[0] > '9' ||
	    buf[1] < '0' || buf[1] > '9')
		return -1;
	return (buf[0] - '0') * 10 + (buf[1] - '0');
}
#endif

#ifdef SHIBA_WLAN_COMPARE
#define FREEZE_TIMEOUT "/sys/power/pm_freeze_timeout"

/* Freeze tasks only after the station, client and link have all stopped.
 * Each fresh watchdog interval covers one freeze and the following join.
 */
static bool compare_thaw(unsigned int cycle)
{
	long start, elapsed;
	bool thawed;

	if (!read_attr(FREEZE_TIMEOUT, "20000\n") ||
	    !write_attr(FREEZE_TIMEOUT, "2000\n"))
		return false;
	start = now_ms();
	thawed = start >= 0 && write_attr(WLAN_PORT "/freezer_test", "freeze\n");
	elapsed = now_ms() - start;
	if (!write_attr(FREEZE_TIMEOUT, "20000\n") || !thawed ||
	    !read_attr(FREEZE_TIMEOUT, "20000\n") ||
	    elapsed < 5700 || elapsed > 8500)
		return false;
	dprintf(logfd, "<5>shiba-ram-init: compare thaw=%u elapsed_ms=%llu\n",
		cycle, (unsigned long long)elapsed);
	return read_attr(WAKES, "0\n") &&
	       read_attr("/sys/devices/system/cpu/online", "0-8\n") &&
	       check_pins(PIN_DRIVER, cycle) && check_ufs(cycle);
}
#endif

#if defined(SHIBA_WLAN_INTERLEAVE) && (!defined(SHIBA_WLAN_REPEAT) || \
    !defined(SHIBA_WLAN_STATION) || defined(SHIBA_WLAN_COMPARE) || defined(SHIBA_WLAN_SPARE))
#error "Interleaved timer wakes require the repeated station profile without task-only comparisons"
#endif

#ifdef SHIBA_WLAN_REPEAT
static bool guarded_wlan(int watchdog, unsigned int cycle)
{
	if (!read_attr(WDT "state", "active\n") ||
	    write(watchdog, ".", 1) != 1)
		return false;
	int before = time_left();

	if (before < 58 || before > 60)
		return false;
#ifdef SHIBA_WLAN_COMPARE
	if (!compare_thaw(cycle - 1))
		return false;
#endif
	if (cycle > 1)
		dprintf(logfd, "<5>shiba-ram-init: repeat cycle=%u\n", cycle);
	return check_wlan(cycle);
}
#endif

#ifdef SHIBA_RAM_DISPLAY
#include "display.h"
#endif
#ifdef SHIBA_RAM_SPI_HOST
#include "spi-host.h"
#endif
#ifdef SHIBA_RAM_SIDE_KEYS
#include "side-keys.h"
#endif
#ifdef SHIBA_RAM_USB_UDC
#include "usb-udc.h"
#endif
#ifdef SHIBA_RAM_USB_RNDIS
#include "usb-ssh.h"
#endif
#ifdef SHIBA_RAM_USB_TCPM
#include "usb-tcpm.h"
#endif
#ifdef SHIBA_RAM_USB_REPLUG
#include "usb-replug.h"
#endif

static bool run(void)
{
#ifdef SHIBA_WLAN_REPEAT
	unsigned int next_cycle = 2;
#endif
#if !defined(SHIBA_WLAN_COMPARE) && !defined(SHIBA_RAM_SIDE_KEYS)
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
#endif

	if (mount("sysfs", "/sys", "sysfs", MS_NOSUID | MS_NOEXEC | MS_NODEV, NULL))
		return false;
	for (int i = 0; i < 5 && !read_attr(WAKES, "0\n"); i++)
		sleep(1);
	if (!read_attr(WAKES, "0\n") ||
#if !defined(SHIBA_WLAN_COMPARE) && (!defined(SHIBA_RAM_SIDE_KEYS) || defined(SHIBA_RAM_KEY_WAKE))
	    !read_attr("/sys/power/state", "freeze mem\n") ||
#endif
	    !read_attr("/sys/devices/system/cpu/online", "0-8\n"))
		return false;
#if !defined(SHIBA_RAM_SIDE_KEYS) || defined(SHIBA_RAM_KEY_WAKE)
	if (!write_attr("/sys/power/pm_async", "0") || !read_attr("/sys/power/pm_async", "0\n"))
		return false;
#endif

#ifdef SHIBA_CORE_WATCHDOG
	int watchdog = acquire_watchdog();

	if (watchdog < 0 || !read_attr(WDT "state", "active\n"))
		return false;
#endif
#ifdef SHIBA_PINCTRL
	if (!check_pins(PIN_DRIVER, 0))
		return false;
#endif
#ifdef SHIBA_UFS
	if (!check_ufs(0))
		return false;
#endif
#ifdef SHIBA_RAM_USB_RNDIS
	if (!rndis_host_key() || !rndis_start())
		return false;
#endif
#ifdef SHIBA_RAM_USB_UDC
	if (!check_udc(0))
		return false;
#endif
#ifdef SHIBA_RAM_USB_TCPM
	if (!check_tcpm(0))
		return false;
#endif
#ifdef SHIBA_RAM_DISPLAY
	if (!check_display(0))
		return false;
#endif
#ifdef SHIBA_RAM_SPI_HOST
	if (!check_spi_host(0))
		return false;
#endif
#ifdef SHIBA_RAM_SIDE_KEYS
	return check_side_keys(watchdog);
#endif
#ifdef SHIBA_WLAN_STATION
	if (mount("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL))
		return false;
#endif
#ifdef SHIBA_WLAN_COMPARE
	if (!compare_sockets(0))
		return false;
#endif
#ifdef SHIBA_WLAN_INTERLEAVE
	dprintf(logfd, "<5>shiba-ram-init: interleave\n");
	if (!guarded_wlan(watchdog, 1))
		return false;
#elif defined(SHIBA_WLAN_TEST)
	if (!check_wlan(1))
		return false;
#endif
#if !defined(SHIBA_WLAN_COMPARE) && !defined(SHIBA_RAM_SIDE_KEYS)
	for (unsigned int i = 0; i < sizeof(stages) / sizeof(stages[0]); i++) {
		long start, elapsed;
		bool idle = !strcmp(stages[i].mode, "none");

		dprintf(logfd, "<5>shiba-ram-init: step=%u test=%s\n", i + 1, stages[i].mode);
		if (!read_attr(WAKES, i ? stages[i - 1].after : "0\n") ||
		    !write_attr(TEST, stages[i].mode) || !read_attr(TEST, stages[i].selected))
			return false;
#ifdef SHIBA_CORE_WATCHDOG
		int before, after;

		if (write(watchdog, ".", 1) != 1)
			return false;
		before = time_left();
		if (before < 58 || before > 60)
			return false;
#endif
		start = now_ms();
		if (start < 0 || !write_attr("/sys/power/state", "freeze"))
			return false;
		elapsed = now_ms() - start;
		dprintf(logfd, "<5>shiba-ram-init: step=%u elapsed_ms=%ld\n", i + 1, elapsed);
#ifdef SHIBA_CORE_WATCHDOG
		after = time_left();
		dprintf(logfd, "<5>shiba-ram-init: watchdog step=%u before=%d after=%d\n",
			i + 1, before, after);
		if (after < 45 || after >= before ||
		    (before - after) * 1000L < elapsed - 1100 ||
		    (before - after) * 1000L > elapsed + 1100 ||
		    !read_attr(WDT "state", "active\n"))
			return false;
#endif
#ifdef SHIBA_PINCTRL
		if (!check_pins(PIN_DRIVER, i + 1))
			return false;
#endif
#ifdef SHIBA_UFS
		if (!check_ufs(i + 1))
			return false;
#endif
#ifdef SHIBA_RAM_USB_MANAGED
		/* The physical replug adds one transfer between the freezer
		 * and the first device PM control. Preserve the PM step numbers.
		 */
		if (!check_udc(i ? i + 2 : 1))
			return false;
		if (!i) {
			if (!check_tcpm(1))
				return false;
		} else {
			if (!replug_connected(tcpm_irq, tcpm_cc, NULL))
				return false;
			dprintf(logfd, "<5>shiba-ram-init: tcpm step=%u managed=1 irq=%u cc=0x%02x\n",
				i + 1, tcpm_irq, tcpm_cc);
		}
#else
#ifdef SHIBA_RAM_USB_UDC
		if (!check_udc(i + 1))
			return false;
#endif
#ifdef SHIBA_RAM_USB_TCPM
		if (!check_tcpm(i + 1))
			return false;
#endif
#endif
		if (elapsed < (idle ? 1900 : 4500) || elapsed > 8500 ||
		    !read_attr(WAKES, stages[i].after) ||
		    !read_attr("/sys/devices/system/cpu/online", "0-8\n"))
			return false;
#ifdef SHIBA_RAM_USB_MANAGED
		if (!i && !check_replug(watchdog, tcpm_irq, tcpm_cc))
			return false;
#endif
#ifdef SHIBA_WLAN_INTERLEAVE
		/* Only real timer wakes earn a restart. Stop the link again
		 * before advancing to the next suspend attempt.
		 */
		if (idle && !guarded_wlan(watchdog, next_cycle++))
			return false;
#endif
	}
#endif
#if defined(SHIBA_RAM_USB_REPLUG) && !defined(SHIBA_RAM_USB_MANAGED)
	if (!check_replug(watchdog, tcpm_irq, tcpm_cc))
		return false;
#endif
#ifdef SHIBA_WLAN_REPEAT
#ifndef SHIBA_WLAN_COMPARE
	/* The last suspend stage already checked WAKES. The host checks
	 * the completed wakes after the sysfs window closes.
	 */
#endif
	for (; next_cycle <= WLAN_CYCLES; next_cycle++) {
		if (!guarded_wlan(watchdog, next_cycle))
			return false;
	}
#ifdef SHIBA_WLAN_COMPARE
	if (!compare_sockets(WLAN_CYCLES + 1) || !read_attr(WAKES, "0\n"))
		return false;
#endif
#elif defined(SHIBA_WLAN_RESTART)
	if (!check_wlan(2))
		return false;
#endif
	return true;
}

#ifdef SHIBA_RAM_USB_RNDIS
int main(int argc, char **argv)
{
	if (getpid() != 1)
		return rndis_command(argc, argv);
#else
int main(void)
{
	if (getpid() != 1)
		return 2;
#endif
	logfd = open("/dev/kmsg", O_WRONLY);
	if (logfd >= 0) {
		dprintf(logfd, "<5>shiba-ram-init: start\n");
		bool ok = run();

#ifdef SHIBA_RAM_TOUCH_INPUT
		/* Always release the bound device, including after a failed tap. */
		ok = touch_unbind() && ok;
#endif
		dprintf(logfd, "<5>shiba-ram-init: result=%s\n", ok ? "pass" : "fail");
	}
	sleep(1);
	reboot(RB_AUTOBOOT);
	for (;;)
		pause();
}

/* SPDX-License-Identifier: GPL-2.0-only */
/* Keep the inherited attachment through all six suspend stages. */
#if !defined(SHIBA_RAM_USB_UDC) || !defined(SHIBA_RAM_USB_RNDIS)
#error "TCPM handoff requires the RNDIS test"
#endif

#include <limits.h>
#include <stdlib.h>

#define TCPM_BUS "/sys/bus/i2c/devices/i2c-20"
#define TCPM "/sys/bus/i2c/devices/20-0025"
#define TCPM_CC1 "cc=0x13 power=0x0d detect=1 present=1\n"
#define TCPM_CC2 "cc=0x1c power=0x0d detect=1 present=1\n"

static bool tcpm_line(const char *path, char *buf, size_t size)
{
	int fd = open(path, O_RDONLY);

	if (fd < 0)
		return false;
	ssize_t n = read(fd, buf, size);
	close(fd);
	if (n <= 0 || (size_t)n >= size || memchr(buf, 0, n))
		return false;
	buf[n] = 0;
	return true;
}

static bool tcpm_irq_owner(unsigned int irq)
{
	static const struct {
		const char *name, *value;
	} attrs[] = {
		{ "hwirq", "3\n" },
		{ "chip_name", "gpa8\n" },
		{ "actions", "shiba-max77759-alert\n" },
	};
	char path[128];

	for (size_t i = 0; i < sizeof(attrs) / sizeof(attrs[0]); i++) {
		snprintf(path, sizeof(path), "/sys/kernel/irq/%u/%s", irq, attrs[i].name);
		if (!read_attr(path, attrs[i].value))
			return false;
	}
	return true;
}

static bool tcpm_sample(bool armed, unsigned int *irq, unsigned int *cc)
{
	char link[128], status[64], expected[128];

	if (!read_attr(TCPM "/name", "shiba-tcpm\n") ||
	    !tcpm_line(TCPM "/link", link, sizeof(link)) ||
	    !tcpm_line(TCPM "/status", status, sizeof(status)))
		return false;
	if (!armed) {
		const char prefix[] = "new irq=";

		if (strncmp(link, prefix, sizeof(prefix) - 1))
			return false;
		unsigned long number = strtoul(link + sizeof(prefix) - 1, NULL, 10);
		if (!number || number > INT_MAX)
			return false;
		*irq = number;
		*cc = !strcmp(status, TCPM_CC1) ? 0x13 : 0x1c;
	}
	/* Compare the entire line, including the first IRQ's decimal encoding. */
	snprintf(expected, sizeof(expected),
		 "%s irq=%u enabled=%u threads=0 cc=0 power=0 errors=0 faulted=0\n",
		 armed ? "armed" : "new", *irq, armed ? 1U : 0U);
	if (strcmp(link, expected) || strcmp(status, *cc == 0x13 ? TCPM_CC1 : TCPM_CC2) ||
	    !read_attr(TCPM "/data_path", "switch=0x09 role=0x0a bc_ctrl=0x81 bc_status=0x01\n"))
		return false;
	return tcpm_irq_owner(*irq);
}

static unsigned int tcpm_irq, tcpm_cc;

static bool check_tcpm(unsigned int step)
{
	struct stat st;

	if (!read_attr("/sys/class/net/usb0/carrier", "1\n") ||
	    !read_attr(UDC "/state", "configured\n") ||
	    !read_attr(UDC "/current_speed", "high-speed\n") ||
	    !read_attr(TCPM_BUS "/name", "zuma-hsi2c-adapter-only\n"))
		return false;
	if (!step && (tcpm_irq || !lstat(TCPM, &st) || errno != ENOENT ||
		      !write_attr(TCPM_BUS "/new_device", "shiba-tcpm 0x25\n") ||
		      !tcpm_sample(false, &tcpm_irq, &tcpm_cc) || !write_attr(TCPM "/arm", "arm\n")))
		return false;
	if (!tcpm_irq || !tcpm_sample(true, &tcpm_irq, &tcpm_cc))
		return false;
	dprintf(logfd, "<5>shiba-ram-init: tcpm step=%u armed=1 irq=%u cc=0x%02x\n",
		step, tcpm_irq, tcpm_cc);
	return true;
}

/* SPDX-License-Identifier: GPL-2.0-only */
/* Exercise the first physical detach at a single, awake checkpoint. */
#ifndef SHIBA_RAM_USB_TCPM
#error "A replug requires the inherited MAX77759 attachment"
#endif

#define REPLUG_CARRIER "/sys/class/net/usb0/carrier"
#define REPLUG_PORT "/sys/class/typec/port0"

struct replug_counts {
	unsigned int threads, cc, power;
};

#ifdef SHIBA_RAM_USB_MANAGED
#define REPLUG_ECHO 2
static struct replug_counts replug_baseline;
#else
#define REPLUG_ECHO 7
#endif

static bool replug_count(char **pos, const char *label, unsigned int *out)
{
	size_t n = strlen(label);

	if (strncmp(*pos, label, n))
		return false;
	*pos += n;
	if (**pos < '1' || **pos > '9' || strspn(*pos, "0123456789") > 10)
		return false;
	unsigned long count = strtoul(*pos, pos, 10);
	if (count > UINT_MAX)
		return false;
	*out = count;
	return true;
}

/* The IRQ thread can enter managing only after it has checked CC, VBUS
 * and the data switch with the cable out. Reject a failed or changed IRQ.
 */
static bool replug_link(char *line, unsigned int irq, struct replug_counts *counts)
{
	char prefix[64];
	int n = snprintf(prefix, sizeof(prefix), "managing irq=%u enabled=1", irq);

	if (n <= 0 || (size_t)n >= sizeof(prefix) || strncmp(line, prefix, n))
		return false;
	line += n;
	return replug_count(&line, " threads=", &counts->threads) &&
	       replug_count(&line, " cc=", &counts->cc) &&
	       replug_count(&line, " power=", &counts->power) &&
	       !strcmp(line, " errors=0 faulted=0\n") &&
	       counts->cc <= counts->threads && counts->power <= counts->threads;
}

static bool replug_connected(unsigned int irq, unsigned int cc, const struct replug_counts *down)
{
	char link[128];
	struct replug_counts up;

	if (!tcpm_line(TCPM "/link", link, sizeof(link)) || !replug_link(link, irq, &up))
		return false;
	if (down && (up.threads <= down->threads || up.cc <= down->cc || up.power <= down->power))
		return false;
#ifdef SHIBA_RAM_USB_MANAGED
	if (!replug_baseline.threads) {
		if (!down)
			return false;
		replug_baseline = up;
	} else if (up.threads != replug_baseline.threads || up.cc != replug_baseline.cc ||
		   up.power != replug_baseline.power) {
		return false;
	}
#endif
	return tcpm_irq_owner(irq) && !access(REPLUG_PORT "-partner", F_OK) &&
	       read_attr(REPLUG_PORT "/data_role", "[device]\n") &&
	       read_attr(REPLUG_PORT "/power_role", "[sink]\n") &&
	       read_attr(TCPM "/status", cc == 0x13 ? TCPM_CC1 : TCPM_CC2) &&
	       read_attr(TCPM "/data_path", cc == 0x13 ?
			 "switch=0x09 role=0x0e bc_ctrl=0x81 bc_status=0x01\n" :
			 "switch=0x09 role=0x0b bc_ctrl=0x81 bc_status=0x01\n") &&
	       read_attr(REPLUG_CARRIER, "1\n");
}

static bool check_replug(int watchdog, unsigned int irq, unsigned int cc)
{
	struct replug_counts down = {};
	char armed[128], link[128], carrier[8];
	long start = now_ms(), next = 20000, absent = -1;

	if (start < 0 || !irq || (cc != 0x13 && cc != 0x1c) || write(watchdog, ".", 1) != 1)
		return false;
	snprintf(armed, sizeof(armed),
		 "armed irq=%u enabled=1 threads=0 cc=0 power=0 errors=0 faulted=0\n", irq);
	dprintf(logfd, "<5>shiba-ram-init: replug wait=180\n");
	for (;;) {
		long now = now_ms();

		if (now < start || !tcpm_line(TCPM "/link", link, sizeof(link)) ||
		    !tcpm_line(REPLUG_CARRIER, carrier, sizeof(carrier)) ||
		    (strcmp(carrier, "0\n") && strcmp(carrier, "1\n")))
			return false;
		if (absent < 0) {
			if (now - start >= 180000)
				return false;
			if (strcmp(link, armed)) {
				if (!replug_link(link, irq, &down))
					return false;
				if (carrier[0] == '0')
					absent = now;
			}
			if (absent < 0 && now - start >= next) {
				if (write(watchdog, ".", 1) != 1)
					return false;
				next += 20000;
			}
		} else {
			long duration = now - absent;

			if (duration < 0 || duration >= 25000)
				return false;
			if (carrier[0] == '1') {
				/* Leave time for the serial mux and TCPM to settle.
				 * Report the entire observation only once UART is back.
				 */
				if (duration < 1000 || sleep(2) || !replug_connected(irq, cc, &down))
					return false;
				dprintf(logfd, "<5>\n");
				dprintf(logfd, "<5>shiba-ram-init: replug detached irq=%u down_ms=%ld\n",
					irq, duration);
				dprintf(logfd, "<5>shiba-ram-init: replug managed irq=%u cc=0x%02x\n",
					irq, cc);
				return check_udc(REPLUG_ECHO) && replug_connected(irq, cc, &down);
			}
		}
		if (usleep(100000))
			return false;
	}
}

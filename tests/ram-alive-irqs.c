// SPDX-License-Identifier: GPL-2.0-only
/* Host-side backing for the RAM parent validation and domain rollback tests. */
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
static struct exynos_weint_data installed_lines[4];
static struct irq_domain domains[3];
static struct exynos_irq_chip chips[3];
static unsigned live_domains, fail_domain, fail_chip;
static bool duplicate;
#define chained installed_lines[0]
#define domain domains[0]
#define copy chips[0]

static void reset_routes(void)
{
	live_domains = fail_domain = fail_chip = 0;
	duplicate = false;
}

static int of_irq_get(struct device_node *np, unsigned int i)
{
	if (!strcmp(np->name, "gpa4")) {
		assert(i < 2);
		return 72 + i;
	}
	if (!strcmp(np->name, "gpa6")) {
		assert(i == 2);
		return duplicate ? 71 : 74;
	}
	assert(i == ALERT_LINE);
	return parent;
}

#define GFP_KERNEL 0
#define devm_kmemdup(dev, src, size, flags) \
	test_dup(dev, src, size, flags, _Generic((src), const struct exynos_irq_chip *: true, default: false))
static void *test_dup(struct device *dev, const void *src, size_t size, int flags, bool chip)
{
	assert(dev && !flags && live_domains < ARRAY_SIZE(chips));
	if (chip)
		return no_chip || fail_chip == live_domains + 1 ? NULL :
			memcpy(&chips[live_domains], src, size);
	assert(size == sizeof(*installed_lines) || size == sizeof(installed_lines));
	return no_data ? NULL : memcpy(installed_lines, src, size);
}

static struct irq_domain *new_domain(struct samsung_pin_bank *bank)
{
	assert(live_domains < ARRAY_SIZE(domains));
	if (no_domain || fail_domain == live_domains + 1)
		return NULL;
	domains[live_domains].host_data = bank;
	return &domains[live_domains++];
}

#define irq_domain_create_linear(node, n, ops, bank) \
	(assert((n) == (node)->routes), new_domain(bank))
#define irq_domain_remove(ptr) do { \
	assert(live_domains && (ptr) == &domains[live_domains - 1]); \
	live_domains--; \
} while (0)
#define irq_set_chained_handler_and_data(irqno, func, ptr) do { \
	assert((irqno) == 71 + installed && (ptr) == &installed_lines[installed]); \
	assert(!strcmp(#func, "exynos_irq_eint0_15")); \
	installed++; \
} while (0)

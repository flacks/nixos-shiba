// SPDX-License-Identifier: GPL-2.0-only
/* Stand-ins for the driver core and a strictly read-only register bus. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef uint64_t u64;
/* REGISTER DEFINITIONS */

enum power_supply_property {
	POWER_SUPPLY_PROP_PRESENT, POWER_SUPPLY_PROP_CAPACITY,
	POWER_SUPPLY_PROP_VOLTAGE_NOW, POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_CURRENT_AVG, POWER_SUPPLY_PROP_CHARGE_COUNTER,
	POWER_SUPPLY_PROP_TEMP
};
enum {
	REGMAP_ENDIAN_LITTLE = 1, REGCACHE_NONE, POWER_SUPPLY_TYPE_BATTERY,
	I2C_FUNC_I2C, MAXIM_DEVICE_TYPE_MAX77759
};
#define GFP_KERNEL 0
#define __free(name) __attribute__((cleanup(put_##name)))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(*(a)))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define dev_err_probe(dev, ret, ...) (ret)
#define dev_info(...) ((void)0)
#define dev_fwnode(dev) ((dev)->of_node)
#define dev_set_drvdata(dev, p) ((dev)->data = (p))
#define power_supply_get_drvdata(psy) ((psy)->data)
#define READ_ONCE(value) (value)
#define IS_ENABLED(value) (value)
#define CONFIG_SHIBA_MAX77759_GAUGE 1
#define CONFIG_SHIBA_MAX77759_AUTO 1
#define __init
#define late_initcall_sync(fn) static int (*const boot_probe)(void) = fn
#define dev_warn(...) ((void)0)
#define I2C_BOARD_INFO(id, address) .type = id, .addr = address

struct device_node { unsigned refs; };
struct device { struct device_node *of_node; void *data; };
struct i2c_adapter { struct device dev; const char *name; };
struct i2c_board_info { const char *type; unsigned addr; };
struct i2c_device_id { const char *name; };
struct i2c_client {
	struct device dev;
	struct i2c_adapter *adapter;
	unsigned addr, flags;
	int irq;
};
struct regmap_config {
	unsigned reg_bits, val_bits, max_register, val_format_endian, cache_type;
	bool (*readable_reg)(struct device *, unsigned);
	bool (*writeable_reg)(struct device *, unsigned);
};
struct regmap { const struct regmap_config *cfg; };
struct power_supply { void *data; };
union power_supply_propval { int intval; };
struct power_supply_desc {
	const char *name;
	int type;
	const enum power_supply_property *properties;
	size_t num_properties;
	int (*get_property)(struct power_supply *, enum power_supply_property,
			    union power_supply_propval *);
};
struct power_supply_config { void *drv_data; };
struct max17042_chip {
	struct device *dev;
	int chip_type, irq, task_period;
	bool enable_current_sense, init_complete;
	unsigned r_sns;
	struct regmap *regmap;
	struct power_supply *battery;
};

static struct device_node bus, stock;
static struct regmap map;
static struct max17042_chip chip;
static struct power_supply psy;
static const struct power_supply_desc *supply;
static bool wrong_board, missing_bus, missing_node, incompatible, available, no_i2c;
static unsigned addr = 0x36, type = 2, rsense = 500;
static unsigned regs[256], reads, last_reg;
static int failing = -1;

static struct device_node *of_find_node_by_path(const char *path)
{
	struct device_node *node;

	if (!strcmp(path, "/usi@10cb00c0/i2c@10cb0000"))
		node = missing_bus ? NULL : &bus;
	else {
		assert(!strcmp(path, "/hsi2c@10CB0000/max77759fg@36"));
		node = missing_node ? NULL : &stock;
	}
	if (node)
		node->refs++;
	return node;
}

static void put_device_node(struct device_node **node)
{
	if (*node) {
		assert((*node)->refs);
		(*node)->refs--;
	}
}

static bool of_machine_is_compatible(const char *name)
{
	return !wrong_board && !strcmp(name, "google,ZUMA SHIBA");
}

static bool of_device_is_compatible(struct device_node *node, const char *name)
{
	assert(node == &stock);
	return !incompatible && !strcmp(name, "maxim,max77759");
}

static bool of_device_is_available(struct device_node *node)
{
	assert(node == &stock);
	return available;
}

static int of_property_read_u32(struct device_node *node, const char *key, u32 *out)
{
	assert(node == &stock);
	if (!strcmp(key, "reg"))
		*out = addr;
	else if (!strcmp(key, "maxim,gauge-type"))
		*out = type;
	else if (!strcmp(key, "maxim,rsense-default"))
		*out = rsense;
	else
		return -EINVAL;
	return 0;
}

static bool i2c_check_functionality(struct i2c_adapter *adapter, int flags)
{
	return !no_i2c && flags == I2C_FUNC_I2C;
}

static void *devm_kzalloc(struct device *dev, size_t size, int flags)
{
	assert(size == sizeof(chip));
	memset(&chip, 0, size);
	return &chip;
}

static struct regmap *devm_regmap_init_i2c(struct i2c_client *client,
					    const struct regmap_config *cfg)
{
	assert(client->addr == 0x36 && cfg->reg_bits == 8 && cfg->val_bits == 16);
	assert(cfg->val_format_endian == REGMAP_ENDIAN_LITTLE);
	assert(cfg->cache_type == REGCACHE_NONE && cfg->max_register == 0x4d);
	map.cfg = cfg;
	return &map;
}

static int regmap_read(struct regmap *m, unsigned reg, unsigned *out)
{
	assert(m == &map && reg <= m->cfg->max_register);
	assert(m->cfg->readable_reg(NULL, reg));
	reads++;
	last_reg = reg;
	if ((int)reg == failing)
		return -EIO;
	*out = regs[reg];
	return 0;
}

static struct power_supply *devm_power_supply_register(struct device *dev,
		const struct power_supply_desc *desc, struct power_supply_config *cfg)
{
	assert(!supply && chip.init_complete && chip.dev == dev);
	assert(dev->data == &chip && cfg->drv_data == &chip && !chip.irq);
	assert(!strcmp(desc->name, "shiba-battery") && desc->type == POWER_SUPPLY_TYPE_BATTERY);
	assert(desc->num_properties == 7);
	supply = desc;
	psy.data = cfg->drv_data;
	return &psy;
}

static int64_t div_s64(int64_t value, int divisor)
{
	return value / divisor;
}

static int64_t sign_extend64(uint64_t value, int bit)
{
	assert(bit == 15);
	return (int16_t)value;
}

static int32_t sign_extend32(uint32_t value, int bit)
{
	assert(bit == 15);
	return (int16_t)value;
}

/* DRIVER */

static int route(struct i2c_client *client, const struct i2c_device_id *id)
{
	/* DISPATCH */
	return 1; /* normal driver */
}

/* The core can register a client even if its synchronous probe failed. */
static struct i2c_adapter boot_bus = {
	.dev.of_node = &bus, .name = "zuma-hsi2c-adapter-only",
};
static struct i2c_client boot_client;
static bool absent, busy;
static char events[96];

static void record(const char *event)
{
	assert(strlen(events) + strlen(event) < sizeof(events));
	strcat(events, event);
}

static struct i2c_adapter *of_get_i2c_adapter_by_node(struct device_node *node)
{
	assert(node == &bus && node->refs);
	record("get");
	return absent ? NULL : &boot_bus;
}

static void i2c_put_adapter(struct i2c_adapter *adapter)
{
	assert(adapter == &boot_bus);
	record(" put");
}

static struct i2c_client *i2c_new_client_device(struct i2c_adapter *adapter,
						const struct i2c_board_info *info)
{
	struct i2c_device_id id = { .name = info->type };
	int ret;

	assert(adapter == &boot_bus && !strcmp(info->type, "shiba-max77759-ro"));
	assert(info->addr == 0x36);
	record(" new");
	if (busy)
		return (struct i2c_client *)-EBUSY;
	boot_client = (struct i2c_client){ .adapter = adapter, .addr = info->addr };
	ret = route(&boot_client, &id);
	assert(ret <= 0 && (ret == 0) == (supply != NULL));
	return &boot_client;
}

static void device_lock(struct device *dev)
{
	assert(dev == &boot_client.dev);
	record(" lock");
}

static bool device_is_bound(struct device *dev)
{
	assert(dev == &boot_client.dev);
	record(" check");
	return supply != NULL;
}

static void device_unlock(struct device *dev)
{
	assert(dev == &boot_client.dev);
	record(" unlock");
}

static void i2c_unregister_device(struct i2c_client *client)
{
	assert(client == &boot_client && !supply);
	record(" remove");
}

/* AUTO REGISTRATION */

static void boot(const char *order, unsigned expected_reads, bool bound)
{
	supply = NULL;
	reads = 0;
	events[0] = '\0';
	assert(!boot_probe());
	assert(!strcmp(events, order));
	assert(!bus.refs && !stock.refs);
	assert(reads == expected_reads && !!supply == bound);
}

static void check_boot(void)
{
	const char *unbound = "get new lock check unlock remove put";

	wrong_board = true;
	boot("", 0, false);
	wrong_board = false;
	missing_bus = true;
	boot("", 0, false);
	missing_bus = false;
	absent = true;
	boot("get", 0, false);
	absent = false;
	boot_bus.dev.of_node = &stock;
	boot("get put", 0, false);
	boot_bus.dev.of_node = &bus;
	boot_bus.name = "other";
	boot("get put", 0, false);
	boot_bus.name = "zuma-hsi2c-adapter-only";
	busy = true;
	boot("get new put", 0, false);
	busy = false;
	missing_node = true;
	boot(unbound, 0, false);
	missing_node = false;
	failing = 0x21;
	boot(unbound, 1, false);
	failing = -1;
	regs[0x21] = 0x6200;
	regs[0x3c] = 0;
	boot(unbound, 2, false);
	regs[0x3c] = 11520;
	boot("get new lock check unlock put", 2, true);
	assert(chip.dev == &boot_client.dev && chip.task_period == 11520);
	puts("Automatic gauge registration passed adapter, conflict, probe and cleanup checks.");
}

static void check(enum power_supply_property prop, unsigned reg, uint16_t raw, int expected)
{
	union power_supply_propval value;
	unsigned before = reads;
	size_t i;

	for (i = 0; i < supply->num_properties; i++)
		if (supply->properties[i] == prop)
			break;
	assert(i < supply->num_properties);
	regs[reg] = raw;
	assert(!supply->get_property(&psy, prop, &value));
	assert(reads == before + 1 && last_reg == reg && value.intval == expected);
	failing = reg;
	assert(supply->get_property(&psy, prop, &value) == -EIO);
	assert(reads == before + 2);
	failing = -1;
}

int main(void)
{
	struct i2c_adapter adapter = { .dev.of_node = &bus };
	struct i2c_client client = { .adapter = &adapter, .addr = 0x36 };
	const struct i2c_device_id manual = { "shiba-max77759-ro" }, generic = { "max17042" };
	const unsigned allowed[] = { 0, 6, 8, 9, 10, 11, 0x21, 0x3c, 0x4d };

	assert(route(&client, NULL) == -ENODEV && route(&client, &generic) == -ENODEV);
	wrong_board = true;
	assert(route(&client, &generic) == 1 && route(&client, &manual) == -ENODEV);
	wrong_board = false;
#define REJECT(field, invalid) do { \
	__typeof__(field) saved = (field); \
	(field) = (invalid); \
	assert(route(&client, &manual) == -ENODEV && !reads && !supply); \
	(field) = saved; \
} while (0)
	REJECT(client.flags, 1);
	REJECT(client.irq, 93);
	REJECT(client.dev.of_node, &stock);
	REJECT(client.addr, 0x25);
	REJECT(adapter.dev.of_node, &stock);
	REJECT(missing_bus, true);
	REJECT(no_i2c, true);
	REJECT(missing_node, true);
	REJECT(incompatible, true);
	REJECT(available, true);
	REJECT(addr, 0x25);
	REJECT(type, 1);
	REJECT(rsense, 0);
	REJECT(rsense, 501);
#undef REJECT

	failing = 0x21;
	assert(route(&client, &manual) == -EIO && reads == 1 && !supply);
	failing = -1;
	regs[0x21] = 0x6290;
	assert(route(&client, &manual) == -ENODEV && reads == 2 && !supply);
	regs[0x21] = 0x6200;
	failing = 0x3c;
	assert(route(&client, &manual) == -EIO && reads == 4 && !supply);
	failing = -1;
	assert(route(&client, &manual) == -EINVAL && reads == 6 && !supply);
	regs[0x3c] = 11519;
	assert(route(&client, &manual) == -EINVAL && reads == 8 && !supply);
	regs[0x3c] = 5760;
	assert(!route(&client, &manual) && reads == 10 && supply);
	assert(chip.r_sns == 5000 && chip.task_period == 5760);
	assert(chip.chip_type == MAXIM_DEVICE_TYPE_MAX77759 && chip.battery == &psy);
	for (unsigned reg = 0; reg < ARRAY_SIZE(regs); reg++) {
		bool expected = false;

		for (size_t i = 0; i < ARRAY_SIZE(allowed); i++)
			expected |= allowed[i] == reg;
		assert(map.cfg->readable_reg(NULL, reg) == expected);
		assert(!map.cfg->writeable_reg(NULL, reg));
	}
	check(POWER_SUPPLY_PROP_PRESENT, 0, 0x82, 1);
	check(POWER_SUPPLY_PROP_PRESENT, 0, 0x8a, 0);
	check(POWER_SUPPLY_PROP_CAPACITY, 6, 0x25ff, 37);
	check(POWER_SUPPLY_PROP_TEMP, 8, 0x1880, 245);
	check(POWER_SUPPLY_PROP_TEMP, 8, 0xfe80, -15);
	check(POWER_SUPPLY_PROP_VOLTAGE_NOW, 9, 48001, 3750078);
	check(POWER_SUPPLY_PROP_CURRENT_NOW, 10, (uint16_t)-301, -94062);
	check(POWER_SUPPLY_PROP_CURRENT_AVG, 11, 320, 100000);
	check(POWER_SUPPLY_PROP_CHARGE_COUNTER, 0x4d, (uint16_t)-27, -27000);
	check(POWER_SUPPLY_PROP_CHARGE_COUNTER, 0x4d, 32767, 32767000);
	supply = NULL;
	regs[0x3c] = 11520;
	assert(!route(&client, &manual) && chip.task_period == 11520 && supply);
	check(POWER_SUPPLY_PROP_CHARGE_COUNTER, 0x4d, (uint16_t)-27, -54000);
	check(POWER_SUPPLY_PROP_CHARGE_COUNTER, 0x4d, 32767, 65534000);
	check(POWER_SUPPLY_PROP_CURRENT_NOW, 10, (uint16_t)-301, -94062);
	puts("Shiba gauge passed probe guards, 256 register permissions, seven conversions and read errors.");
	check_boot();
}

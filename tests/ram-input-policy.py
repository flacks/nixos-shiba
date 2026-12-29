#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the RAM input policy with the real Berlin power and SPI helpers."""
from pathlib import Path
import subprocess
import sys
import tempfile

drivers = Path(sys.argv[1]) / "drivers"
policy = (drivers / "soc/samsung/shiba-ram-input.c").read_text()
berlin = drivers / "input/touchscreen"
core = (berlin / "goodix_berlin_core.c").read_text()
wire = (berlin / "goodix_berlin_spi.c").read_text()

prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CONFIG_SHIBA_RAM_TOUCH_INPUT 1
#define IS_ENABLED(option) (option)
#define S2MPG14_PMIC_L4CTRL 0x2e
#define S2MPG14_PMIC_L25CTRL 0x43
typedef uint8_t u8;
typedef uint32_t u32;
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define pr_info(...) printf(__VA_ARGS__)
#define dev_err(...) ((void)0)
#define usleep_range(a,b) ((void)0)
#define msleep(ms) ((void)0)
#define __free(name) __attribute__((cleanup(cleanup_##name)))
static void cleanup_kfree(u8 **ptr) { free(*ptr); }
#define kzalloc(n, flags) calloc(n, 1)
static void put_unaligned_be32(u32 value, u8 *dest)
{
    for (int i = 0; i < 4; i++)
        dest[i] = value >> (24 - i * 8);
}
struct spi_device { unsigned int mode, bits_per_word, max_speed_hz; };
struct spi_transfer {
    const void *tx_buf;
    void *rx_buf;
    unsigned int len, bits_per_word, speed_hz, cs_change;
};
struct spi_message {
    struct spi_device *spi;
    struct { struct spi_transfer *one; unsigned int count; } transfers;
};
#define list_is_singular(head) ((head)->count == 1)
#define list_first_entry(head, type, member) ((head)->one)
#define spi_message_init(msg) memset(msg, 0, sizeof(*(msg)))
#define spi_message_add_tail(xfer, msg) ((msg)->transfers.one = (xfer), (msg)->transfers.count++)
static struct spi_device panel = { .bits_per_word = 8, .max_speed_hz = 6240000 };
struct goodix_berlin_ic_data { int read_dummy_len, read_prefix_len; };
static const struct goodix_berlin_ic_data chip = {3, 8};
#define spi_get_device_match_data(spi) (&chip)
static u32 get_unaligned_be32(const u8 *p)
{
    return ((u32)p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3];
}
static const u8 *memchr_inv(const u8 *p, int value, size_t len)
{
    while (len--) { if (*p != value) return p; p++; }
    return NULL;
}
#define pr_err(...) ((void)0)
#define IS_ERR_OR_NULL(p) (!(p))
struct task_struct { unsigned int pid; };
static struct task_struct init = {1}, worker = {17}, *current = &worker;
static unsigned int seconds;
static bool sleeping;
#define ktime_get_boottime_seconds() seconds
#define shiba_ram_s2idle_active() (sleeping && current == &init)
struct gpio_desc { bool low; int direction, raw; };
static struct gpio_desc reset_pin = {.low = true};
#define gpiod_is_active_low(d) ((d)->low)
#define gpiod_get_direction(d) ((d)->direction)
#define gpiod_get_raw_value_cansleep(d) ((d)->raw)
struct regulator { unsigned int reg; };
static struct regulator supply4 = {0x2e}, supply25 = {0x43};
struct regmap { unsigned int val[0x44]; };
static struct regmap controls = {.val = {[0x2e] = 0x3c, [0x43] = 0x2c}};
#define regulator_get_regmap(r) ((r) == &supply4 ? &controls : NULL)
static int gpiod_set_value_cansleep(struct gpio_desc *pin, int value);
static int regmap_update_bits(struct regmap *map, unsigned int reg, unsigned int mask,
                              unsigned int value);
static int read_count, fail_read;
static bool avdd_unreadable;
static int regmap_read(struct regmap *map, unsigned int reg, unsigned int *value)
{
    assert(map == &controls && (reg == 0x2e || reg == 0x43));
    if (++read_count == fail_read || (avdd_unreadable && reg == 0x2e)) return -EIO;
    *value = map->val[reg];
    return 0;
}
"""

driver = "\n".join(line for line in policy.splitlines() if not line.startswith("#include"))
mocks = r"""
static char transitions[64];
static unsigned int writes;
static int update_count, fail_update;
static bool applied, fail_spi, avdd_stuck;
static int fail_reset = -1;

static int regmap_update_bits(struct regmap *map, unsigned int reg, unsigned int mask,
                              unsigned int value)
{
    assert(map == &controls);
    if (!shiba_ram_touch_update(reg, mask, value)) return -EACCES;
    assert((reg == 0x2e || reg == 0x43) && mask == 0xc0 && (!value || value == mask));
    assert(!reset_pin.raw);
    if (reg == 0x43 && !value) assert(map->val[0x2e] == 0x3c);
    if (reg == 0x2e && value) assert(map->val[0x43] == 0xec);
    if (avdd_stuck && reg == 0x2e && !value) return -EIO;
    bool fault = ++update_count == fail_update;
    if (!fault || applied) {
        map->val[reg] = (map->val[reg] & ~mask) | value;
        transitions[writes++] = reg == 0x2e ? (value ? 'A' : 'a') : (value ? 'I' : 'i');
    }
    return fault ? -EIO : 0;
}
static int regulator_enable(struct regulator *r)
{
    return regmap_update_bits(&controls, r->reg, 0xc0, 0xc0);
}
static int regulator_disable(struct regulator *r)
{
    return regmap_update_bits(&controls, r->reg, 0xc0, 0);
}
static int gpiod_set_value_cansleep(struct gpio_desc *pin, int value)
{
    assert(pin == &reset_pin && pin->low);
    if (!shiba_ram_touch_drive(!value)) return -EPERM;
    if (fail_reset == value) return -EIO;
    pin->raw = !value;
    transitions[writes++] = value ? '0' : '1';
    return 0;
}

/* Change one field at a time in each accepted packet, including dummy bytes. */
static void corrupt(struct spi_message *msg)
{
    struct spi_transfer *x = msg->transfers.one;
    struct spi_transfer saved = *x;
    msg->transfers.count = 2;
    assert(!shiba_ram_spi_message(msg));
    msg->transfers.count = 1;
#define REJECT(field, bad) do { x->field = (bad); assert(!shiba_ram_spi_message(msg)); *x = saved; } while (0)
    REJECT(cs_change, 1);
    REJECT(speed_hz, 6240001);
    REJECT(bits_per_word, 16);
    REJECT(tx_buf, NULL);
    REJECT(rx_buf, x);
    REJECT(len, 64);
    REJECT(len, x->len - 1);
#undef REJECT
    u8 *bytes = (u8 *)x->tx_buf;
    for (unsigned int i = 0; i < x->len; i++) {
        bytes[i] ^= 1;
        assert(!shiba_ram_spi_message(msg));
        bytes[i] ^= 1;
    }
}
static int spi_sync(struct spi_device *spi, struct spi_message *msg)
{
    struct spi_transfer *x = msg->transfers.one;
    msg->spi = spi;
    x->speed_hz = spi->max_speed_hz;
    x->bits_per_word = spi->bits_per_word;
    if (!shiba_ram_spi_message(msg)) return -EOPNOTSUPP;
    assert(reset_pin.raw == 1 && controls.val[0x2e] == 0xfc && controls.val[0x43] == 0xec);
    corrupt(msg);
    if (fail_spi) return -EIO;
    if (x->rx_buf) memset((u8 *)x->rx_buf + 8, 0xaa, x->len - 8);
    return 0;
}
"""

# Use the driver's framing and power transitions. Only emulate the regmap
# boundary, the physical transfers and the regulator/GPIO API calls.
spi = wire[wire.index("#define GOODIX_BERLIN_SPI_TRANS_PREFIX_LEN"):
           wire.index("static const struct regmap_config")]
regmap = r"""
#define regmap_raw_read(map, addr, buf, len) goodix_berlin_spi_read(map, &(u32){addr}, 4, buf, len)
static int regmap_raw_write(struct spi_device *spi, u32 addr, const void *payload, size_t len)
{
    struct { u32 reg; u8 bytes[8]; } data = {.reg = addr};
    assert(len <= sizeof(data.bytes));
    memcpy(data.bytes, payload, len);
    return goodix_berlin_spi_write(spi, &data, 4 + len);
}
struct goodix_berlin_core {
    struct regulator *avdd, *vddio;
    struct gpio_desc *reset_gpio;
    struct spi_device *regmap;
};
static struct goodix_berlin_core cd = {&supply4, &supply25, &reset_pin, &panel};
"""
power = core[core.index("#define GOODIX_BERLIN_NORMAL_RESET_DELAY_MS"):
             core.index("#define GOODIX_BERLIN_IC_INFO_MAX_LEN")]
power += core[core.index("static int goodix_berlin_dev_confirm"):
              core.index("static int goodix_berlin_read_version")]

cases = r"""
static int get_data(u32 addr, unsigned int len)
{
    u8 buffer[64];
    assert(len <= sizeof(buffer));
    return regmap_raw_read(&panel, addr, buffer, len);
}
static void layout(bool permitted)
{
    const u32 addr[] = {0x10014, 0x10070, 0x10070, 0x100a7, 0x100de, 0x10115};
    const unsigned int bytes[] = {28, 2, 55, 55, 55, 34};
    for (unsigned int i = 0; i < 6; i++)
        assert(get_data(addr[i], bytes[i]) == (permitted ? 0 : -EOPNOTSUPP));
}
static void lifecycle(void)
{
    assert(shiba_ram_input_probe_ready());
    assert(!shiba_ram_input_ready(0, true));
    assert(goodix_berlin_power_off(&cd) < 0);
    assert(get_data(0x10000, 8) == -EOPNOTSUPP);
    for (unsigned int i = 0; i < 3; i++) {
        seconds = 5 + i * 5;
        if (i == 2) {
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE
            seconds = 230;
#else
            seconds = 16;
#endif
            assert(goodix_berlin_power_on(&cd) < 0);
            --seconds;
        }
        assert(!goodix_berlin_power_on(&cd));
        assert(!shiba_ram_input_probe_ready());
        assert(shiba_ram_input_ready(i, true));
        assert(!shiba_ram_input_ready(i + 1, true));
        assert(goodix_berlin_power_on(&cd) < 0);
        sleeping = false;
        current = &worker;
        layout(!i);
        assert(get_data(0x10000, 8) == -EOPNOTSUPP);
        assert(goodix_berlin_dev_confirm(&cd) == -EOPNOTSUPP);
        assert(get_data(0x10308, 38) == 0);
        assert(get_data(0x10308 + 36, 14) == -EOPNOTSUPP);
        assert(!regmap_raw_write(&panel, 0x10308, "\0", 1));
        assert(regmap_raw_write(&panel, 0x10308, "\1", 1) == -EOPNOTSUPP);
        if (i == 2) {
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE
            seconds = 249;
#else
            seconds = 51;
#endif
            assert(!get_data(0x10308, 38));
            ++seconds;
            assert(get_data(0x10308, 38) == -EOPNOTSUPP);
        }
        current = &init;
        sleeping = i < 2;
        assert(!goodix_berlin_power_off(&cd));
        assert(!shiba_ram_input_ready(i, true));
        assert(shiba_ram_input_ready(i, false));
        assert(get_data(0x10308, 38) == -EOPNOTSUPP);
        assert(goodix_berlin_power_off(&cd) < 0);
    }
    assert(!strcmp(transitions, "IA10aiIA10aiIA10ai"));
}
static void bad_probe(void)
{
    seconds = 12;
    assert(!shiba_ram_input_probe_ready() && goodix_berlin_power_on(&cd) < 0);
    seconds = 11;
    assert(shiba_ram_input_probe_ready());
    assert(shiba_ram_input_begin(&supply25, &reset_pin, true) < 0);
    assert(shiba_ram_input_begin(&supply4, NULL, true) < 0);
    reset_pin.low = false;
    assert(goodix_berlin_power_on(&cd) < 0);
    reset_pin.low = true;
    reset_pin.direction = 1;
    assert(goodix_berlin_power_on(&cd) < 0);
    reset_pin.direction = 0;
    reset_pin.raw = 1;
    assert(goodix_berlin_power_on(&cd) < 0);
    reset_pin.raw = 0;
    for (unsigned int r = 0; r <= 1; r++) {
        unsigned int *raw = &controls.val[r ? 0x2e : 0x43];
        *raw ^= 1;
        assert(goodix_berlin_power_on(&cd) < 0);
        *raw ^= 1;
        *raw |= 0xc0;
        assert(goodix_berlin_power_on(&cd) < 0);
        *raw &= ~0xc0;
    }
    assert(!writes);
}
static void bad_resume(void)
{
    assert(!goodix_berlin_power_on(&cd));
    current = &init;
    sleeping = true;
    assert(!goodix_berlin_power_off(&cd));
    sleeping = false;
    assert(goodix_berlin_power_on(&cd) < 0);
    sleeping = true;
    seconds = 16;
    assert(goodix_berlin_power_on(&cd) < 0);
    assert(!strcmp(transitions, "IA10ai"));
}
static void wrong_order(void)
{
    assert(regulator_enable(&supply25) < 0);
    assert(!shiba_ram_input_begin(&supply4, &reset_pin, true));
    assert(shiba_ram_input_begin(&supply4, &reset_pin, true) < 0);
    current = &init;
    assert(regulator_enable(&supply25) < 0);
    current = &worker;
    assert(!shiba_ram_touch_update(0x42, 0xc0, 0xc0));
    assert(!shiba_ram_touch_update(0x43, 0xff, 0xc0));
    assert(!shiba_ram_touch_update(0x43, 0xc0, 0x80));
    assert(regulator_enable(&supply4) < 0);
    assert(!regulator_enable(&supply25));
    assert(!shiba_ram_touch_drive(1));
    assert(regulator_enable(&supply25) < 0);
    assert(!regulator_enable(&supply4));
    assert(regulator_disable(&supply25) < 0);
    assert(!shiba_ram_touch_drive(2));
    assert(!gpiod_set_value_cansleep(&reset_pin, 0));
    assert(!shiba_ram_touch_drive(1));
    assert(regulator_disable(&supply4) < 0);
    current = &init;
    assert(!shiba_ram_touch_drive(0));
    assert(shiba_ram_input_check(&supply4, &reset_pin, true) < 0);
    current = &worker;
    layout(false);
    assert(!get_data(0x10000, 8));
    assert(get_data(0x10308, 38) == -EOPNOTSUPP);
    shiba_ram_input_abort(&supply4, &reset_pin);
    assert(!strcmp(transitions, "IA10ai"));
    assert(goodix_berlin_power_on(&cd) < 0);
}
int main(int argc, char **argv)
{
    assert(argc == 3);
    const char *action = argv[1];
    int which = atoi(argv[2]);
    if (!strcmp(action, "normal")) lifecycle();
    else if (!strcmp(action, "probe")) bad_probe();
    else if (!strcmp(action, "resume")) bad_resume();
    else if (!strcmp(action, "order")) wrong_order();
    else if (!strcmp(action, "hold")) {
        if (which == 4) {
            /* The device did not confirm, then its reset assertion failed. */
            fail_spi = true;
            fail_reset = 1;
            assert(goodix_berlin_power_on(&cd) < 0);
        } else {
            assert(!goodix_berlin_power_on(&cd));
            avdd_stuck = which == 1;
            avdd_unreadable = which == 2;
            if (which == 3) fail_reset = 1;
            assert(goodix_berlin_power_off(&cd) < 0);
        }
        assert(!shiba_ram_input_ready(0, true) && !shiba_ram_input_ready(0, false));
        assert(goodix_berlin_power_on(&cd) < 0);
        /* Hold VDDIO if reset is high or AVDD shutdown cannot be verified. */
        assert(controls.val[0x43] == 0xec);
        assert(controls.val[0x2e] == (avdd_unreadable ? 0x3c : 0xfc));
        return 0;
    } else {
        if (!strcmp(action, "release")) fail_reset = 0;
        fail_spi = !strcmp(action, "spi");
        fail_read = !strcmp(action, "read") ? which : 0;
        fail_update = !strcmp(action, "update") ? which : 0;
        applied = !strcmp(action, "applied");
        if (applied) fail_update = which;
        if (fail_update > 2 || fail_read > 4) {
            assert(!goodix_berlin_power_on(&cd));
            assert(goodix_berlin_power_off(&cd) < 0);
        } else {
            assert(goodix_berlin_power_on(&cd) < 0);
        }
        assert(!shiba_ram_input_ready(0, true) && !shiba_ram_input_ready(0, false));
        if (fail_read == 1 || fail_read == 2) assert(!writes);
        else assert(goodix_berlin_power_on(&cd) < 0);
    }
    assert(!reset_pin.raw && controls.val[0x2e] == 0x3c && controls.val[0x43] == 0x2c);
    return 0;
}
"""

def check_policy(tmp, flags):
    exe = Path(tmp) / "policy"
    source = "\n".join((prefix, driver, mocks, spi, regmap, power, cases))
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", *flags,
                    "-x", "c", "-", "-o", str(exe)], input=source, text=True, check=True)
    for case, count in (("normal", 1), ("probe", 1), ("resume", 1), ("order", 1), ("spi", 1),
                        ("read", 7), ("update", 4), ("hold", 4), ("release", 1), ("applied", 4)):
        for index in range(1, count + 1):
            subprocess.run([str(exe), case, str(index)], check=True, stdout=subprocess.PIPE)


with tempfile.TemporaryDirectory(prefix="shiba-ram-input-") as tmp:
    check_policy(tmp, [])
    if "CONFIG_SHIBA_RAM_TOUCH_POWER_WAKE" in policy:
        check_policy(tmp, ["-DCONFIG_SHIBA_RAM_TOUCH_POWER_WAKE=1"])
        print("Passed Berlin power sequencing with delayed Power wake.")
print("Passed Berlin power sequencing, SPI framing and RAM input fault checks.")

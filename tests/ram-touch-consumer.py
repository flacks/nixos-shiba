#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the RAM touch consumer against modeled reset and regulator inputs."""
from pathlib import Path
import runpy
import sys

here = Path(__file__).resolve().parent
linux = Path(sys.argv[1]) / 'drivers/soc/samsung'
driver = (linux / 'shiba-ram-consumer.c').read_text()
has_reset = 'CONFIG_SHIBA_RAM_TOUCH_RESET' in driver
if '--require-reset' in sys.argv[2:] and not has_reset:
    raise SystemExit('Missing RAM touch reset consumer')
has_power = 'CONFIG_SHIBA_RAM_TOUCH_POWER' in driver
if '--require-power' in sys.argv[2:] and not (has_reset and has_power):
    raise SystemExit('Missing RAM touch power consumer')
has_release = 'CONFIG_SHIBA_RAM_TOUCH_RELEASE' in driver
if '--require-release' in sys.argv[2:] and not (has_reset and has_power and has_release):
    raise SystemExit('Missing RAM touch reset release consumer')
has_identity = 'CONFIG_SHIBA_RAM_TOUCH_IDENTITY' in driver
if '--require-identity' in sys.argv[2:] and not (has_reset and has_power and has_release and has_identity):
    raise SystemExit('Missing RAM touch SPI identity consumer')
has_irq = 'CONFIG_SHIBA_RAM_TOUCH_IRQ' in driver
if '--require-irq' in sys.argv[2:] and not (has_identity and has_irq):
    raise SystemExit('Missing RAM touch IRQ consumer')
pm = (linux / 'shiba-ram-s2idle.c').read_text()
irq = runpy.run_path(str(here / 'ram-power-irq.py'))

# Only the power fixture offers supply operations. The two earlier profiles
# still compile without those APIs, catching unexpected attempts to use them.
program = '#define CONFIG_SHIBA_RAM_SPI_HOST 1\n#define PM_SUSPEND_ON 0\n' + irq['callbacks']
program += irq['fn'](pm, 'shiba_ram_acpm_ready')
if 'shiba_ram_transfer(' in driver:
    program += '#define SHARED_SPI_TRANSFER 1\n'
program += r"""
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/types.h>
#define __free(type) __attribute__((cleanup(cleanup_##type)))
static void cleanup_device_node(void *p) {}
#define container_of(p,type,member) ((type *)((char *)(p) - offsetof(type, member)))
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
#define EXPIRED_NS (52 * NSEC_PER_SEC)
#else
#define EXPIRED_NS (30 * NSEC_PER_SEC)
#endif
#define GPIOD_ASIS 0
#define GFP_KERNEL 0
#define EPROBE_DEFER 517
#define ERR_PTR(err) ((void *)(intptr_t)(err))
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define dev_get_drvdata(dev) ((dev)->data)
#define dev_set_drvdata(dev, ptr) ((dev)->data = (ptr))
#define platform_set_drvdata(pdev, ptr) ((pdev)->dev.data = (ptr))
#define sysfs_emit(buf, ...) snprintf(buf, 64, __VA_ARGS__)
struct device_node { int id; };
struct device { void *data; struct device_node *of_node; };
struct platform_device { struct device dev; };
struct device_attribute;
struct gpio_desc { int raw; bool active_low; };
struct regulator { int uv, enabled; };
static struct gpio_desc reset = {0, true};
static struct regulator avdd = {3300000, 0}, vddio = {1800000, 0};
static unsigned reads, expire, fail;
static const char *scenario;
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
static unsigned reassertions, immediate_reads, settle_waits, at_reassert;
#endif

enum operation { RESET, AVDD_ENABLED, VDDIO_ENABLED, AVDD_VOLTS, VDDIO_VOLTS,
                 DIRECTION, DRIVE };
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
static unsigned drives;
static int direction;
#endif

static int sample(enum operation op, int value)
{
#if defined(CONFIG_SHIBA_RAM_TOUCH_POWER)
    if (op == DRIVE)
        assert(reads == 6);
#elif defined(CONFIG_SHIBA_RAM_TOUCH_RESET)
    static const enum operation first[] = {
        RESET, AVDD_ENABLED, VDDIO_ENABLED, AVDD_VOLTS, VDDIO_VOLTS,
        DIRECTION, DRIVE, DIRECTION, RESET,
    };
    static const enum operation wake[] = {
        RESET, AVDD_ENABLED, VDDIO_ENABLED, AVDD_VOLTS, VDDIO_VOLTS,
        DIRECTION, DIRECTION, RESET,
    };
    assert(reads < 25 && op == (reads < 9 ? first[reads] : wake[(reads - 9) % 8]));
#else
    assert(op == reads % 5);
#endif
    ++reads;
    if (reads == expire)
        now = EXPIRED_NS;
    if (reads == fail)
        return -ETIMEDOUT;
    return value;
}
static int regulator_get_voltage(struct regulator *r)
{
    return sample(r == &avdd ? AVDD_VOLTS : VDDIO_VOLTS, r->uv);
}
static int regulator_is_enabled(struct regulator *r)
{
    return sample(r == &avdd ? AVDD_ENABLED : VDDIO_ENABLED, r->enabled);
}
static int gpiod_get_raw_value_cansleep(struct gpio_desc *gpio)
{
    assert(gpio == &reset);
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
    /* The pin readback can lag the output latch when reset is reasserted. */
    if (immediate_reads < reassertions) {
        assert(!gpio->raw && vddio.enabled && avdd.enabled);
        ++immediate_reads;
        if (!strcmp(scenario, "reassert-invalid"))
            return sample(RESET, 2);
        if (!strcmp(scenario, "high-to-low"))
            return sample(RESET, 1);
    }
    if (reassertions && !strcmp(scenario, "reassert-stuck"))
        return sample(RESET, 1);
#endif
    return sample(RESET, gpio->raw);
}
static bool gpiod_is_active_low(struct gpio_desc *gpio)
{
    return gpio->active_low;
}
#ifdef CONFIG_SHIBA_RAM_TOUCH_RESET
static int gpiod_get_direction(struct gpio_desc *gpio)
{
    assert(gpio == &reset);
    return sample(DIRECTION, direction);
}
static int gpiod_direction_output(struct gpio_desc *gpio, int value)
{
    assert(gpio == &reset && gpio->active_low && value == 1);
    assert(shiba_ram_acpm_ready(0) && !drives && !gpio->raw);
    assert(!avdd.enabled && !vddio.enabled && avdd.uv == 3300000 && vddio.uv == 1800000);
    ++drives;
    int ret = sample(DRIVE, 0);
    if (!ret) {
        direction = !strcmp(scenario, "stuck-input");
        gpio->raw = !strcmp(scenario, "stuck-high");
    }
    return ret;
}
#endif

#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER
#define noinline __attribute__((noinline))
static unsigned errors;
#define pr_err(...) ((void)++errors)
#define S2MPG14_PMIC_L4CTRL 0x2e
#define S2MPG14_PMIC_L25CTRL 0x43
struct regmap { int id; };
static struct regmap pmic, other_map;
static unsigned updates, samples, delays, fault, corrupt, skip, error_at, logged;
static unsigned posted, recovered, verified;
static char sequence[16];
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
static unsigned edges, release_waits, edge_logs;
bool shiba_ram_touch_drive(int value);
static int gpiod_set_value_cansleep(struct gpio_desc *gpio, int logical)
{
    /* The consumer sees active-low logical levels. The pin driver sees raw. */
    int raw = !logical;
    assert(gpio == &reset && gpio->active_low && !direction && drives == 1);
    assert(vddio.enabled && avdd.enabled && updates == wakes * 4 + 2);
    assert(logged == updates);
    assert(delays == (wakes + 1) * 2 && logical == (int)(edges % 2));
    assert(edges < (wakes + 1) * 2);
    ++edges;
    current = &other;
    assert(!shiba_ram_touch_drive(raw));
    current = &pid1;
    assert(!shiba_ram_touch_drive(!raw));
    if (raw && !strcmp(scenario, "release-expired")) {
        now = EXPIRED_NS;
        assert(!shiba_ram_touch_drive(raw));
        return -ETIME;
    }
    if (raw && !strcmp(scenario, "release-skipped"))
        return 0; /* GPIO core reported success without calling the provider. */
    if (!raw) {
        ++reassertions;
        at_reassert = reads;
    }
    if (!raw && !strcmp(scenario, "reassert-skipped")) {
        gpio->raw = 0; /* A matching readback alone cannot prove authorization. */
        return 0;
    }
    assert(shiba_ram_touch_drive(raw));
    assert(!shiba_ram_touch_drive(raw));
    gpio->raw = raw;
    if (raw && !strcmp(scenario, "release-error"))
        return -EIO;
    if (!raw && !strcmp(scenario, "reassert-error"))
        return -EIO;
    return 0;
}
#endif
bool shiba_ram_touch_update(unsigned int reg, unsigned int mask, unsigned int val);
static struct regmap *regulator_get_regmap(struct regulator *r)
{
    assert(r == &avdd || r == &vddio);
    if (!strcmp(scenario, "map-null"))
        return NULL;
    if (!strcmp(scenario, "map-error"))
        return ERR_PTR(-EOPNOTSUPP);
    if (r == &vddio && !strcmp(scenario, "map-mismatch"))
        return &other_map;
    return &pmic;
}
static int regmap_read(struct regmap *map, unsigned int reg, unsigned int *value)
{
    assert(map == &pmic && !reset.raw && !direction && drives == 1);
    assert(reg == 0x2e || reg == 0x43);
    ++samples;
    if (samples == fault || (posted == reg && !strcmp(scenario, "posted-unreadable")))
        return -ETIMEDOUT;
    *value = reg == 0x2e ? (avdd.enabled ? 0xfc : 0x3c) : (vddio.enabled ? 0xec : 0x2c);
    if (posted == reg) {
        *value |= 0xc0;
        if (!strcmp(scenario, "posted-drift")) *value ^= 1;
        if (!strcmp(scenario, "posted-mode")) *value ^= 0x40;
    }
    if (samples == corrupt)
        *value ^= 1;
    if (posted == reg && *value == (reg == 0x2e ? 0xfc : 0xec))
        verified = reg;
    return 0;
}
/* A posted error means hardware changed before regulator_enable failed.
 * Without a counted enable, only one verified mode clear is allowed. */
static int regmap_update_bits(struct regmap *map, unsigned reg, unsigned mask, unsigned val)
{
    assert(map == &pmic && reg == posted && reg == verified && !recovered);
    assert(reg && mask == 0xc0 && !val && !direction && !reset.raw);
    assert(shiba_ram_touch_update(reg, mask, val));
    assert(!shiba_ram_touch_update(reg, mask, val));
    recovered = reg;
    if (!strcmp(scenario, "posted-clear-error"))
        return -EIO;
    posted = 0;
    return 0;
}
static int change_supply(struct regulator *r, bool on)
{
    unsigned reg = r == &avdd ? 0x2e : 0x43;
    unsigned val = on ? 0xc0 : 0;
    assert(r == &avdd || r == &vddio);
    assert(!direction && !reset.raw && drives == 1 && r->enabled != on);
    assert(updates < sizeof(sequence) - 1);
    /* Uppercase denotes an enable and lowercase a disable. */
    sequence[updates++] = r == &avdd ? (on ? 'A' : 'a') : (on ? 'V' : 'v');
    if (updates == skip) {
        /* Core granted or released a reference without issuing an UPDATE. */
        r->enabled = on;
        return 0;
    }
    current = &other;
    assert(!shiba_ram_touch_update(reg, 0xc0, val));
    current = &pid1;
    assert(!shiba_ram_touch_update(reg ^ 1, 0xc0, val));
    assert(!shiba_ram_touch_update(reg, 0xff, val));
    assert(!shiba_ram_touch_update(reg, 0xc0, val ^ 0xc0));
    if (r == &avdd && on && !strcmp(scenario, "gate-expired")) {
        now = EXPIRED_NS;
        assert(!shiba_ram_touch_update(reg, 0xc0, val));
        return -ETIME;
    }
    assert(shiba_ram_touch_update(reg, 0xc0, val));
    assert(!shiba_ram_touch_update(reg, 0xc0, val));
    if (updates == error_at) {
        if (!strncmp(scenario, "posted-", 7)) {
            assert(on);
            posted = reg;
        }
        return -EIO;
    }
    r->enabled = on;
    return 0;
}
static int regulator_enable(struct regulator *r)
{
    return change_supply(r, true);
}
static int regulator_disable(struct regulator *r)
{
    return change_supply(r, false);
}
static void usleep_range(unsigned min, unsigned max)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
    if (min == 2000) {
        assert(max == 2100 && !reset.raw && !direction && vddio.enabled && avdd.enabled);
        assert(edges == 2 * wakes + 2 && settle_waits == wakes);
        assert(immediate_reads == wakes + 1 && reads == at_reassert + 1);
        ++settle_waits;
        now += min * 1000ULL;
        if (!strcmp(scenario, "reassert-timeout"))
            now = EXPIRED_NS;
        return;
    }
    if (min == 4000) {
        assert(max == 4100 && reset.raw && !direction && vddio.enabled && avdd.enabled);
        assert(edges == 2 * wakes + 1 && release_waits == wakes);
        ++release_waits;
        now += min * 1000ULL;
        if (!strcmp(scenario, "release-timeout"))
            now = EXPIRED_NS;
        if (!strcmp(scenario, "release-low"))
            reset.raw = 0;
        return;
    }
#endif
    assert(!reset.raw && !direction && vddio.enabled && max == min + 100);
    assert(min == (avdd.enabled ? 15000 : 3000));
    assert(delays % 2 == (unsigned)avdd.enabled);
    ++delays;
    now += min * 1000ULL;
    if ((!strcmp(scenario, "late-io") && delays == 1) ||
        (!strcmp(scenario, "late-analog") && delays == 2))
        now = EXPIRED_NS;
}
#endif

static struct device_node consumer, other_node;
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
typedef uint8_t u8;
typedef uint16_t u16;
struct spi_device { struct device dev; int irq; };
struct spi_transfer {
    const void *tx_buf;
    void *rx_buf;
    unsigned int len, speed_hz, bits_per_word, cs_change;
};
struct spi_message {
    struct spi_device *spi;
    struct { unsigned int count; struct spi_transfer *first; } transfers;
    unsigned int actual_length;
    int status;
};
static unsigned transfers, identities, waits;
static struct spi_device *touch_device;
#define to_spi_device(dev) ((struct spi_device *)(dev))
#undef cmpxchg
#define cmpxchg(p,x,y) __sync_val_compare_and_swap((p), (x), (y))
#define xchg(p,y) __atomic_exchange_n((p), (y), __ATOMIC_SEQ_CST)
#define spi_message_init_with_transfers(msg, xfer, n) do { \
    memset((msg), 0, sizeof(*(msg))); \
    (msg)->transfers.count = (n); (msg)->transfers.first = (xfer); \
} while (0)
#define list_is_singular(list) ((list)->count == 1)
#define list_first_entry(list, type, member) ((list)->first)
#define get_unaligned_le16(p) ((p)[0] | ((p)[1] << 8))
static u8 buffer[116];
static size_t allocated;
static void cleanup_kfree(void *p)
{
    u8 *buf = *(u8 **)p;
    assert(buf == (allocated ? buffer : NULL));
    allocated = 0;
}
static void *kzalloc(size_t len, int flags)
{
    assert(!allocated && len <= sizeof(buffer) && vddio.enabled && avdd.enabled);
#ifdef SHARED_SPI_TRANSFER
    assert(waits == wakes + 1);
#else
    assert(waits == wakes);
#endif
    assert(reset.raw || !strcmp(scenario, "spi-reset"));
    if (!strcmp(scenario, "spi-alloc"))
        return NULL;
    allocated = len;
    memset(buffer, 0, len);
    return buffer;
}
static void msleep(unsigned ms)
{
    assert(ms == 100 && waits == wakes && release_waits == wakes + 1);
    assert(reset.raw && vddio.enabled && avdd.enabled && edge_logs == 2 * wakes + 1);
    ++waits;
    now += ms * NSEC_PER_MSEC;
    if (!strcmp(scenario, "spi-timeout"))
        now = EXPIRED_NS;
    if (!strcmp(scenario, "spi-reset"))
        reset.raw = 0;
}
bool shiba_ram_spi_message(struct spi_message *msg);
"""
if has_irq:
    tap = runpy.run_path(str(here / 'ram-touch-irq.py'))
    berlin = (Path(sys.argv[1]) / 'drivers/input/touchscreen/goodix_berlin_core.c').read_text()
    start = berlin.index('struct goodix_berlin_ic_info_version {')
    end = berlin.index('struct goodix_berlin_event {', start)
    program += '#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ\n'
    program += 'typedef uint16_t __le16;\ntypedef uint32_t __le32;\n#define __packed __attribute__((packed))\n'
    program += berlin[start:end] + tap['fixture'] + '#endif\n'
program += r"""
static int spi_sync(struct spi_device *spi, struct spi_message *msg)
{
    static const u8 request[36] = {0xf1, 0, 1, 0, 0x14, 0xff, 0xff, 0xff};
    assert(spi == touch_device && shiba_ram_acpm_ready(wakes));
    assert(reset.raw && !direction && vddio.enabled && avdd.enabled);
    assert(waits == wakes + 1 && edge_logs == 2 * wakes + 1);
    assert(msg->transfers.count == 1);
    struct spi_transfer *xfer = msg->transfers.first;
    assert(allocated == xfer->len * 2 && xfer->tx_buf == buffer && !xfer->cs_change);
    assert(xfer->bits_per_word == 8 && xfer->speed_hz == 6240000);
    msg->spi = spi;
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
    if (transfers == 3)
        return tap_transfer(msg, xfer);
#endif
    assert(transfers == wakes && xfer->rx_buf == buffer + sizeof(request));
    assert(xfer->len == sizeof(request) && !memcmp(xfer->tx_buf, request, sizeof(request)));
    ++transfers;
    /* A different message must not consume the queued request. The driver
     * can run on a worker. Any malformed queued request consumes its grant. */
    current = &other;
    struct spi_message copy = *msg;
    assert(!shiba_ram_spi_message(NULL) && !shiba_ram_spi_message(&copy));
    if (!strncmp(scenario, "spi-bad-", 8)) {
        struct spi_transfer original = *xfer;
        const char *bad = scenario + 8;
        if (!strcmp(bad, "extra")) ++msg->transfers.count;
        else if (!strcmp(bad, "empty")) --msg->transfers.count;
        else if (!strcmp(bad, "len")) --xfer->len;
        else if (!strcmp(bad, "tx")) xfer->tx_buf = NULL;
        else if (!strcmp(bad, "rx")) xfer->rx_buf = NULL;
        else if (!strcmp(bad, "word")) xfer->bits_per_word = 16;
        else if (!strcmp(bad, "speed")) --xfer->speed_hz;
        else if (!strcmp(bad, "cs")) xfer->cs_change = 1;
        else if (!strcmp(bad, "write")) buffer[0] = 0xf0;
        else if (!strcmp(bad, "address")) buffer[4] ^= 1;
        else if (!strcmp(bad, "dummy")) buffer[7] ^= 1;
        else if (!strcmp(bad, "tail")) buffer[35] ^= 1;
        else assert(0);
        assert(!shiba_ram_spi_message(msg));
        msg->transfers.count = 1;
        *xfer = original;
        memcpy(buffer, request, sizeof(request));
        assert(!shiba_ram_spi_message(msg));
        current = &pid1;
        return -EOPNOTSUPP;
    }
    if (strcmp(scenario, "spi-skipped")) {
        assert(shiba_ram_spi_message(msg));
        assert(!shiba_ram_spi_message(msg));
    }
    current = &pid1;
    if (!strcmp(scenario, "spi-expired"))
        now = EXPIRED_NS;
    if (!strcmp(scenario, "spi-error"))
        return -EIO;
    msg->actual_length = xfer->len - !strcmp(scenario, "spi-short");
    msg->status = !strcmp(scenario, "spi-status") ? -EIO : 0;
    /* Model a synthetic version record with an independent little-endian sum. */
    u8 *record = (u8 *)xfer->rx_buf + 8;
    memset(record, 0, 28);
    if (strcmp(scenario, "spi-zero")) {
        for (unsigned i = 0; i < 26; ++i)
            record[i] = i + 1;
    }
    if (!strcmp(scenario, "spi-ff"))
        memset(record, 0xff, 26);
    if (wakes && !strcmp(scenario, "spi-drift"))
        record[0] ^= 1;
    unsigned sum = 0;
    for (unsigned i = 0; i < 26; ++i)
        sum += record[i];
    record[26] = sum;
    record[27] = sum >> 8;
    if (!strcmp(scenario, "spi-checksum"))
        record[27] ^= 1;
    return 0;
}
#endif
static unsigned requested;
static bool of_machine_is_compatible(const char *machine)
{
    assert(!strcmp(machine, "google,ZUMA SHIBA"));
    return strcmp(scenario, "probe-machine") != 0;
}
static bool shiba_spi20_adapter_ready(void)
{
    return strcmp(scenario, "probe-adapter") != 0;
}
static struct device_node *of_find_node_by_path(const char *path)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
    assert(!strcmp(path, "/usi@111d00c0/spi@111d0000/touch@0"));
#else
    assert(!strcmp(path, "/shiba-ram-consumer"));
#endif
    return strcmp(scenario, "probe-missing") ? &consumer : NULL;
}
static void *devm_kzalloc(struct device *dev, size_t len, int flags)
{
    return strcmp(scenario, "probe-alloc") ? calloc(1, len) : NULL;
}
static struct regulator *devm_regulator_get_optional(struct device *dev, const char *name)
{
    assert(dev->of_node == &consumer);
    if (++requested == 1) {
        assert(!strcmp(name, "avdd"));
        return strcmp(scenario, "probe-avdd") ? &avdd : ERR_PTR(-EPROBE_DEFER);
    }
    assert(requested == 2 && !strcmp(name, "vddio"));
    return strcmp(scenario, "probe-vddio") ? &vddio : ERR_PTR(-ENODEV);
}
static struct gpio_desc *devm_gpiod_get(struct device *dev, const char *name, int flags)
{
    assert(++requested == 3 && !strcmp(name, "reset") && flags == GPIOD_ASIS);
    return strcmp(scenario, "probe-reset") ? &reset : ERR_PTR(-EBUSY);
}
#undef pr_info
static char previous[128], event[128];
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER
static void check_log(void)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
    if (!strncmp(event, "tap ", 4))
        tap_log(event);
#endif
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
    if (!strncmp(event, "identity ", 9)) {
        char expected[128];
        assert(transfers == wakes + 1 && identities == wakes && edge_logs == 2 * wakes + 1);
        assert(reset.raw && vddio.enabled && avdd.enabled);
        ++identities;
        snprintf(expected, sizeof(expected), "identity step=%u bytes=28 checksum=ok match=1\n", wakes);
        assert(!strcmp(event, expected));
    }
#endif
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
    if (!strncmp(event, "release ", 8) || !strncmp(event, "reassert ", 9)) {
        char expected[128];
        int high = !(edge_logs % 2);
        assert(logged == wakes * 4 + 2 && release_waits == wakes + 1);
        ++edge_logs;
        assert(reset.raw == high && edges == edge_logs);
        if (high)
            snprintf(expected, sizeof(expected), "release step=%u raw=1\n", wakes);
        else {
            assert(settle_waits == wakes + 1 && reads == at_reassert + 3);
            snprintf(expected, sizeof(expected), "reassert step=%u immediate=%d raw=0\n",
                     wakes, !strcmp(scenario, "high-to-low"));
        }
        assert(!strcmp(event, expected));
    }
#endif
    if (!strncmp(event, "power ", 6)) {
        char expected[128];
        unsigned i = logged++ % 4;
        snprintf(expected, sizeof(expected), "power step=%u ldo4=0x%02x ldo25=0x%02x reset=0\n",
                 wakes, i == 1 ? 0xfc : 0x3c, i == 3 ? 0x2c : 0xec);
        assert(!strcmp(event, expected));
    }
}
#else
#define check_log() ((void)0)
#endif
#define pr_info(...) do { memcpy(previous, event, sizeof(event)); \
                          snprintf(event, sizeof(event), __VA_ARGS__); check_log(); } while (0)
"""
program += driver[driver.index('struct shiba_ram_consumer {'):driver.index('static DEVICE_ATTR_RO')]
program += irq['fn'](driver, 'shiba_ram_consumer_probe')
if 'shiba_ram_platform_probe(' in driver:
    program += '#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY\n'
    program += irq['fn'](driver, 'shiba_ram_spi_probe')
    program += '#else\n' + irq['fn'](driver, 'shiba_ram_platform_probe') + '#endif\n'
else:
    program += '#define shiba_ram_platform_probe shiba_ram_consumer_probe\n'
program += r"""

static void cycle(struct device *dev)
{
    char text[64];
    unsigned before = reads;
    pm_suspend_target_state = PM_SUSPEND_TO_IDLE;
    assert(!ram_begin());
    assert(!ram_key_prepare_late());
    assert(zuma_ram_key_wake(&irq1, true) == -EBUSY);
    assert(!s3c2410wdt_zuma_sleep(&cl0, false));
    ram_check();
    assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == before);
    now += 2 * NSEC_PER_SEC;
    s2idle_state = S2IDLE_STATE_ENTER;
    wake_timeout(&wake_timer);
    s2idle_state = 0;
    ram_end();
    assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == before);
    pm_suspend_target_state = PM_SUSPEND_ON;
}

#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER
static void exercise_power(struct device *dev)
{
    char text[64] = {};
    direction = strcmp(scenario, "output") != 0;
    if (!strcmp(scenario, "avdd-on")) avdd.enabled = 1;
    if (!strcmp(scenario, "vddio-on")) vddio.enabled = 1;
    sscanf(scenario, "read-%u", &fault);
    /* Nine preflight operations precede the GPIO readbacks. */
    if (sscanf(scenario, "gpio-%u", &fail) == 1) fail += 9;
    sscanf(scenario, "selector-%u", &corrupt);
    sscanf(scenario, "error-%u", &error_at);
    if (!strncmp(scenario, "posted-", 7))
        error_at = !strcmp(scenario, "posted-1") ? 1 : 2;
    sscanf(scenario, "skip-%u", &skip);
    for (unsigned step = 0; step < 3; ++step) {
        unsigned first = updates;
        assert(!shiba_ram_touch_update(0x43, 0xc0, 0xc0));
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
        assert(!shiba_ram_touch_drive(0) && !shiba_ram_touch_drive(1));
#endif
        int ret = shiba_ram_consumer_show(dev, NULL, text);
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
        assert(!shiba_ram_touch_drive(0) && !shiba_ram_touch_drive(1));
#endif
        assert(!touch_gate.reg);
        assert(!shiba_ram_touch_update(0x2e, 0xc0, 0xc0));
        assert(!shiba_ram_touch_update(0x43, 0xc0, 0));
        assert(!shiba_ram_touch_update(0x2e, 0xc0, 0));
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
        assert(!pending_identity && !allocated);
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
        assert(!handler && !enabled && !token && !unlazy && freed == registrations);
        if (step < 2)
            assert(!operations && !registrations && !ready);
        if (step == 2 && !strncmp(scenario, "irq-", 4) && strncmp(scenario, "irq-ok-", 7)) {
            assert(injected && !success && ret < 0 && !*text && identities == 3);
            assert(!strcmp(sequence + first, "VAav") && !avdd.enabled && !vddio.enabled);
            assert(!reset.raw && !direction && reassertions == 3 && settle_waits == 3);
            unsigned calls = reads + updates + samples + operations;
            now = 6 * NSEC_PER_SEC;
            assert(shiba_ram_consumer_show(dev, NULL, text) < 0);
            assert(calls == reads + updates + samples + operations);
            return;
        }
#endif
        if (!strncmp(scenario, "spi-", 4) && (step || strcmp(scenario, "spi-drift"))) {
            bool before = !strcmp(scenario, "spi-timeout") || !strcmp(scenario, "spi-reset") ||
                          !strcmp(scenario, "spi-alloc");
            assert(ret < 0 && !*text && transfers == step + !before && identities == step);
            assert(!strcmp(sequence + first, "VAav") && !avdd.enabled && !vddio.enabled);
            assert(!reset.raw && !direction && reassertions == step + 1 && settle_waits == step + 1);
            unsigned calls = reads + updates + samples;
            now = 6 * NSEC_PER_SEC;
            assert(shiba_ram_consumer_show(dev, NULL, text) < 0);
            assert(calls == reads + updates + samples && transfers == step + !before);
            return;
        }
#endif
        if (strcmp(scenario, "input") && strcmp(scenario, "output") &&
            strcmp(scenario, "high-to-low") && strcmp(scenario, "spi-drift") &&
            strncmp(scenario, "irq-", 4)) {
            assert(ret < 0);
            if (error_at || skip) {
                const char *expected = error_at == 1 ? "V" : error_at == 2 ? "VAv" :
                                       skip == 1 ? "Vv" : "VAav";
                assert(!strcmp(sequence, expected));
                if (!strcmp(scenario, "posted-clear-error"))
                    assert(recovered == 0x2e && posted == 0x2e && errors == 1);
                else if (!strcmp(scenario, "posted-1") || !strcmp(scenario, "posted-2"))
                    assert(recovered == (error_at == 1 ? 0x43 : 0x2e) && !posted);
                else
                    assert(!recovered);
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
            } else if (!strncmp(scenario, "release-", 8) || !strncmp(scenario, "reassert-", 9)) {
                assert(edges == 2 && !reset.raw && !direction);
                assert(reassertions == 1 && immediate_reads == 1 && settle_waits == 1);
                assert(edge_logs == (unsigned)!strncmp(scenario, "reassert-", 9));
                assert(errors == (edge_logs || !strcmp(scenario, "release-timeout") ||
                                  !strcmp(scenario, "release-expired")));
                assert(!strcmp(sequence, "VAav") && !avdd.enabled && !vddio.enabled);
#endif
            } else if (!strcmp(scenario, "gate-expired") || !strncmp(scenario, "late-", 5)) {
                const char *expected = !strcmp(scenario, "late-io") ? "Vv" :
                                       !strcmp(scenario, "late-analog") ? "VAav" : "VAv";
                assert(!strcmp(sequence, expected) && !avdd.enabled && !vddio.enabled);
            } else if (fault || corrupt || fail) {
                unsigned pos = fail ? fail - 9 : fault + corrupt;
                assert(fail ? reads >= fail : samples >= pos);
                assert(!strcmp(sequence, pos <= 2 ? "" : pos <= 4 ? "Vv" : "VAav"));
                assert(!avdd.enabled && !vddio.enabled && !recovered);
            } else {
                assert(!updates);
            }
            unsigned calls = reads + updates + samples;
            assert(shiba_ram_consumer_show(dev, NULL, text) < 0);
            assert(calls == reads + updates + samples);
            return;
        }
#ifdef CONFIG_SHIBA_RAM_TOUCH_RELEASE
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
        if (step == 2)
            assert(ret == 8 && !strcmp(text, "tap-off\n") && ready && success);
        else
#endif
            assert(ret == 13 && !strcmp(text, "identity-off\n"));
        assert(transfers == step + 1 && identities == step + 1);
        text[0] = 0;
#else
        assert(ret == 10 && !strcmp(text, "reset-off\n"));
#endif
        assert(edges == (step + 1) * 2 && edge_logs == edges && release_waits == step + 1);
        assert(reassertions == step + 1 && immediate_reads == step + 1 && settle_waits == step + 1);
#else
        assert(ret == 10 && !strcmp(text, "cycle-off\n"));
#endif
        assert(!strcmp(sequence + first, "VAav"));
        assert(!avdd.enabled && !vddio.enabled && !posted && !recovered && !errors);
        assert(!reset.raw && !direction && drives == 1);
        assert(delays == (step + 1) * 2 && logged == (step + 1) * 4);
        assert(samples == (step + 1) * 10);
        unsigned calls = reads + samples + updates;
        assert(shiba_ram_consumer_show(dev, NULL, text) < 0);
        if (step < 2)
            cycle(dev);
        assert(calls == reads + samples + updates);
    }
}
#elif defined(CONFIG_SHIBA_RAM_TOUCH_RESET)
static void exercise_reset(struct device *dev)
{
    char text[64] = {};
    unsigned end = 0;
    direction = strcmp(scenario, "output") != 0;
    if (!strcmp(scenario, "high")) end = 5;
    else if (!strcmp(scenario, "avdd-on")) { avdd.enabled = 1; end = 2; }
    else if (!strcmp(scenario, "vddio-on")) { vddio.enabled = 1; end = 3; }
    else if (!strcmp(scenario, "avdd-uv")) { avdd.uv++; end = 4; }
    else if (!strcmp(scenario, "vddio-uv")) { vddio.uv--; end = 5; }
    else if (!strcmp(scenario, "bad-direction")) { direction = 2; end = 6; }
    else if (!strcmp(scenario, "stuck-input")) end = 8;
    else if (!strcmp(scenario, "stuck-high")) end = 9;
    else if (sscanf(scenario, "fail-%u", &fail) == 1) end = fail;
    else if (sscanf(scenario, "late-%u", &expire) == 1) end = expire;

    for (unsigned step = 0; step < 3; ++step) {
        /* Step zero has nine operations. Each wake omits the output call. */
        unsigned checkpoint = 9 + step * 8;
        if (step == 1 && !strcmp(scenario, "drift-input")) { direction = 1; end = reads + 6; }
        if (step == 2 && !strcmp(scenario, "wake-high")) { reset.raw = 1; end = reads + 1; }
        int initial = direction;
        event[0] = '\0';
        int ret = shiba_ram_consumer_show(dev, NULL, text);
        if (end && end <= checkpoint) {
            assert(ret < 0 && !event[0] && reads == end);
            assert(drives == (end >= 7));
            /* Restore valid inputs and time. A failed step must stay terminal. */
            now = 6 * NSEC_PER_SEC;
            reset.raw = direction = 0;
            avdd = (struct regulator){3300000, 0};
            vddio = (struct regulator){1800000, 0};
            assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == end);
            return;
        }
        assert(ret == 11 && !strcmp(text, "output-low\n"));
        assert(drives == 1 && !direction && !reset.raw && reads == checkpoint);
        char expected[128];
        snprintf(expected, sizeof(expected), "reset step=%u before=%d after=0 raw=0\n",
                 step, initial);
        assert(!strcmp(previous, expected));
        assert(shiba_ram_consumer_show(dev, NULL, text) < 0 && reads == checkpoint);
        if (step < 2)
            cycle(dev);
    }
    assert(!end && (!strcmp(scenario, "input") || !strcmp(scenario, "output")));
}
#endif

int main(int argc, char **argv)
{
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
    struct spi_device pdev = { .dev.of_node = &consumer };
#else
    struct platform_device pdev = { .dev.of_node = &consumer };
#endif
    char text[64] = {};
    assert(argc == 2);
    scenario = argv[1];
    pm_suspend_target_state = PM_SUSPEND_ON;
    now = NSEC_PER_SEC;
    if (!strcmp(scenario, "active-high"))
        reset.active_low = false;
    if (!strcmp(scenario, "high") || !strcmp(scenario, "drift-high"))
        reset.raw = 1;
    if (!strcmp(scenario, "probe-other"))
        pdev.dev.of_node = &other_node;
#ifdef CONFIG_SHIBA_RAM_TOUCH_IDENTITY
    touch_device = &pdev;
#ifdef CONFIG_SHIBA_RAM_TOUCH_IRQ
    pdev.irq = inject("irq-missing") ? 0 : 89;
#endif
    int ret = shiba_ram_spi_probe(&pdev);
#else
    int ret = shiba_ram_platform_probe(&pdev);
#endif
    assert(!reads);
    if (!reset.active_low || !strncmp(scenario, "probe-", 6)) {
        int error = -ENODEV;
        unsigned requests = 0;
        if (!strcmp(scenario, "probe-alloc")) error = -ENOMEM;
        if (!strcmp(scenario, "probe-avdd")) { error = -EPROBE_DEFER; requests = 1; }
        if (!strcmp(scenario, "probe-vddio")) requests = 2;
        if (!strcmp(scenario, "probe-reset")) { error = -EBUSY; requests = 3; }
        if (!reset.active_low) { error = -EINVAL; requests = 3; }
        assert(ret == error && requested == requests && !pdev.dev.data && !event[0]);
        return 0;
    }
    assert(!ret && requested == 3 && pdev.dev.data);
    assert(!strcmp(event, "acquired GPP21-2 active-low AVDD VDDIO\n"));
    current = &other;
    assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && !reads);
    current = &pid1;
    now = EXPIRED_NS;
    assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && !reads);
    now = NSEC_PER_SEC;
#ifdef CONFIG_SHIBA_RAM_TOUCH_POWER
    exercise_power(&pdev.dev);
#elif defined(CONFIG_SHIBA_RAM_TOUCH_RESET)
    exercise_reset(&pdev.dev);
#else
    for (unsigned step = 0; step < 3; step++) {
        event[0] = '\0';
        /* Reject invalid levels independently of the cross-wake comparison. */
        unsigned fault_step = !strcmp(scenario, "raw-invalid") ? 0 : 1;
        if (step == fault_step && strcmp(scenario, "low") && strcmp(scenario, "high")) {
            if (!strncmp(scenario, "drift-", 6)) reset.raw ^= 1;
            else if (!strcmp(scenario, "raw-invalid")) reset.raw = 2;
            else if (!strcmp(scenario, "avdd-uv")) avdd.uv--;
            else if (!strcmp(scenario, "vddio-uv")) vddio.uv++;
            else if (!strcmp(scenario, "avdd-on")) avdd.enabled = 1;
            else if (!strcmp(scenario, "vddio-on")) vddio.enabled = 1;
            else if (!strncmp(scenario, "late-", 5)) expire = reads + scenario[5] - '0';
            else if (!strncmp(scenario, "fail-", 5)) fail = reads + scenario[5] - '0';
            else assert(0);
            assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0);
            if (expire || fail) assert(reads == expire + fail);
            assert(!event[0]);
            unsigned before = reads;
            now = 4 * NSEC_PER_SEC;
            reset.raw = !strcmp(scenario, "drift-high");
            avdd = (struct regulator){3300000, 0};
            vddio = (struct regulator){1800000, 0};
            assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && reads == before);
            return 0;
        }
        assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) == 6 && !strcmp(text, "match\n"));
        char expected[128];
        snprintf(expected, sizeof(expected), "step=%u reset_raw=%d avdd_uv=3300000 "
                 "vddio_uv=1800000 enabled=0\n", step, reset.raw);
        assert(!strcmp(event, expected) && reads == (step + 1) * 5);
        assert(shiba_ram_consumer_show(&pdev.dev, NULL, text) < 0 && reads == (step + 1) * 5);
        if (step < 2)
            cycle(&pdev.dev);
    }
#endif
    return 0;
}
"""
cases = ['low', 'high', 'active-high', 'drift-low', 'drift-high', 'raw-invalid',
         'avdd-uv', 'vddio-uv', 'avdd-on', 'vddio-on']
cases.extend('probe-' + cause for cause in ('machine', 'adapter', 'missing', 'other', 'alloc',
                                             'avdd', 'vddio', 'reset'))
cases.extend(f'{kind}-{i}' for kind in ('late', 'fail') for i in range(1, 6))
irq['run'](program, cases)
print('Passed', len(cases), 'RAM touch consumer probe, read and failure cases.')

if has_reset:
    reset_cases = ['input', 'output', 'bad-direction', 'stuck-input', 'stuck-high',
                   'drift-input', 'wake-high']
    reset_cases.extend(case for case in cases if case.startswith(('probe-', 'avdd-', 'vddio-'))
                       or case in ('high', 'active-high'))
    reset_cases.extend(f'{kind}-{i}' for kind in ('late', 'fail') for i in range(1, 26))
    irq['run']('#define CONFIG_SHIBA_RAM_TOUCH_RESET 1\n' + program, reset_cases)
    print('Passed', len(reset_cases), 'RAM reset assertion and wake checks.')

if has_power:
    power_cases = ['input', 'output', 'high', 'active-high', 'avdd-on', 'vddio-on',
                   'map-null', 'map-error', 'map-mismatch', 'posted-1', 'posted-2', 'posted-unreadable',
                   'posted-drift', 'posted-mode', 'posted-clear-error', 'late-io',
                   'late-analog', 'gate-expired']
    power_cases.extend(f'{kind}-{i}' for kind in ('read', 'selector', 'gpio') for i in range(1, 11))
    power_cases.extend(f'{kind}-{i}' for kind in ('error', 'skip') for i in range(1, 5))
    irq['run']('#define CONFIG_SHIBA_RAM_TOUCH_RESET 1\n'
               '#define CONFIG_SHIBA_RAM_TOUCH_POWER 1\n' + program, power_cases)
    print('Passed', len(power_cases), 'RAM touch supply cycling and failure checks.')

if has_release:
    release_cases = power_cases + [
        'release-error', 'reassert-error', 'release-timeout', 'release-low',
        'release-expired', 'release-skipped', 'reassert-skipped', 'high-to-low',
        'reassert-stuck', 'reassert-invalid', 'reassert-timeout',
    ]
    release_cases.extend(f'gpio-{i}' for i in range(11, 16))
    irq['run']('#define CONFIG_SHIBA_RAM_TOUCH_RESET 1\n'
               '#define CONFIG_SHIBA_RAM_TOUCH_POWER 1\n'
               '#define CONFIG_SHIBA_RAM_TOUCH_RELEASE 1\n' + program, release_cases)
    print('Passed', len(release_cases), 'RAM reset release and reassertion checks.')

if has_identity:
    identity_cases = release_cases + [
        'spi-expired', 'spi-skipped', 'spi-error', 'spi-short', 'spi-zero',
        'spi-checksum', 'spi-drift', 'spi-ff', 'spi-status', 'spi-alloc',
        'spi-reset', 'spi-timeout', 'gpio-16', 'gpio-17',
    ]
    identity_cases.extend('spi-bad-' + kind for kind in (
        'extra', 'empty', 'len', 'tx', 'rx', 'word', 'speed', 'cs',
        'write', 'address', 'dummy', 'tail',
    ))
    identity_cases.extend(case for case in cases if case.startswith('probe-'))
    identity_program = ('#define CONFIG_SHIBA_RAM_TOUCH_RESET 1\n'
                        '#define CONFIG_SHIBA_RAM_TOUCH_POWER 1\n'
                        '#define CONFIG_SHIBA_RAM_TOUCH_RELEASE 1\n'
                        '#define CONFIG_SHIBA_RAM_TOUCH_IDENTITY 1\n' + program)
    irq['run'](identity_program, identity_cases)
    print('Passed', len(identity_cases), 'RAM SPI identity and cleanup checks.')

if has_irq:
    tap_cases = identity_cases + ['irq-' + name for name in tap['cases']]
    irq['run']('#define CONFIG_SHIBA_RAM_TOUCH_IRQ 1\n' + identity_program, tap_cases)
    print('Passed', len(tap_cases), 'RAM touch IRQ, frame, acknowledgement and cleanup checks.')

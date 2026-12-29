"""Exercise the Berlin IC-info parser and IRQ handler with both contact formats."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/input/touchscreen/goodix_berlin_core.c').read_text()
definitions = source.split('#define GOODIX_BERLIN_MAX_TOUCH', 1)[1]
definitions = '#define GOODIX_BERLIN_MAX_TOUCH' + definitions.split(
    'static bool goodix_berlin_checksum_valid', 1
)[0]
names = (
    'goodix_berlin_checksum_valid', 'goodix_berlin_parse_ic_info',
    'goodix_berlin_get_remaining_contacts', 'goodix_berlin_report_state',
    'goodix_berlin_touch_handler', 'goodix_berlin_irq',
)
functions = '\n'.join(
    re.search(rf'^static \w+ {name}\(.*?^\}}', source, re.M | re.S).group()
    for name in names
)

prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16, __le16;
typedef uint32_t u32, __le32;
typedef int irqreturn_t;
#define IRQ_HANDLED 1
#define __packed __attribute__((packed))
#define BIT(n) (1u << (n))
#define GENMASK(high, low) (((1u << ((high) - (low) + 1)) - 1) << (low))
#define FIELD_GET(mask, value) (((mask) & (value)) >> __builtin_ctz(mask))
#define offsetofend(type, field) (offsetof(type, field) + sizeof(((type *)0)->field))
#define le32_to_cpu(value) (value)
#define le16_to_cpu(value) (value)
#define __le16_to_cpu(value) (value)
#define IS_ENABLED(option) (option)
#define check_format(fmt) assert(!CONFIG_SHIBA_RAM_TOUCH_INPUT || !strstr(fmt, "%*ph"))
#define dev_warn_once(...) ((void)0)
#define dev_warn_ratelimited(dev, fmt, ...) check_format(fmt)
#define dev_err_ratelimited(...) ((void)0)
#define dev_warn(...) ((void)0)
#define dev_err(dev, fmt, ...) check_format(fmt)
#define dev_info(...) ((void)0)
#define MT_TOOL_FINGER 0
#define ABS_MT_TOUCH_MAJOR 0x30
#define TOUCH_ADDR 0x12340

struct touchscreen_properties { int unused; };
struct regmap { u8 packet[150]; size_t length; int reads, acks; };
struct input_dev { int x[10], y[10], w[10], slot, reported, frames; };

static u16 get_unaligned_le16(const u8 *data)
{
    return data[0] | (data[1] << 8);
}

static void put_le16(u8 *dst, u16 v)
{
    dst[0] = v & 0xff;
    dst[1] = v >> 8;
}

static int regmap_raw_read(struct regmap *map, u32 addr, void *dst, size_t len)
{
    assert(addr >= TOUCH_ADDR && addr - TOUCH_ADDR + len <= map->length);
    memcpy(dst, map->packet + addr - TOUCH_ADDR, len);
    map->reads++;
    return 0;
}

static int regmap_write(struct regmap *map, u32 addr, unsigned int value)
{
    assert(addr == TOUCH_ADDR && value == 0);
    map->acks++;
    return 0;
}

static void input_mt_slot(struct input_dev *dev, int slot) { dev->slot = slot; }
static void input_mt_report_slot_state(struct input_dev *dev, int type, bool active)
{
    assert(type == MT_TOOL_FINGER && active);
    dev->reported++;
}
static void touchscreen_report_pos(struct input_dev *dev, struct touchscreen_properties *props,
                                   int x, int y, bool mt)
{
    assert(mt);
    dev->x[dev->slot] = x;
    dev->y[dev->slot] = y;
}
static void input_report_abs(struct input_dev *dev, int code, int value)
{
    assert(code == ABS_MT_TOUCH_MAJOR);
    dev->w[dev->slot] = value;
}
static void input_mt_sync_frame(struct input_dev *dev) { dev->frames++; }
static void input_sync(struct input_dev *dev) {}

struct goodix_berlin_core;
static int goodix_berlin_request_handle_reset(struct goodix_berlin_core *cd)
{
    assert(!"unexpected reset request");
    return -EINVAL;
}
"""

cases = r"""
static void sum_bytes(u8 *packet, size_t len)
{
    u16 sum = 0;
    for (size_t i = 0; i < len; i++)
        sum += packet[i];
    put_le16(packet + len, sum);
}

static int layout(struct goodix_berlin_core *cd, u16 len, u16 header, u16 point)
{
    u8 info[140] = {0};
    put_le16(info, len);
    /* No scan-rate or frequency tables. The misc section starts at 37. */
    info[81] = 0x40;
    info[82] = 0x23;
    info[83] = 0x01;
    put_le16(info + 85, header);
    put_le16(info + 87, point);
    return goodix_berlin_parse_ic_info(cd, info, len);
}

static void frame(unsigned int stride, unsigned int contacts, bool corrupt)
{
    struct regmap map = { .length = sizeof(map.packet) };
    struct input_dev input = {0};
    struct goodix_berlin_core cd = { .regmap = &map, .input_dev = &input };
    assert(layout(&cd, 140, 8, stride) == 0);
    map.packet[0] = 0x80;
    map.packet[2] = contacts;
    sum_bytes(map.packet, 6);

    for (unsigned int i = 0; i < contacts; i++) {
        u8 *point = map.packet + 8 + i * stride;
        point[0] = i << 4;
        put_le16(point + 2, 100 + i);
        put_le16(point + 4, 1200 + i);
        put_le16(point + 6, 20 + i);
        if (stride == 14)
            memset(point + 8, 0x5a + i, 6);
    }
    sum_bytes(map.packet + 8, contacts * stride);
    if (corrupt)
        map.packet[8 + contacts * stride] ^= 1;

    assert(goodix_berlin_irq(0, &cd) == IRQ_HANDLED);
    assert(map.acks == 1);
    assert(map.reads == (contacts > 2 ? 2 : 1));
    assert(input.frames == (corrupt ? 0 : 1));
    assert(input.reported == (corrupt ? 0 : contacts));
    if (corrupt) {
        map.packet[6] ^= 1;
        assert(goodix_berlin_irq(0, &cd) == IRQ_HANDLED);
        assert(map.acks == 2 && !input.frames && !input.reported);
    }
    if (!corrupt)
        for (unsigned int i = 0; i < contacts; i++) {
            assert(input.x[i] == 100 + i);
            assert(input.y[i] == 1200 + i);
            assert(input.w[i] == 20 + i);
        }
}

int main(void)
{
    frame(8, 2, false);
    frame(14, 2, false);
    frame(14, 10, false);
    frame(14, 0, false);
    frame(14, 2, true);
    struct goodix_berlin_core cd = {0};
    assert(layout(&cd, 140, 0, 0) == 0);
    assert(layout(&cd, 90, 8, 8) == -EINVAL);
    assert(layout(&cd, 140, 10, 8) == -EINVAL);
    assert(layout(&cd, 140, 8, 7) == -EINVAL);
    assert(layout(&cd, 140, 8, 15) == -EINVAL);
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix='shiba-goodix-contacts-') as tmp:
    test = Path(tmp) / 'test.c'
    binary = Path(tmp) / 'test'
    test.write_text('\n'.join((prefix, definitions, functions, cases)))
    for ram in range(2 if 'CONFIG_SHIBA_RAM_TOUCH_INPUT' in source else 1):
        subprocess.run(
            ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
             f'-DCONFIG_SHIBA_RAM_TOUCH_INPUT={ram}', '-Wno-sign-compare', str(test), '-o', str(binary)],
            check=True,
        )
        subprocess.run([str(binary)], check=True, cwd=tmp)

print('Berlin IC-info bounds, compact and extended contacts, release and checksum passed')

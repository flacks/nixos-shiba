"""Exercise the trial's actual command and restore logic against a DSIM model."""

from pathlib import Path
import subprocess
import sys
import tempfile


driver = Path(sys.argv[1]) / "drivers/soc/samsung/shiba-dsim-brightness.c"
if not driver.is_file():
    sys.exit("Shiba DSIM brightness probe is absent")
source = driver.read_text().split("static struct shiba_dsim shiba_dsim =", 1)[0]
source = "\n".join(line for line in source.splitlines() if not line.startswith("#include"))

model = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define __iomem
#define __init
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define min_t(type, a, b) ((type)(a) < (type)(b) ? (type)(a) : (type)(b))
#define pr_info(...) ((void)(0 && printf(__VA_ARGS__)))
#define pr_debug(...) ((void)(0 && printf(__VA_ARGS__)))
#define pr_warn(...) ((void)(0 && printf(__VA_ARGS__)))
#define pr_warn_ratelimited(...) ((void)0)
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

struct mutex { bool held; };
static void mutex_lock(struct mutex *lock) { assert(!lock->held); lock->held = true; }
static void mutex_unlock(struct mutex *lock) { assert(lock->held); lock->held = false; }
struct device { int unused; };
struct backlight_properties { int type, max_brightness, brightness, power; };
struct backlight_device { struct backlight_properties props; void *data; };
struct backlight_ops {
    int (*get_brightness)(struct backlight_device *);
    int (*update_status)(struct backlight_device *);
};
#define BACKLIGHT_RAW 1
#define bl_get_data(bd) ((bd)->data)
#define backlight_get_brightness(bd) ((bd)->props.power ? 0 : (bd)->props.brightness)
#define IS_ERR(p) ((intptr_t)(p) < 0)
#define PTR_ERR(p) ((intptr_t)(p))
static struct backlight_device backlight;
static const struct backlight_ops *registered_ops;
static struct backlight_device *backlight_device_register(const char *name, struct device *parent,
        void *data, const struct backlight_ops *ops, const struct backlight_properties *props)
{
    assert(!strcmp(name, "shoreline") && parent);
    registered_ops = ops;
    backlight.props = *props;
    backlight.data = data;
    return &backlight;
}

enum {
    MIPI_DSI_DCS_READ = 0x06,
    MIPI_DSI_DCS_LONG_WRITE = 0x39,
    MIPI_DSI_SET_MAXIMUM_RETURN_PACKET_SIZE = 0x37,
    MIPI_DSI_RX_END_OF_TRANSMISSION = 0x08,
    MIPI_DSI_RX_DCS_SHORT_READ_RESPONSE_1BYTE = 0x21,
    MIPI_DSI_RX_DCS_SHORT_READ_RESPONSE_2BYTE = 0x22,
    MIPI_DSI_RX_DCS_LONG_READ_RESPONSE = 0x1c,
    MIPI_DCS_GET_POWER_MODE = 0x0a,
    MIPI_DCS_SET_DISPLAY_BRIGHTNESS = 0x51,
    MIPI_DCS_GET_DISPLAY_BRIGHTNESS = 0x52,
};

static u32 regs[0xc0], phy[0x1c0], fifo[4], writes[4], payload;
static unsigned int n_rx, rx_at, n_dim, headers, sleeps, read_len;
static u16 level;
enum fault { none, bad_version, pending_rx, bad_clock, packet_go, unlocked_phy,
             no_response, bta_timeout, bta_done, crc_done, ack_error, one_byte, wrong_channel,
             wrong_length, restore_ignored, dim_ignored, long_response };
static enum fault fault;

static u32 readl(const void *addr)
{
    if (addr == phy + 0x40 / 4)
        return phy[0x40 / 4];
    unsigned int off = (const char *)addr - (const char *)regs;

    switch (off) {
    case 0x60:
        assert(rx_at < n_rx);
        return fifo[rx_at++];
    case 0x68:
        return 0x0500 | (rx_at == n_rx && fault != pending_rx ? 0x1000 : 0);
    default:
        return regs[off / 4];
    }
}

static void writel(u32 value, void *addr)
{
    unsigned int off = (char *)addr - (char *)regs;

    switch (off) {
    case 0x50:
        assert(!(value & ~0x18f4c000));
        regs[0x50 / 4] &= ~value;
        return;
    case 0x5c:
        assert((value & 0xff) == 0x51 && n_dim < ARRAY_SIZE(writes));
        writes[n_dim++] = payload = value;
        return;
    case 0x58:
        ++headers;
        break;
    default:
        assert(!"unexpected MMIO write");
    }

    switch (value & 0xff) {
    case 0x37:
        read_len = value >> 8;
        assert(read_len == 1 || read_len == 2);
        return;
    case 0x06:
        assert(value == 0x01005206 || value == 0x01000a06);
        assert(read_len == ((value >> 8 & 0xff) == 0x52 ? 2 : 1));
        if (fault == no_response)
            return;
        if (fault == bta_timeout) {
            regs[0x50 / 4] |= 1U << 20;
            return;
        }
        rx_at = 0;
        n_rx = 1;
        fifo[0] = read_len == 1 ? 0x00009c21 :
                  (u32)(level & 0xff) << 16 | (level & 0xff00) | 0x22;
        if (fault == ack_error)
            fifo[0] = 0x00000402;
        if (fault == one_byte)
            fifo[0] = 0x00000521;
        if (fault == wrong_channel)
            fifo[0] |= 0x40;
        if (fault == wrong_length || fault == long_response) {
            fifo[0] = fault == wrong_length ? 0x0000031c : 0x0000021c;
            fifo[n_rx++] = 0x00009805;
            fifo[n_rx++] = 0x00000008;
        }
        regs[0x50 / 4] |= 1U << 18;
        if (fault == bta_done || fault == crc_done)
            regs[0x50 / 4] |= 1U << 20;
        if (fault == crc_done)
            regs[0x50 / 4] |= 1U << 14;
        return;
    case 0x39:
        assert(value == 0x339 && n_dim && payload);
        if ((fault != restore_ignored || n_dim != 2) &&
            (fault != dim_ignored || n_dim != 1))
            level = (payload & 0xff00) | (payload >> 16);
        payload = 0;
        return;
    default:
        assert(!"unexpected DSI packet type");
    }
}

#define readl_poll_timeout(addr, val, cond, delay, timeout)                  \
    ({                                                                       \
        assert((delay) > 0 && (timeout) > 0 && (timeout) <= 100000);           \
        (val) = readl(addr);                                                  \
        (cond) ? 0 : -ETIMEDOUT;                                               \
    })

static void msleep(unsigned int ms)
{
    assert(ms >= 4000 && ms <= 10000);
    ++sleeps;
}
"""

checks = r"""
static void reset(enum fault f)
{
    fault = f;
    n_rx = rx_at = n_dim = headers = sleeps = read_len = payload = 0;
    regs[0x00 / 4] = f == bad_version ? 0 : 0x02090100;
    regs[0x0c / 4] = 0x04000000;
    regs[0x14 / 4] = f == unlocked_phy ? 0x000000a1 : 0x000000a0;
    phy[0x40 / 4] = f == unlocked_phy ? 0 : 1;
    regs[0x1c / 4] = 0x0000010f;
    regs[0x20 / 4] = f == bad_clock ? 0 : 0x06131f03;
    regs[0x4c / 4] = 0x04887cff;
    regs[0x50 / 4] = 0x11040000;
    regs[0x80 / 4] = f == packet_go ? 0x10000 : 0;
    level = 0x598;
}

int main(void)
{
    u16 value;
    const enum fault no_writes[] = {bad_version, pending_rx, bad_clock, packet_go, unlocked_phy};
    const enum fault invalid_response[] = {
        no_response, bta_timeout, crc_done, ack_error, one_byte, wrong_channel, wrong_length,
    };

    reset(none);
    assert(!shiba_dsim_read_dcs(regs, phy, 0x0a, 1, &value) && value == 0x9c);
    assert(!shiba_dsim_read_dcs(regs, phy, 0x52, 2, &value) && value == 0x598);
    assert(headers == 4 && !n_dim);
    reset(bta_done);
    assert(!shiba_dsim_read_dcs(regs, phy, 0x0a, 1, &value) && value == 0x9c);
    assert(!shiba_dsim_read_dcs(regs, phy, 0x52, 2, &value) && value == 0x598);
    assert(n_rx == rx_at && headers == 4 && !n_dim);
    reset(long_response);
    assert(!shiba_dsim_read_dcs(regs, phy, 0x52, 2, &value) && value == 0x598);
    assert(n_rx == rx_at && !n_dim);
    for (unsigned int i = 0; i < ARRAY_SIZE(no_writes); ++i) {
        reset(no_writes[i]);
        assert(shiba_dsim_dim(regs, phy) < 0 && !headers && !n_dim);
    }
    for (unsigned int i = 0; i < ARRAY_SIZE(invalid_response); ++i) {
        reset(invalid_response[i]);
        assert(shiba_dsim_dim(regs, phy) < 0 && headers == 2 && !n_dim);
        assert(n_rx == rx_at);
    }
    reset(none);
    assert(!shiba_dsim_dim(regs, phy));
    assert(level == 0x598 && n_dim == 2 && sleeps == 1);
    assert(writes[0] == 0x320451 && writes[1] == 0x980551);
    reset(dim_ignored);
    assert(shiba_dsim_dim(regs, phy) == -EIO && n_dim == 2 && level == 0x598);
    reset(restore_ignored);
    assert(shiba_dsim_dim(regs, phy) == -EIO && n_dim == 2 && level == 0x432);
    reset(none);
    level = 209;
    assert(shiba_dsim_dim(regs, phy) == -ERANGE && !n_dim);
    reset(none);
    level = 4095;
    assert(shiba_dsim_dim(regs, phy) == -ERANGE && !n_dim);
    struct shiba_dsim dsim = {.base = regs, .dphy = phy};
    struct device parent = {0};
    reset(no_response);
    assert(shiba_backlight_register(&parent, &dsim) < 0 && !n_dim && !registered_ops);
    reset(none);
    level = 3515;
    assert(shiba_backlight_register(&parent, &dsim) == -ERANGE && !n_dim && !registered_ops);
    reset(none);
    assert(!shiba_backlight_register(&parent, &dsim) && !n_dim && registered_ops);
    assert(backlight.props.type == BACKLIGHT_RAW && backlight.props.max_brightness == 3514);
    assert(backlight.props.brightness == 1432 && registered_ops->get_brightness(&backlight) == 1432);
    assert(!registered_ops->update_status(&backlight) && !n_dim);
    backlight.props.brightness = 1074;
    assert(!registered_ops->update_status(&backlight) && level == 1074 && n_dim == 1);
    backlight.props.power = 4;
    assert(!registered_ops->update_status(&backlight) && level == 0 && n_dim == 2);
    backlight.props.power = 0;
    assert(!registered_ops->update_status(&backlight) && level == 1074 && n_dim == 3);
    backlight.props.brightness = 1432;
    assert(!registered_ops->update_status(&backlight) && level == 1432 && n_dim == 4);
    reset(dim_ignored);
    backlight.props.brightness = 1074;
    assert(registered_ops->update_status(&backlight) == -EIO && level == 1432 && n_dim == 1);
    reset(no_response);
    assert(registered_ops->get_brightness(&backlight) < 0);
    assert(registered_ops->update_status(&backlight) < 0 && !n_dim && !dsim.lock.held);
    reset(none);
    level = 0;
    assert(!shiba_backlight_register(&parent, &dsim) && !n_dim && backlight.props.brightness == 0);
    backlight.props.brightness = 1;
    assert(!registered_ops->update_status(&backlight) && level == 1);
    backlight.props.brightness = backlight.props.max_brightness;
    assert(!registered_ops->update_status(&backlight) && level == 3514);
    puts("DSIM protocol, dim/restore and backlight class cases passed (host model)");
}
"""

with tempfile.TemporaryDirectory(prefix="shiba-dsim-test-") as scratch:
    program = Path(scratch) / "probe.c"
    binary = Path(scratch) / "probe"
    program.write_text(model + source + checks)
    subprocess.run(
        ["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", str(program), "-o", str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True)

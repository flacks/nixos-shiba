# SPDX-License-Identifier: GPL-2.0-only
"""Compile the stock observer callbacks with a mocked register window."""
from pathlib import Path
import subprocess
import tempfile

code = Path(__file__).with_name("clock-observer.c").read_text()
callbacks = code[code.index("enum shiba_window"):code.index("static void shiba_report")]
model = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define __iomem
#define DEFINE_RAW_SPINLOCK(name) int name
#define raw_spin_lock_irqsave(lock, f) do { assert(!*(lock)); *(lock) = 1; (f) = 1; } while (0)
#define raw_spin_unlock_irqrestore(lock, f) do { assert(*(lock) && (f)); *(lock) = 0; } while (0)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define BIT(n) (1U << (n))
#define pr_notice(...) ((void)0)
#define IS_ERR_OR_NULL(ptr) (!(ptr))
#define dev_name(d) ((d)->name)
#define resource_size(res) ((res)->len)
typedef uint64_t u64;
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
struct device { const char *name; };
struct resource { u32 start, len; };
static unsigned char soc[0x5000], phy[0x3000], dbg[0xd000];
static u32 level, source = 7, reads;
static u32 readl(void *p)
{
    assert(p == soc + 0x4000 || p == soc + 0x4004);
    assert((reads % 2 == 0) == (p == soc + 0x4000));
    reads++;
    return p == soc + 0x4000 ? level : source;
}
"""
cases = r"""
int main(void)
{
    struct device port = {"13120000.pcie"}, other = {"12100000.pcie"};
    struct resource s = {0x13130000, sizeof(soc)}, p = {0x13160000, sizeof(phy)};
    struct resource d = {0x13150000, sizeof(dbg)};
    shiba_map(&other, &s, soc);
    shiba_map(&port, &s, NULL);
    s.len--;
    shiba_map(&port, &s, soc);
    shiba_write(&port, 0, 0, 0x15, 32, soc + 0x4000);
    assert(!reads && !shiba_count && !shiba_base[SOC]);
    s.len++;
    shiba_map(&port, &s, soc);
    shiba_map(&port, &p, phy);
    shiba_map(&port, &d, dbg);
    shiba_write(NULL, 0, 0, 0x15, 16, soc + 0x4000);
    shiba_read(NULL, 0, 0, 1, 32, phy + 0x32c);
    shiba_write(&port, 0, 0, 1, 32, soc + 0x4008);
    shiba_write(NULL, 0, 0, 3, 32, phy + 0x32c);
    assert(!shiba_count && !reads);
    shiba_write(NULL, 0, 0, 0x15, 32, soc + 0x4000);
    level = 0x15;
    shiba_write(&port, 0, 0, 0x15, 32, soc + 0x4000);
    shiba_write(&port, 0, 0, 0x10141, 32, dbg + 0xc700);
    shiba_write(&port, 0, 0, 3, 32, phy + 0x32c);
    shiba_read(NULL, 0, 0, 0, 32, dbg + 0xc734);
    shiba_read(NULL, 0, 0, 0xa0d, 32, dbg + 0xc734);
    for (int i = 0; i < 10000; i++)
        shiba_read(NULL, 0, 0, 4, 32, dbg + 0xc734);
    assert(shiba_count == 6 && reads == 4);
    assert(shiba_events[0].op == 'B' && !shiba_events[0].level && shiba_events[0].source == 7);
    assert(shiba_events[1].op == 'A' && shiba_events[1].level == 0x15);
    assert(shiba_events[2].op == 'W' && shiba_events[2].offset == 0xc700);
    assert(shiba_events[3].op == 'W' && shiba_events[3].offset == 0x32c);
    assert(shiba_events[5].op == 'R' && shiba_events[5].value == 4);
    shiba_write(NULL, 0, 0, 3, 32, soc + 0x4004);
    source = 3;
    shiba_write(&port, 0, 0, 3, 32, soc + 0x4004);
    assert(shiba_events[6].source == 7 && shiba_events[7].source == 3);
    shiba_read(NULL, 0, 0, 3, 32, phy + 0xa80);
    shiba_read(NULL, 0, 0, 0x12, 32, phy + 0x15c0);
    shiba_read(NULL, 0, 0, 0x81, 32, phy + 0x140c);
    assert(shiba_events[8].value == 1 && shiba_events[9].value == 16 &&
           shiba_events[10].value == 128 && reads == 8);
    shiba_unmap(soc);
    shiba_record(SOC, soc, 'B', 0x4000, 0);
    shiba_write(NULL, 0, 0, 0, 32, soc + 0x4000);
    assert(shiba_count == 11 && reads == 8);
    for (int i = 0; i < 150; i++)
        shiba_write(&port, 0, 0, 0, 32, phy + 0x32c);
    assert(shiba_full && shiba_count == 128 && reads == 8 && !shiba_lock);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "clock"
    subprocess.run(["cc", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror",
                    "-O2", "-x", "c", "-", "-o", exe],
                   input=model + callbacks + cases, text=True, check=True)
    subprocess.run([exe], check=True)
print("Passed mapping, paired readback, poll filtering, detach and capture limit checks.")

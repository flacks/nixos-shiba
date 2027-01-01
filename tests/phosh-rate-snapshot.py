#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the Shiba passive clock snapshots with modeled TOP and ACPM SRAM."""

import argparse
import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef uint32_t u32;
typedef uint64_t u64;
#define __iomem
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define PAGE_SIZE 4096
#define DEFINE_RAW_SPINLOCK(name) bool name
static bool locked, irqs_off;
#define raw_spin_lock_irqsave(p, flags) do { \
    assert(!locked && !*(p)); (flags) = irqs_off; irqs_off = locked = *(p) = true; \
} while (0)
#define raw_spin_unlock_irqrestore(p, flags) do { \
    assert(irqs_off && locked && *(p)); locked = *(p) = false; irqs_off = (flags); \
} while (0)

#include "phase.h"

static bool shiba = true;
#define of_machine_is_compatible(s) (shiba && !strcmp(s, "google,ZUMA SHIBA"))
#define dev_warn(dev, ...) assert(!locked)
struct attribute { const char *name; unsigned int mode; };
struct attribute_group { struct attribute **attrs; };
struct device {
    void (*release)(void *);
    void *arg;
    const struct attribute_group *group;
    bool fail_action, fail_group;
};
struct device_attribute {
    struct attribute attr;
    ssize_t (*show)(struct device *, struct device_attribute *, char *);
    void *store;
};
#define DEVICE_ATTR(name, mode, show, store) \
    struct device_attribute dev_attr_##name = { { #name, mode }, show, store }

static int devm_add_action_or_reset(struct device *d, void (*release)(void *), void *arg)
{
    assert(!locked && !d->release);
    if (d->fail_action) {
        release(arg);
        return -ENOMEM;
    }
    d->release = release;
    d->arg = arg;
    return 0;
}

static int devm_device_add_group(struct device *d, const struct attribute_group *group)
{
    assert(!locked && d->release && !d->group);
    if (d->fail_group) return -ENOMEM;
    d->group = group;
    return 0;
}

static void remove_device(struct device *d)
{
    d->group = NULL;
    if (d->release) d->release(d->arg);
    assert(!locked && !irqs_off);
    *d = (struct device){0};
}

static int sysfs_emit_at(char *buf, int at, const char *fmt, ...)
{
    va_list ap;
    assert(!locked && !irqs_off && at >= 0 && at < PAGE_SIZE);
    va_start(ap, fmt);
    int n = vsnprintf(buf + at, PAGE_SIZE - at, fmt, ap);
    va_end(ap);
    assert(n > 0 && n < PAGE_SIZE - at);
    return n;
}

static u32 top[0x10000/4], sram[0x58000/4];
static unsigned int reads, payload_reads;
static const void *change;
static unsigned int changed_reads;
static u32 flip = 1;
static const u32 top_offsets[] = {
    0x14c, 0x18c, 0x1cc, 0x20c, 0x160, 0x1a0, 0x1e0, 0x220,
    0x10dc, 0x18d0, 0x10e0, 0x18d4, 0x10e4, 0x18d8, 0x10e8, 0x18dc,
};

/* Fixed firmware and plugin directory words from the Shiba FVP_STATS inventory. */
static const struct { u32 offset, value; } directory[] = {
    { 0xa000, 0x8e00 }, { 0xa004, 8 },
    { 0x8e60, 2 }, { 0x8e6c, 0x2bbb0 },
    { 0x8e80, 1 }, { 0x8e88, 1 }, { 0x8e8c, 0x8b44 }, { 0x8b44, 0x00707666 },
    { 0x2bbf0, 1 }, { 0x2bbf4, 0x27b7c },
    { 0x27b7c, 0x9c0 }, { 0x27b80, 0x2d1c8 }, { 0x27b84, 0 },
    { 0x27b88, 0x5f505646 }, { 0x27b8c, 0x54415453 }, { 0x27b90, 0x53 },
};
enum { STAMP_LO = 0x2d308, STAMP_HI = 0x2d30c, TABLE = 0x2d310, CURRENT = 0x2d360 };
#define MAX_READS (2 * (ARRAY_SIZE(top_offsets) + ARRAY_SIZE(directory) + 20 + 3))
#define SRAM(off) sram[(off) / 4]
#define TOP(off) top[(off) / 4]

/* No accessor for MMIO writes, ACPM requests or the ALIVE_FRC capture. */
static u32 readl(const void *p)
{
    uintptr_t t = (uintptr_t)p - (uintptr_t)top;
    uintptr_t a = (uintptr_t)p - (uintptr_t)sram;
    bool allowed = false;
    assert(locked && irqs_off && !((uintptr_t)p & 3) && ++reads <= MAX_READS);
    if (t < sizeof(top)) {
        for (unsigned int i = 0; i < ARRAY_SIZE(top_offsets); i++)
            if (t == top_offsets[i]) allowed = true;
    } else {
        for (unsigned int i = 0; i < ARRAY_SIZE(directory); i++)
            if (a == directory[i].offset) allowed = true;
        if (a >= STAMP_LO && a <= CURRENT) {
            payload_reads++;
            allowed = true;
        }
    }
    assert(allowed);
    return *(const u32 *)p ^ (change == p && ++changed_reads == 2 ? flip : 0);
}

/* DRIVER */

static struct device clocks, firmware;
static char output[PAGE_SIZE];
static const u32 frequencies[] = {
    3744000, 3172000, 2730000, 2288000, 2028000, 1716000, 1539000,
    1352000, 1014000, 845000, 676000, 546000, 421000,
};

static ssize_t show(void)
{
    struct device_attribute *attr = &dev_attr_shiba_rate_samples;
    assert(clocks.group && clocks.group->attrs[0] == &attr->attr && !clocks.group->attrs[1]);
    assert(!strcmp(attr->attr.name, "shiba_rate_samples") && attr->attr.mode == 0400 && !attr->store);
    reads = payload_reads = changed_reads = 0;
    output[0] = 0;
    ssize_t n = attr->show(&clocks, attr, output);
    assert(!locked && !irqs_off && (n < 0 ? !*output : n == (ssize_t)strlen(output)));
    return n;
}

static void mark(enum shiba_rate_phase phase)
{
    bool timer = phase == SHIBA_RATE_TIMER;
    irqs_off = timer;
    reads = payload_reads = changed_reads = 0;
    shiba_rate_mark(phase);
    assert(!locked && irqs_off == timer);
    irqs_off = false;
}

static void live(u32 khz)
{
    char prefix[64];
    snprintf(prefix, sizeof(prefix), "live mif=%u stamp=%s ", khz,
             khz ? "12345678abcdef01" : "0000000000000000");
    assert(show() > 0 && !strncmp(output, prefix, strlen(prefix)));
}

static void check_owners(void)
{
    struct device other = {0};
    shiba = false;
    shiba_rate_top(&clocks, top);
    shiba_rate_sram(&firmware, sram);
    shiba = true;
    shiba_rate_top(&clocks, NULL);
    shiba_rate_sram(&firmware, NULL);
    assert(!clocks.release && !firmware.release);
    clocks.fail_action = firmware.fail_action = true;
    shiba_rate_top(&clocks, top);
    shiba_rate_sram(&firmware, sram);
    assert(!clocks.group && !top_base && !sram_base);
    clocks.fail_action = firmware.fail_action = false;
    clocks.fail_group = true;
    shiba_rate_top(&clocks, top);
    assert(!clocks.group);
    remove_device(&clocks);
    shiba_rate_top(&clocks, top);
    live(0);
    assert(reads == 32);
    shiba_rate_sram(&firmware, sram);
    assert(!firmware.group && firmware.release);
    shiba_rate_top(&other, sram);
    shiba_rate_sram(&other, top);
    assert(!other.release && !other.group);
    remove_device(&other);
    live(421000);
    remove_device(&firmware);
    live(0);
    assert(reads == 32);
    shiba_rate_sram(&firmware, sram);
    remove_device(&clocks);
    assert(!top_base && sram_base == sram);
    shiba_rate_top(&clocks, top);
    live(421000);
}

static void unstable(u32 *word)
{
    change = word;
    assert(show() == -EAGAIN && changed_reads == 2);
    change = NULL;
    live(421000);
}

static void check_sram(void)
{
    for (unsigned int i = 0; i < ARRAY_SIZE(directory); i++) {
        u32 *word = &SRAM(directory[i].offset);
        *word ^= 1;
        live(0);
        assert(!payload_reads);
        *word ^= 1;
        unstable(word);
    }
    for (unsigned int i = 0; i < ARRAY_SIZE(frequencies); i++) {
        SRAM(CURRENT) = frequencies[i];
        live(frequencies[i]);
    }
    unstable(&SRAM(CURRENT));
    unstable(&SRAM(STAMP_LO));
    unstable(&SRAM(STAMP_HI));
    unstable(&SRAM(TABLE + 12 * 4));
    SRAM(CURRENT) = 0;
    live(0);
    SRAM(CURRENT) = SRAM(TABLE) = 421; /* Wrong units, even if present. */
    live(0);
    SRAM(CURRENT) = 421000;
    SRAM(TABLE) = 0; /* A zero terminates the live table. */
    live(0);
    for (unsigned int i = 0; i < 20; i++) SRAM(TABLE + i * 4) = 546000;
    live(0);
    SRAM(TABLE + 19 * 4) = 421000;
    live(421000);
    assert(reads == MAX_READS);
    memset(&SRAM(TABLE), 0, 20 * sizeof(u32));
    memcpy(&SRAM(TABLE), frequencies, sizeof(frequencies));
}

static void check_clocks(void)
{
    for (unsigned int i = 0; i < ARRAY_SIZE(top_offsets); i++) {
        u32 *word = &TOP(top_offsets[i]);
        unstable(word);
        if (i >= 8) {
            *word |= BIT(16);
            assert(show() == -EAGAIN);
            *word &= ~BIT(16);
        }
    }
}

static void check_history(bool mixed)
{
    const char *tags[] = { "before", "entry", "timer", "exit", "after" };
    const char *fields = " pll=00000001,00000002,00000003,00000004"
                         " aux=00000005,00000006,00000007,00000008"
                         " noc=00000009,0000000a,0000000b,0000000c,0000000d,0000000e,0000000f,00000010\n";
    char expected[PAGE_SIZE] = {0};
    size_t length = 0;
    for (unsigned int i = 0; i < 15; ++i) {
        /* Rejections consume one phase each, including at the wake timer. */
        bool stamp = mixed && (i == 2 || i == 8);
        bool busy = mixed && (i == 6 || i == 8);
        if (stamp) change = i == 2 ? &SRAM(STAMP_LO) : &SRAM(STAMP_HI);
        if (busy) {
            TOP(0x10dc) |= BIT(16);
            TOP(0x18dc) |= BIT(16);
        }
        SRAM(STAMP_LO) = i;
        mark(i % 5);
        if (stamp || busy)
            length += snprintf(expected + length, sizeof(expected) - length,
                               "%s changed=%05x busy=%02x\n", tags[i % 5],
                               stamp ? BIT(17) : 0, busy ? 0x81U : 0);
        else
            length += snprintf(expected + length, sizeof(expected) - length,
                               "%s mif=421000 stamp=12345678%08x%s", tags[i % 5], i, fields);
        change = NULL;
        TOP(0x10dc) &= ~BIT(16);
        TOP(0x18dc) &= ~BIT(16);
        SRAM(STAMP_LO) = 0xabcdef01;
        live(421000);
        char *rest = output + strlen("live mif=421000 stamp=12345678abcdef01");
        assert(!strncmp(rest, fields, strlen(fields)));
        assert(!strcmp(rest + strlen(fields), expected));
    }
    mark(SHIBA_RATE_BEFORE);
    assert(!reads && show() == -EIO && !reads);
}

/* Each test starts with a newly initialized driver and no stale mappings. */
static void fresh(void)
{
    remove_device(&clocks);
    remove_device(&firmware);
    assert(!top_base && !sram_base);
    recorded = 0;
    failed = false;
    shiba_rate_top(&clocks, top);
    shiba_rate_sram(&firmware, sram);
}

/* The same pair must fail a live read and produce only masks in the history. */
static void rejected(u32 *word, u32 first, u32 second, u32 changed, u32 busy)
{
    u32 original = *word;
    char row[64];
    fresh();
    *word = first;
    change = word;
    flip = first ^ second;
    assert(show() == -EAGAIN);
    mark(SHIBA_RATE_BEFORE);
    assert(changed_reads == 2);
    *word = original;
    change = NULL;
    flip = 1;
    live(421000);
    snprintf(row, sizeof(row), "before changed=%05x busy=%02x\n", changed, busy);
    assert(strchr(output, '\n') && !strcmp(strchr(output, '\n') + 1, row));
}

static void check_masks(void)
{
    for (unsigned int i = 0; i < ARRAY_SIZE(top_offsets); i++) {
        u32 *word = &TOP(top_offsets[i]);
        rejected(word, 0, 1, BIT(i), 0);
        if (i < 8) continue;
        /* Busy on either side of the pair is sufficient. */
        rejected(word, BIT(16), 0, BIT(i), BIT(i - 8));
        rejected(word, 0, BIT(16), BIT(i), BIT(i - 8));
        rejected(word, BIT(16), BIT(16), 0, BIT(i - 8));
    }
    rejected(&SRAM(CURRENT), 421000, 546000, BIT(16), 0);
    rejected(&SRAM(STAMP_LO), 0, 1, BIT(17), 0);
    rejected(&SRAM(STAMP_HI), 1, 0, BIT(17), 0);
    /* Missing metadata on read two clears both derived fields. */
    rejected(&SRAM(0x27b80), 0x2d1c8, 0, BIT(16) | BIT(17), 0);
}

static void check_failed_observations(void)
{
    fresh();
    mark(SHIBA_RATE_ENTRY);
    assert(!reads && show() == -EIO);
    fresh();
    change = &SRAM(STAMP_LO);
    mark(SHIBA_RATE_BEFORE);
    change = NULL;
    mark(SHIBA_RATE_BEFORE);
    assert(!reads && show() == -EIO);
    fresh();
    mark(SHIBA_RATE_BEFORE);
    remove_device(&firmware);
    assert(show() == -EIO && !reads);
    fresh();
    mark(SHIBA_RATE_BEFORE);
    remove_device(&clocks);
    shiba_rate_top(&clocks, top);
    assert(show() == -EIO && !reads);
    fresh();
    remove_device(&clocks);
    mark(SHIBA_RATE_BEFORE);
    assert(!reads);
    shiba_rate_top(&clocks, top);
    assert(show() == -EIO);
}

int main(void)
{
    for (unsigned int i = 0; i < ARRAY_SIZE(top_offsets); i++) TOP(top_offsets[i]) = i + 1;
    for (unsigned int i = 0; i < ARRAY_SIZE(directory); i++)
        SRAM(directory[i].offset) = directory[i].value;
    memcpy(&SRAM(TABLE), frequencies, sizeof(frequencies));
    SRAM(CURRENT) = 421000;
    SRAM(STAMP_LO) = 0xabcdef01;
    SRAM(STAMP_HI) = 0x12345678;
    check_owners();
    check_sram();
    check_clocks();
    check_masks();
    fresh();
    check_history(true);
    fresh();
    check_history(false);
    check_failed_observations();
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("linux", type=Path)
    linux = parser.parse_args().linux
    source = (linux / "drivers/soc/samsung/shiba-rate-snapshot.c").read_text()
    header = (linux / "include/linux/soc/samsung/shiba-noirq.h").read_text()
    start = header.index("enum shiba_rate_phase {")
    phases = header[start:header.index("\n};", start) + 3]
    code = source[source.index("\n", source.rindex("#include")) + 1:]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "phase.h").write_text(phases + "\n")
        (work / "snapshot.c").write_text(MODEL.replace("/* DRIVER */", code))
        cc = shlex.split(os.getenv("CC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                        "snapshot.c", "-o", "snapshot"], cwd=work, check=True)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        subprocess.run(["./snapshot"], cwd=work, timeout=5, check=True)
    print("Phosh passive clock snapshots, ownership and history passed")


if __name__ == "__main__":
    main()

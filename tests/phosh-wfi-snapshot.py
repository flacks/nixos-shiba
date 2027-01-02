#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the Shiba WFI driver against nine modeled CPUs and its sysfs reader."""

import argparse
import os
from pathlib import Path
import resource
import runpy
import shlex
import subprocess
import tempfile


MODEL = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef unsigned long long u64;
typedef unsigned int seqcount_t;
/* CPU COUNT */
_Static_assert(SHIBA_TICK_CPUS == 9, "expected nine Shiba CPUs");
#define __cpuidle
#define __init
#define late_initcall(fn)
#define PAGE_SIZE 4096
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, v) (*(p) = (v))

static unsigned int nr_cpu_ids = 9, online = 9, current_cpu, frequency = 24576000;
static bool irqs_off, shiba = true;
static u64 now;
#define of_machine_is_compatible(name) (shiba && !strcmp(name, "google,ZUMA SHIBA"))
#define arch_timer_get_cntfrq() frequency
#define num_online_cpus() online
#define for_each_possible_cpu(i) for ((i) = 0; (i) < nr_cpu_ids; (i)++)
#define DEFINE_PER_CPU(type, name) type name[SHIBA_TICK_CPUS]
#define per_cpu(name, cpu) ((name)[cpu])
#define per_cpu_ptr(p, cpu) (&(*(p))[cpu])
#define raw_cpu_ptr(p) per_cpu_ptr(p, current_cpu)
#define local_irq_save(flags) do { (flags) = irqs_off; irqs_off = true; } while (0)
#define local_irq_restore(flags) do { assert(irqs_off); irqs_off = (flags); } while (0)
#define seqcount_init(p) (*(p) = 0)
#define raw_write_seqcount_begin(p) do { assert(irqs_off && !(*(p) & 1)); ++*(p); } while (0)
#define raw_write_seqcount_end(p) do { assert(irqs_off && (*(p) & 1)); ++*(p); } while (0)
/* raw_seqcount_begin masks an odd generation instead of spinning. */
#define raw_seqcount_begin(p) (*(p) & ~1U)
static unsigned int retries;
static bool read_seqcount_retry(seqcount_t *seq, unsigned int old)
{
    if (*seq == old) return false;
    retries++;
    return true;
}
static u64 __arch_counter_get_cntvct(void);

struct kobject { int dummy; };
struct attribute { const char *name; unsigned int mode; };
struct kobj_attribute {
    struct attribute attr;
    ssize_t (*show)(struct kobject *, struct kobj_attribute *, char *);
    void *store;
};
#define __ATTR_RO_MODE(name, mode) { { #name, mode }, name##_show, NULL }
static struct kobject power, *power_kobj;
static int create_error;
static struct attribute *registered;
static int sysfs_create_file(struct kobject *obj, struct attribute *attr)
{
    assert(obj == &power && !registered);
    if (!create_error) registered = attr;
    return create_error;
}

#define sysfs_emit(buf, ...) sysfs_emit_at(buf, 0, __VA_ARGS__)
static int sysfs_emit_at(char *buf, int at, const char *fmt, ...)
{
    va_list ap;
    assert(!irqs_off && at >= 0 && at < PAGE_SIZE);
    va_start(ap, fmt);
    int n = vsnprintf(buf + at, PAGE_SIZE - at, fmt, ap);
    va_end(ap);
    assert(n > 0 && n < PAGE_SIZE - at);
    return n;
}

/* DRIVER */

static char output[PAGE_SIZE];
static int collide = -1;

static void transition(unsigned int cpu, bool enter)
{
    unsigned int saved = current_cpu;
    bool masked = irqs_off;
    current_cpu = cpu;
    irqs_off = true;
    assert(wfi_cpu[cpu].active != enter);
    if (enter) {
        assert(shiba_wfi_enter());
    } else {
        shiba_wfi_exit();
    }
    assert(irqs_off && wfi_cpu[cpu].active == enter && !(wfi_cpu[cpu].seq & 1));
    irqs_off = masked;
    current_cpu = saved;
}

static u64 __arch_counter_get_cntvct(void)
{
    assert(irqs_off);
    if (collide >= 0) {
        /* A remote CPU changes state between the reader's data and generation reads. */
        unsigned int cpu = collide;
        collide = -1;
        transition(cpu, !wfi_cpu[cpu].active);
        now += 7;
    }
    return now;
}

static ssize_t show(void)
{
    struct kobj_attribute *attr = &shiba_wfi_attr;
    assert(registered == &attr->attr && !strcmp(registered->name, "shiba_wfi_samples"));
    assert(registered->mode == 0400 && !attr->store);
    output[0] = 0;
    ssize_t n = attr->show(power_kobj, attr, output);
    assert(!irqs_off && (n < 0 || (n < PAGE_SIZE && n == (ssize_t)strlen(output))));
    return n;
}

static void reset(void)
{
    memset(wfi_cpu, 0, sizeof(wfi_cpu));
    memset(waits, 0, sizeof(waits));
    published = retries = 0;
    started = failed = false;
    now = (1ULL << 32) - 2 * SHIBA_WFI_HZ;
}

static void check_init(void)
{
    assert(shiba_wfi_init() == -ENODEV);
    power_kobj = &power;
    shiba = false;
    assert(shiba_wfi_init() == -ENODEV);
    shiba = true;
    frequency--;
    assert(shiba_wfi_init() == -ENODEV);
    frequency++;
    nr_cpu_ids--;
    assert(shiba_wfi_init() == -ENODEV);
    nr_cpu_ids++;
    create_error = -ENOMEM;
    assert(shiba_wfi_init() == -ENOMEM && !registered);
    assert(!shiba_wfi_enter() && !wfi_cpu[0].entries);
    create_error = 0;
    assert(shiba_wfi_init() == 0);
}

static void check_retry(void)
{
    reset();
    struct shiba_wfi_sample sample;
    irqs_off = true;
    wfi_cpu[7].seq = UINT_MAX - 1;
    collide = 7;
    assert(shiba_wfi_read(7, &sample) && retries == 1 && !wfi_cpu[7].seq);
    assert(sample.active && sample.entries == 1 && sample.ticks == now && sample.idle == 7);
    now += 10;
    collide = 7;
    assert(shiba_wfi_read(7, &sample) && retries == 2);
    assert(!sample.active && sample.entries == 1 && sample.ticks == now && sample.idle == 17);
    irqs_off = false;

    retries = 0;
    wfi_cpu[8].seq = 1;
    assert(show() == -EAGAIN && retries == 16);
    wfi_cpu[8].seq = 2;
    assert(show() > 0);
    shiba_wfi_mark(true);
    wfi_cpu[8].seq = 3;
    shiba_wfi_mark(false);
    wfi_cpu[8].seq = 4;
    assert(!published && show() == -EIO);
}

static void check_invalid(void)
{
    reset();
    online--;
    assert(show() == -EAGAIN);
    shiba_wfi_mark(true);
    online++;
    assert(show() == -EIO);
    reset();
    shiba_wfi_mark(false);
    assert(show() == -EIO);
    reset();
    shiba_wfi_mark(true);
    shiba_wfi_mark(true);
    shiba_wfi_mark(false);
    assert(!published && show() == -EIO);

    reset();
    struct shiba_wfi_cpu *c = &wfi_cpu[3];
    c->total = now + 1;
    assert(show() == -EAGAIN);
    c->total = 0;
    transition(3, true);
    c->since = now + 1;
    assert(show() == -EAGAIN);
    c->since = now - 10;
    c->total = c->since + 1;
    assert(show() == -EAGAIN);
    shiba_wfi_mark(true);
    assert(show() == -EIO);
}

static void check_history(void)
{
    reset();
    const u64 hz = SHIBA_WFI_HZ;
    transition(1, true);
    assert(show() > 0);
    fputs(output, stdout);
    putchar(0);
    for (unsigned int i = 0; i < 3; i++) {
        transition(2, true);
        transition(5, true);
        now += hz;
        u64 base = now;
        irqs_off = true;
        shiba_wfi_mark(true);
        assert(irqs_off);
        irqs_off = false;
        assert(show() > 0 && published == i);
        const char *next[] = {"wait=1 ", "wait=2 ", "wait=3 "};
        assert(!strstr(output, next[i]));
        now += hz;
        transition(4, true);
        transition(5, false);
        now += 2 * hz;
        transition(2, false);
        transition(4, false);
        for (unsigned int cpu = 6; cpu < 9; cpu++) transition(cpu, true);
        for (unsigned int cpu = 6; cpu < 9; cpu++) {
            now += hz;
            transition(cpu, false);
        }
        transition(4, true);
        transition(5, true);
        now += 3 * hz;
        transition(3, true);
        transition(4, false);
        now = base + (18 + i) * hz;
        shiba_wfi_mark(false);
        assert(show() > 0 && published == i + 1 && strstr(output, next[i]));
        now += hz;
        transition(3, false);
        transition(5, false);
    }
    assert(show() > 0);
    fputs(output, stdout);

    struct shiba_wfi_sample *a = &waits[2].start[4], *b = &waits[2].end[4], good = *b;
    b->ticks = a->ticks;
    assert(show() == -EIO);
    *b = good;
    b->idle = a->idle - 1;
    assert(show() == -EIO);
    b->idle = a->idle + b->ticks - a->ticks + 1;
    assert(show() == -EIO);
    *b = good;
    b->entries = a->entries - 1;
    assert(show() == -EIO);
    *b = good;
    assert(show() > 0);
    shiba_wfi_mark(true);
    assert(published == 3 && show() == -EIO);
}

static void check_page(void)
{
    /* Stress the formatter with all three 20-digit fields on every row. */
    reset();
    now = ULLONG_MAX;
    published = 3;
    for (unsigned int cpu = 0; cpu < 9; cpu++) {
        wfi_cpu[cpu].total = wfi_cpu[cpu].entries = now;
        for (unsigned int i = 0; i < published; i++)
            waits[i].end[cpu] = (struct shiba_wfi_sample){ now, now, now, false };
    }
    assert(show() == 3792);
}

int main(void)
{
    check_init();
    check_retry();
    check_invalid();
    check_history();
    check_page();
    return 0;
}
"""


def check_capture(data):
    report = runpy.run_path(str(Path(__file__).with_name("phosh-wfi.py")))["report"]
    awake, history = data.split(b"\0")
    live = report(awake)["live"]
    assert live[1]["active"] and live[1]["idle"] == 0 and live[1]["entries"] == 1
    result = report(history, cycles=True)
    for span, rows in enumerate(result["cycles"], start=18):
        assert [row["wall_seconds"] for row in rows] == [span] * 9
        assert [row["idle_seconds"] for row in rows] == [0, span, 3, span - 9, 5, span - 5, 1, 2, 3]
        assert [row["entries"] for row in rows] == [0, 0, 0, 1, 2, 1, 1, 1, 1]
        assert [row["active"] for row in rows] == [
            [0, 0], [1, 1], [1, 0], [0, 1], [0, 0], [1, 1], [0, 0], [0, 0], [0, 0],
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("linux", type=Path)
    linux = parser.parse_args().linux
    source = (linux / "drivers/soc/samsung/shiba-wfi.c").read_text()
    header = (linux / "include/linux/soc/samsung/shiba-noirq.h").read_text()
    count = next(line for line in header.splitlines() if line.startswith("#define SHIBA_TICK_CPUS "))
    code = source[source.index("\n", source.rindex("#include")) + 1:]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "snapshot.c").write_text(MODEL.replace("/* CPU COUNT */", count).replace("/* DRIVER */", code))
        cc = shlex.split(os.getenv("CC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                        "snapshot.c", "-o", "snapshot"], cwd=work, check=True)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        check_capture(subprocess.check_output(["./snapshot"], cwd=work, timeout=5))
    print("Phosh WFI snapshots, retries, wait boundaries and sysfs history passed")


if __name__ == "__main__":
    main()

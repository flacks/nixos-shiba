#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the Shiba GPU meter's C state machine against a fake ACPM channel."""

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
#include <stdint.h>
#include <string.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;
typedef int64_t ktime_t;

#define BIT(n) (1U << (n))
#define GENMASK(h, l) ((BIT((h) + 1) - 1) & ~(BIT(l) - 1))
#define DEFINE_MUTEX(name) int name
#define guard(t) (void)
#define pr_err(...) ((void)0)
#define pr_warn(...) ((void)0)
static ktime_t now;
#define ktime_get_boottime() now
#define ktime_us_delta(t1, t0) ((t1) - (t0))
#define usleep_range(min, max) (now += (min))
#define msleep(n) (now += (n) * 1000)

static u32 get_unaligned_le24(u8 *p)
{
    return p[0] | p[1] << 8 | p[2] << 16;
}

static u32 get_unaligned_le32(u8 *p)
{
    return get_unaligned_le24(p) | (u32)p[3] << 24;
}

struct acpm_handle;
struct ops {
    struct {
        int (*bulk_read)(struct acpm_handle *, int, u8, u8, u8, u8, u8 *);
        int (*update_reg)(struct acpm_handle *, int, u8, u8, u8, u8, u8);
    } pmic;
};
struct acpm_handle { struct ops *ops; };
#include "meter.h"

static const u8 initial[256] = {
    [8] = 0x30, 0x3a, 0, 0, 0, 0xff, 0x0f, 0xbb, 9,
    1, 2, 4, 5, 8, 9, 0x22, 6, 0x35, 0x5c, 0x5d, 0x0c,
};
static u8 regs[256];
static unsigned int calls, fault, enables, disables, latches;
static bool fail_before, stuck, cannot_stop;

static int read_data(struct acpm_handle *h, int ipc, u8 bank, u8 reg,
                     u8 route, u8 len, u8 *data)
{
    assert(h == meter && ipc == 2 && bank == 10 && route == 1 && len <= 8);
    if (++calls == fault) return -ETIMEDOUT;
    if (reg >= 0x63) assert(latches == 2 && regs[9] == 0x3a && regs[8] == 0x31);
    memcpy(data, regs + reg, len);
    return 0;
}

static int update(struct acpm_handle *h, int ipc, u8 bank, u8 reg,
                  u8 route, u8 value, u8 mask)
{
    assert(h == meter && ipc == 2 && bank == 10 && route == 1);
    if (++calls == fault && fail_before) return -ETIMEDOUT;
    if (reg == 9) {
        assert(mask == 128 && value == mask && regs[8] == 0x31);
        assert(++latches <= 2);
        if (stuck) regs[9] |= mask;
    } else {
        assert(reg == 8 && mask == 1 && value <= 1);
        if (value) assert(++enables == 1 && regs[8] == 0x30);
        else {
            ++disables;
            if (cannot_stop) return -EIO;
        }
        regs[8] = (regs[8] & ~mask) | value;
    }
    return calls == fault ? -ETIMEDOUT : 0;
}

static void reset(void)
{
    static struct ops ops = { { read_data, update } };
    static struct acpm_handle handle = { &ops };
    meter = &handle;
    assert(!restore_needed);
    memcpy(regs, initial, sizeof(regs));
    regs[0xab] = 0xc4;
    regs[0xac] = 9;   /* 2500 samples */
    regs[0x81] = 1;   /* positive control */
    calls = fault = enables = disables = latches = now = 0;
    fail_before = stuck = cannot_stop = false;
}

static void restored(void)
{
    assert(!restore_needed && !memcmp(regs + 8, initial + 8, 21));
}

/* Include the caller so a partial prepare or a queue failure cannot leak a run. */
#define CONFIG_SHIBA_PHOSH_DEVPM_TEST 1
#define CONFIG_SHIBA_PHOSH_GPU_METER_TEST 1
#define lockdep_assert_held(p) ((void)0)
#define mutex_is_locked(p) true
#define READ_ONCE(x) (x)
#define msecs_to_jiffies(x) (x)
#define time_after_eq(a, b) ((a) >= (b))
#define pr_info(...) (++reports)
#define PMSG_SUSPEND 1
#define PMSG_RESUME 2
static struct device { struct { bool is_prepared; } power; } host;
static struct {
    int deadline, prepared, completed, prepare_calls, complete_calls;
    bool resuming;
} shiba_dpm;
static bool pm_freezing = true, pm_nosig_freezing = true, held, fail_prepare;
static int jiffies, reports;

static int dpm_prepare(int event)
{
    assert(event == 1 && restore_needed && regs[8] == 0x31 && latches == 1);
    held = host.power.is_prepared = true;
    shiba_dpm.prepared = shiba_dpm.prepare_calls = 1;
    return fail_prepare ? -EBUSY : 0;
}

static void dpm_complete(int event)
{
    assert(event == 2 && held && restore_needed && regs[8] == 0x31 && latches == 1);
    held = host.power.is_prepared = false;
    shiba_dpm.completed = shiba_dpm.complete_calls = 1;
}

int shiba_dpm_finish(struct device *, const bool *, int);
#include "lifecycle.h"

static void lifecycle(void)
{
    for (int scenario = 0; scenario < 5; scenario++) {
        reset();
        reports = jiffies = 0;
        fail_prepare = scenario == 1;
        if (scenario == 0) fault = 5;
        int ret = shiba_dpm_rehearse(&host, &held);
        assert((ret != 0) == (scenario < 2));
        if (!ret) {
            now += 20000000;
            shiba_dpm.resuming = true;
            if (scenario == 3) jiffies = shiba_dpm.deadline;
            ret = shiba_dpm_finish(&host, &held, scenario == 2 ? -EIO : 0);
        }
        assert(!held && !host.power.is_prepared && (ret == 0) == (scenario == 4));
        assert(reports == (scenario == 4 ? 2 : 0));
        assert(latches == (scenario == 0 ? 0 : scenario < 3 ? 1 : 2));
        restored();
    }
}

int main(void)
{
    struct shiba_gpu_sample s;
    assert(shiba_gpu_meter_start() && shiba_gpu_meter_stop(&s));
    reset();
    memset(regs + 0x7b, 255, 6);
    assert(!shiba_gpu_meter_start());
    assert(shiba_gpu_meter_start() == -EBUSY);
    now += 20000000;
    assert(!shiba_gpu_meter_stop(&s));
    assert(s.g3d == 0 && s.l2 == (1ULL << 41) - 1 && s.aoc == 1);
    assert(s.elapsed_us == 20000000 && s.count == 2500);
    assert(latches == 2 && enables == 1 && disables == 1);
    assert(shiba_gpu_meter_stop(&s) == -ENODEV);
    restored();

    /* Fail every transaction once, including lost replies to applied writes. */
    unsigned int total = calls;
    for (unsigned int i = 1; i <= total; ++i) {
        for (int before = 0; before <= 1; ++before) {
            reset();
            fault = i;
            fail_before = before;
            int ret = shiba_gpu_meter_start();
            if (!ret) {
                now += 20000000;
                ret = shiba_gpu_meter_stop(&s);
            }
            assert(calls >= i && (ret || (latches == 2 && i > total - 5)));
            restored();
        }
    }

    for (int reg = 8; reg <= 28; reg++) {
        if (reg == 10) continue;
        reset();
        regs[reg] ^= 1;
        assert(shiba_gpu_meter_start() && !enables && !disables && !latches);
    }
    reset();
    assert(!shiba_gpu_meter_start());
    assert(!shiba_gpu_meter_stop(NULL) && latches == 1);
    restored();
    for (int i = 0; i < 5; ++i) {
        reset();
        assert(!shiba_gpu_meter_start());
        now += i == 0 ? 1000000 : 20000000;
        if (i == 1) regs[0x81] = 0;
        if (i == 2) regs[0xab] = regs[0xac] = 0;
        if (i == 3) regs[0xac]++;
        if (i == 4) regs[0x12]++;
        assert(shiba_gpu_meter_stop(&s));
        assert(regs[8] == 0x30);
        if (i == 4) {
            assert(restore_needed && regs[0x12] == 3);
            regs[0x12] = 2;
            assert(!meter_restore());
        }
        restored();
    }
    reset();
    stuck = true;
    assert(shiba_gpu_meter_start() && now < 250000 && regs[8] == 0x30);
    assert(restore_needed && shiba_gpu_meter_start() == -EBUSY);
    regs[9] = 0x3a;
    assert(!meter_restore());
    reset();
    assert(!shiba_gpu_meter_start());
    cannot_stop = true;
    assert(shiba_gpu_meter_stop(NULL) && disables == 2 && restore_needed);
    assert(shiba_gpu_meter_start() == -EBUSY);
    cannot_stop = false;
    assert(!meter_restore());
    restored();
    lifecycle();
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("linux", type=Path)
    linux = parser.parse_args().linux
    header = (linux / "include/linux/soc/samsung/shiba-noirq.h").read_text()
    source = (linux / "drivers/soc/samsung/shiba-gpu-meter.c").read_text()
    struct = header[header.index("struct shiba_gpu_sample {"):].split("};", 1)[0] + "};\n"
    code = source[source.index("#define METER_BANK"):source.index("static int shiba_meter_probe(")]
    pm = (linux / "drivers/base/power/main.c").read_text()
    lifecycle = pm[pm.index("int shiba_dpm_rehearse("):pm.index("\n}", pm.index("int shiba_dpm_finish(")) + 2]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "meter.h").write_text(struct + code)
        (work / "lifecycle.h").write_text(lifecycle)
        (work / "meter.c").write_text(MODEL)
        cc = shlex.split(os.getenv("CC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "meter.c", "-o", "meter"], cwd=work, check=True)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        subprocess.run(["./meter"], cwd=work, timeout=5, check=True)
    print("Phosh GPU meter routing, sample bounds and fault recovery passed")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise Shiba's RAM-only client and parent PM callbacks without hardware."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile


drivers = Path(sys.argv[1]) / "drivers"
tcpm = (drivers / "soc/samsung/shiba-tcpm.c").read_text()
bus = (drivers / "i2c/busses/i2c-exynos5.c").read_text()
transfer = (drivers / "i2c/busses/i2c-exynos5-zuma-xfer.h").read_text()


def fn(text, name):
    match = re.search(r"^static (?:bool|int|void) " + name + r"\(.*?^\}", text, re.S | re.M)
    assert match, name
    return match.group() + "\n"


source = r"""
#include <assert.h>
#include <errno.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CONFIG_SHIBA_RAM_USB_TCPM 1
#define IS_ENABLED(option) (option)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define __iomem
typedef uint8_t u8;
typedef uint32_t u32;
typedef struct { bool held; } spinlock_t;
struct device { void *data; };
struct mutex { bool held; };
struct completion { int done; };
struct tcpci_data { int unused; };
struct i2c_adapter { int nr; bool suspended; };
struct clk { bool enabled; unsigned long rate; };
static const int shiba_attach_saved[7];
#define dev_get_drvdata(dev) ((dev)->data)
static bool owner = true;
#define shiba_ram_s2idle_active() owner
"""
source += tcpm[tcpm.index("enum shiba_attach_phase {"):tcpm.index("static int shiba_attach_init(")]
source += bus[bus.index("/* Register Map */"):bus.index("static const struct exynos_hsi2c_variant exynos5250_hsi2c_data")]
source += transfer[transfer.index("struct zuma_hsi2c_phase {"):transfer.index("#define ZUMA_XFER_FIFO_ERRORS")]
source += r"""
static struct shiba_attach chip;
static struct exynos5_i2c controller;
static struct device client = { &chip }, parent = { &controller };
static u32 regs[0xc0 / sizeof(u32)];
#define REG(offset) regs[(offset) / sizeof(u32)]
static unsigned int depth, markers, locks;
static bool pending;

static void mutex_lock(struct mutex *lock)
{
    assert(depth && lock == &chip.lock && !lock->held);
    lock->held = true;
    locks++;
}

static void mutex_unlock(struct mutex *lock)
{
    assert(lock == &chip.lock && lock->held);
    lock->held = false;
}

static void disable_irq(int irq)
{
    /* Wait for any threaded handler before taking its mutex. */
    assert(irq == chip.irq && !chip.lock.held);
    if (pending)
        chip.irq_calls++;
    depth++;
}

static void enable_irq(int irq)
{
    assert(irq == chip.irq && depth);
    depth--;
}

static void i2c_mark_adapter_suspended(struct i2c_adapter *adap)
{
    assert(depth && adap == &controller.adap && !adap->suspended && !controller.lock.held);
    adap->suspended = true;
}

static void i2c_mark_adapter_resumed(struct i2c_adapter *adap)
{
    assert(depth && adap == &controller.adap && adap->suspended && !controller.lock.held);
    adap->suspended = false;
}

static void pr_info(const char *fmt, ...)
{
    if (!strncmp(fmt, "shiba-ram-tcpm:", 15)) {
        assert(!strcmp(fmt, depth ? "shiba-ram-tcpm: alert paused\n"
                                  : "shiba-ram-tcpm: alert resumed\n"));
        assert(!controller.adap.suspended);
        return;
    }
    va_list args;
    va_start(args, fmt);
    unsigned int cycle = va_arg(args, unsigned int);
    va_end(args);
    assert(!strcmp(fmt, markers % 2 ? "shiba-ram-hsi2c: resume cycle=%u\n"
                                   : "shiba-ram-hsi2c: suspend cycle=%u\n"));
    assert(cycle == markers / 2 + 1 && ++markers <= 10);
    assert(controller.shiba_suspended == (markers % 2) && controller.adap.suspended == (markers % 2));
}

#define spin_lock_irqsave(lockp, flags) do { \
    assert((lockp) == &controller.lock && !(lockp)->held); \
    (lockp)->held = true; (flags) = 42; \
} while (0)
#define spin_unlock_irqrestore(lockp, flags) do { \
    assert((lockp)->held && (flags) == 42); \
    (lockp)->held = false; \
} while (0)

static u32 readl(const void *ptr)
{
    assert(controller.lock.held && controller.adap.suspended && depth);
    assert(controller.clk->enabled && controller.pclk->enabled);
    uintptr_t offset = (uintptr_t)ptr - (uintptr_t)regs;
    assert(offset < sizeof(regs) && !(offset % sizeof(u32)));
    return REG(offset);
}

/* Generic noirq clock gating and reinitialization are forbidden on Zuma. */
#define clk_unprepare(clock) abort()
#define clk_disable(clock) abort()
#define clk_disable_unprepare(clock) abort()
#define clk_prepare_enable(clock) (abort(), -1)
#define exynos5_hsi2c_clock_setup(i2c) (abort(), -1)
#define exynos5_i2c_init(i2c) abort()
"""
source += bus[bus.index("static const struct exynos_hsi2c_variant zuma_hsi2c_data"):bus.index("static const struct of_device_id exynos5_i2c_match")]
source += fn(transfer, "zuma_hsi2c_mode_valid")
for name in ("shiba_tcpm_suspend", "shiba_tcpm_resume"):
    source += fn(tcpm, name)
for name in ("zuma_hsi2c_idle", "zuma_hsi2c_suspend", "zuma_hsi2c_resume",
             "exynos5_i2c_suspend_noirq", "exynos5_i2c_resume_noirq"):
    source += fn(bus, name)
assert "DEFINE_SIMPLE_DEV_PM_OPS(shiba_tcpm_pm, shiba_tcpm_suspend, shiba_tcpm_resume)" in tcpm
assert re.search(r"\.pm\s*=\s*&shiba_tcpm_pm,", tcpm)
assert "SYSTEM_SLEEP_PM_OPS(zuma_hsi2c_suspend, zuma_hsi2c_resume)" in bus

source += r"""
#define REJECT_CLIENT(field, bad) do { \
    __auto_type saved = (field); \
    (field) = (bad); \
    unsigned int before = depth; \
    assert(shiba_tcpm_suspend(&client) == -EBUSY); \
    assert(depth == before && !chip.lock.held); \
    (field) = saved; \
} while (0)

#define REJECT_BUS(field, bad) do { \
    __auto_type saved = (field); \
    (field) = (bad); \
    unsigned int before = markers; \
    bool asleep = controller.shiba_suspended; \
    if (asleep) \
        assert(zuma_hsi2c_resume(&parent) == -EIO); \
    else \
        assert(zuma_hsi2c_suspend(&parent) == -EBUSY); \
    assert(controller.adap.suspended == asleep && controller.shiba_suspended == asleep); \
    assert(!controller.lock.held && markers == before); \
    (field) = saved; \
} while (0)

/* Before sleep, restore the adapter after a rejected idle check. On failed
 * retention keep transfers blocked, including throughout a diagnostic retry. */
static void not_idle(void)
{
    struct zuma_hsi2c_xfer *xfer = controller.zuma_xfer;
    REJECT_BUS(xfer->active, true);
    REJECT_BUS(xfer->busy, true);
    REJECT_BUS(xfer->poisoned, true);
    REJECT_BUS(REG(HSI2C_INT_ENABLE), HSI2C_INT_RX_ALMOSTFULL_EN);
    REJECT_BUS(REG(HSI2C_INT_STATUS), HSI2C_INT_TIMEOUT);
    REJECT_BUS(REG(HSI2C_CTL), HSI2C_MASTER | HSI2C_SW_RST);
    REJECT_BUS(REG(HSI2C_CONF), 0);
    REJECT_BUS(REG(HSI2C_CONF), HSI2C_AUTO_MODE | HSI2C_HS_MODE);
    REJECT_BUS(REG(HSI2C_CONF), HSI2C_AUTO_MODE | HSI2C_10BIT_ADDR_MODE);
    REJECT_BUS(REG(HSI2C_TIMEOUT), HSI2C_TIMEOUT_EN);
    REJECT_BUS(REG(HSI2C_AUTO_CONF), HSI2C_MASTER_RUN);
    REJECT_BUS(REG(HSI2C_TRANS_STATUS), HSI2C_MASTER_BUSY);
    REJECT_BUS(REG(HSI2C_TRANS_STATUS), HSI2C_SLAVE_BUSY);
    REJECT_BUS(REG(HSI2C_FIFO_STATUS), HSI2C_TX_FIFO_EMPTY);
    REJECT_BUS(REG(HSI2C_FIFO_STATUS), HSI2C_RX_FIFO_EMPTY);
    REJECT_BUS(REG(HSI2C_FIFO_STATUS), 0x01010101);
}

int main(void)
{
    struct zuma_hsi2c_xfer xfer = { .i2c = &controller };
    struct clk clk = { true, 399360000 }, pclk = { true, 66624000 };
    struct exynos_hsi2c_variant other = { .hw = I2C_TYPE_EXYNOS5 };
    chip = (struct shiba_attach){ .irq = 96, .irq_enabled = true, .phase = ATTACH_ARMED };
    controller = (struct exynos5_i2c){
        .zuma_xfer = &xfer, .variant = &zuma_hsi2c_data, .dev = &parent,
        .clk = &clk, .pclk = &pclk, .regs = regs, .adap.nr = 20,
    };
    REG(HSI2C_CTL) = HSI2C_MASTER;
    REG(HSI2C_CONF) = HSI2C_AUTO_MODE;
    REG(HSI2C_FIFO_STATUS) = HSI2C_RX_FIFO_EMPTY | HSI2C_TX_FIFO_EMPTY;
    REJECT_CLIENT(owner, false);
    REJECT_CLIENT(chip.phase, ATTACH_NEW);
    REJECT_CLIENT(chip.phase, ATTACH_MANAGING);
    REJECT_CLIENT(chip.phase, ATTACH_ERROR);
    REJECT_CLIENT(chip.tcpci, (void *)&chip);
    REJECT_CLIENT(chip.stopping, true);
    REJECT_CLIENT(chip.irq_faulted, true);
    REJECT_CLIENT(chip.irq_calls, 1);
    REJECT_CLIENT(chip.io_errors, 1);
    depth = 1;  /* An already-masked IRQ must stay masked on rejection. */
    REJECT_CLIENT(chip.irq_enabled, false);
    depth = 0;
    pending = true;
    assert(shiba_tcpm_suspend(&client) == -EBUSY && !depth && chip.irq_calls == 1);
    chip.irq_calls = 0;
    pending = false;
    assert(zuma_hsi2c_resume(&parent) == -EIO);
    assert(!shiba_tcpm_suspend(&client) && depth == 1);
    REJECT_BUS(owner, false);
    REJECT_BUS(controller.variant, &other);
    REJECT_BUS(controller.zuma_xfer, NULL);
    not_idle();
    assert(!shiba_tcpm_resume(&client) && !depth && !markers);
    for (unsigned int cycle = 1; cycle <= 5; ++cycle) {
        unsigned int before = locks;
        assert(!shiba_tcpm_suspend(&client) && depth == 1 && !chip.lock.held);
        assert(locks == before + 1);
        assert(!zuma_hsi2c_suspend(&parent));
        assert(zuma_hsi2c_suspend(&parent) == -EBUSY);
        if (cycle != 1) {
            assert(!exynos5_i2c_suspend_noirq(&parent));
            assert(!exynos5_i2c_resume_noirq(&parent));
        }
        if (cycle == 3)
            not_idle();
        assert(!zuma_hsi2c_resume(&parent));
        assert(!shiba_tcpm_resume(&client) && !depth);
        assert(markers == cycle * 2 && controller.shiba_cycles == cycle);
        assert(!controller.lock.held && !controller.adap.suspended && !controller.shiba_suspended);
    }
    assert(!shiba_tcpm_suspend(&client));
    assert(zuma_hsi2c_suspend(&parent) == -EBUSY);
    assert(!shiba_tcpm_resume(&client) && !depth && !controller.adap.suspended);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="shiba-ram-tcpm-pm-") as folder:
    exe = Path(folder) / "probe"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-x", "c", "-", "-o", exe],
                   input=source, text=True, check=True)
    subprocess.run([exe], cwd=folder, check=True, timeout=3)
print("Passed MAX77759 IRQ gating, HSI2C idle and retention checks, noirq bypass and five PM cycles.")

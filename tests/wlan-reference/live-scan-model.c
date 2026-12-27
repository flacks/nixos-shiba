// SPDX-License-Identifier: GPL-2.0-only
/* Inject a mismatch at every route read on both sides of a PCI access. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <linux/pci_regs.h>

typedef uint32_t u32;
#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
struct shiba_phy_io {
    void *bridge, *cfg, *elbi, *outbound;
    bool bridge_decode, decode_pending, claim_test, owned_chipid_test, live_config_test;
};

static u32 bridge[0x8c0/4] = {
    [0] = 0xa5a5144d, [1] = 0x00100000, [3] = 0x10000, [6] = 0x10100,
    [15] = 0x1ff, [0x80/4] = 0x30110000,
};
static u32 cfg[64] = {0x444414e4};
static u32 elbi[0x300/4] = {[0x54/4] = 1, [0x74/4] = 1, [0x2c8/4] = 0x11};
static u32 outbound[0x408/4] = {4, 0x80000000, 0x60ffe000, 0, 0x60ffefff, 0x01000000};
static struct shiba_phy_io regs = {
    .bridge = bridge, .cfg = cfg, .elbi = elbi, .outbound = outbound,
};
static unsigned checks, fail_at, data_reads, guards, failed_guard, scans;
static int scan_result;
static bool endpoint;

static u32 readl(const void *addr)
{
    u32 value = *(const u32 *)addr;

    if (addr == cfg || addr == bridge) {
        assert(addr == (endpoint ? cfg : bridge) && !data_reads++);
        return value;
    }
    return ++checks == fail_at ? value ^ 1 : value;
}

static int shiba_cfg_check(struct shiba_phy_io *io, bool live, bool enabled)
{
    assert(io == &regs && live && enabled && guards == scans);
    return ++guards == failed_guard ? -EBUSY : 0;
}

static int shiba_scan_locked(struct shiba_phy_io *io, bool claim)
{
    assert(io == &regs && guards == 1 && !scans++ && claim == regs.claim_test);
    return scan_result;
}

#include "live-scan.h"

int main(void)
{
    unsigned total = 0;
    assert(!shiba_direct_config(NULL) && !shiba_direct_config(&regs));
    regs.live_config_test = true;
    assert(shiba_direct_config(&regs));
    assert(shiba_config_base(&regs, false) == bridge && shiba_config_base(&regs, true) == cfg);
    assert(!shiba_config_route(&regs) && !checks);
    regs.owned_chipid_test = true;
    regs.decode_pending = true;
    assert(!shiba_config_route(&regs) && !checks);
    regs.decode_pending = false;
    regs.bridge_decode = true;
    assert(!shiba_config_route(&regs) && !checks);
    regs.bridge_decode = false;
    assert(shiba_config_route(&regs) && checks == 18);
    for (fail_at = 1; fail_at <= 18; fail_at++) {
        checks = 0;
        assert(!shiba_config_route(&regs) && checks == fail_at);
        total++;
    }
    regs.live_config_test = regs.owned_chipid_test = false;

    for (int child = 0; child <= 1; child++) {
        u32 value;
        endpoint = child;
        checks = fail_at = data_reads = 0;
        assert(!shiba_live_read(&regs, child, 0, &value) && data_reads == 1);
        assert(value == (child ? 0x444414e4 : 0xa5a5144d) && checks == 38);
        for (fail_at = 1; fail_at <= 38; fail_at++) {
            data_reads = checks = 0;
            assert(shiba_live_read(&regs, child, 0, &value) == (fail_at <= 19 ? -EBUSY : -EIO));
            assert(checks == fail_at && data_reads == (fail_at > 19));
            total++;
        }
    }
    for (failed_guard = 0; failed_guard <= 2; failed_guard++) {
        for (int fail = 0; fail <= 1; fail++) {
            regs.claim_test = fail;
            guards = scans = 0;
            scan_result = fail ? -EIO : 0;
            int rc = shiba_live_scan(&regs);
            assert(scans == (failed_guard != 1) && guards == 1 + scans);
            assert(rc == (failed_guard == 1 ? -EBUSY : fail ? -EIO : failed_guard ? -EBUSY : 0));
        }
    }
    printf("Live PCI scan checked %u MMIO faults and six scan/guard outcomes.\n", total);
    return 0;
}

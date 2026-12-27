// SPDX-License-Identifier: GPL-2.0-only
/* Isolate outbound and Type 1 memory tests from the PLL and pin model.
 * No address write is permitted while any viewport is enabled.
 */
#include <assert.h>
#include <errno.h>
#include <linux/pci_regs.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define pr_err(...) (++errors)
typedef uint32_t u32;
typedef uint16_t u16;

struct shiba_phy_io {
    void *bridge, *outbound, *elbi, *clkreq, *cfg;
    u32 retained;
    bool layout_test, decode_test, decode_pending, bridge_decode;
};

static u32 bridge[0x8c0/4], elbi[0x58/4], atu[0x41c/4], saved[ARRAY_SIZE(atu)];
static struct shiba_phy_io regs;
static unsigned int reads, writes, guards, sleeps, errors;
static unsigned int bad_read, drop, bad_guard, interference;
static unsigned int order[10];
static bool toggle, stuck;
static unsigned int delay, stale_zero, clears, enables, foreign;
static bool memory;
static unsigned int staged_reads;

#define BRIDGE_MEM ((0x60000000U >> 16) | (0x605fffffU & 0xfff00000U))

static int shiba_pma_setting_check(struct shiba_phy_io *r, bool l2)
{
    assert(r == &regs && !l2);
    return ++guards == bad_guard ? -EIO : 0;
}

static void usleep_range(int low, int high)
{
    assert(low == 10 && high == 20);
    sleeps++;
}

static const unsigned int offsets[] = {0x10, 0x14, 0x38, 0x1c, 0x28};
static const u32 originals[] = {4, 0, 0, 0, 0};
static const u32 requests[] = {~0U, ~0U, 0xfffff800, 0xe0f0, ~0U};
static const u32 implemented[] = {0xffff0004, 0xff, 0xffff8000, 0xe0f0, 0xff};
static bool sizing, serr, rrs, intx;
#include "root-setup-model.h"
static bool setup;
static unsigned int pm_reads, event;
static struct root_request trace[18];
static unsigned int restore_reads, restore_guards, retry_reads, retry_guards;
static u32 response[5], masks[5], idle[ARRAY_SIZE(bridge)];
static unsigned int recovery, half_reads;

static void setup_write(u32 value, void *addr, unsigned int width)
{
    unsigned int off = (unsigned char *)addr - (unsigned char *)bridge;
    unsigned int shift = (off % 4) * 8;
    u32 mask = width == 2 ? 0xffffU : ~0U;
    assert(!bridge[0x8bc/4] && !elbi[0x54/4] && !memcmp(atu, saved, sizeof(atu)));
    assert(writes < ARRAY_SIZE(trace));
    trace[writes++] = (struct root_request){off, width, value};
    if (off == 0x8c || off == 4 || off == 0x3e) {
        assert(width == 2 && (!value || value == (off == 4 ? 0x400U : off == 0x8c ? 16U : 2U)));
    } else {
        unsigned int i = 0;
        while (i < ARRAY_SIZE(offsets) && off != offsets[i]) i++;
        assert(i < ARRAY_SIZE(offsets) && width == (i == 3 ? 2U : 4U));
        assert(value == requests[i] || value == originals[i]);
        if (value == requests[i]) value = response[i];
    }
    if (off != 0x8c) assert(bridge[0x8c/4] == 0x10010);
    if (off != 4) assert(bridge[1] == 0x00100000);
    if (writes == drop && foreign)
        bridge[off/4] = foreign;
    if (writes != drop)
        bridge[off/4] = (bridge[off/4] & ~(mask << shift)) | (value << shift);
}

static void size_write(u32 value, void *addr, bool half)
{
    unsigned int i = (writes - recovery) / 2;
    bool undo = (writes - recovery) % 2 || recovery;
    assert(i < ARRAY_SIZE(offsets) && addr == &bridge[offsets[i]/4]);
    assert(half == (i == 3));
    assert(!bridge[0x8bc/4] && !elbi[0x54/4] && !memcmp(atu, saved, sizeof(atu)));
    assert(bridge[1] == 0x00100000 && !bridge[6]);
    assert(value == (undo ? originals[i] : requests[i]));
    if (!undo)
        assert(!memcmp(bridge, idle, sizeof(bridge)));
    else
        assert(*(u32 *)addr == response[i] || *(u32 *)addr == originals[i]);
    writes++;
    if (writes == drop || (undo && stuck)) {
        if (undo && !recovery)
            recovery = 1;
        if (interference)
            atu[interference/4] = BIT(31);
        if (foreign)
            *(u32 *)addr = foreign;
        return;
    }
    *(u32 *)addr = undo ? originals[i] : response[i];
}

static u32 readl(const void *addr)
{
    assert(!rrs || addr != &bridge[0x90/4]);
    if (++reads == bad_read)
        return sizing ? (*(const u32 *)addr ^ 1) : ~0U;
    if (memory && addr == &bridge[8] && bridge[8] == BRIDGE_MEM &&
        ++staged_reads == 3 && stale_zero)
        return 0;
    if (addr == &atu[0x204/4] && atu[0x204/4] == BIT(31)) {
        if (!clears && delay) {
            delay--;
            return 0;
        }
        if (clears && stale_zero) {
            stale_zero--;
            return 0;
        }
    }
    return *(const u32 *)addr;
}

static void writel(u32 value, void *addr)
{
    if (setup) {
        setup_write(value, addr, 4);
        return;
    }
    assert(!serr && !rrs && !intx);
    if (sizing) {
        size_write(value, addr, false);
        return;
    }
    u32 *p = addr;
    assert(!elbi[0x54/4] && bridge[1] == 0x00100000 && !bridge[6]);
    assert(!atu[1] && !atu[0x404/4]);
    if (memory) {
        assert(p == &bridge[8] && !bridge[0x8bc/4]);
        assert(!memcmp(atu, saved, sizeof(atu)));
        assert(writes < 3);
        if (!writes)
            assert(!*p && value == BRIDGE_MEM);
        else
            assert(*p == BRIDGE_MEM && !value);
        if (++writes != drop && !(stuck && !value))
            *p = value;
        if (value && foreign)
            *p = foreign;
        if (value && interference)
            atu[interference/4] = BIT(31);
        return;
    }
    assert(p == &atu[0x204/4] || p == &atu[0x208/4] ||
           p == &atu[0x210/4] || p == &atu[0x214/4]);
    assert(writes < ARRAY_SIZE(order));
    order[writes++] = (p - atu) * 4;
    if (p == &atu[0x204/4]) {
        assert(toggle && (*p == 0 || *p == BIT(31)));
        if (value) {
            assert(value == BIT(31) && !*p && writes == 4 && !enables && !clears);
            assert(!atu[0x200/4] && !atu[0x20c/4] && !atu[0x218/4]);
            assert(atu[0x208/4] == 0x60000000 && atu[0x210/4] == 0x605fffff);
            assert(atu[0x214/4] == 0x60000000);
            enables++;
        } else {
            assert(enables == 1 && clears < 2);
            clears++;
            if (stuck)
                return;
        }
        if (writes != drop)
            *p = value;
        if (value && foreign)
            atu[foreign/4] = 0x80000001;
        return;
    }
    assert(!atu[0x204/4] && (!enables || clears));
    u32 idle = saved[p - atu];
    u32 staged = p == &atu[0x210/4] ? 0x605fffff : 0x60000000;
    assert((*p == idle && value == staged) || (*p == staged && value == idle));
    if (writes != drop)
        *p = value;
    if (writes == 3 && interference)
        atu[interference/4] = 0x80000000;
}

/* The unpowered cases must never enter a live configuration path. */
struct shiba_route;
struct shiba_train_trace { u32 masks[6]; };
static const u32 shiba_cfg_live[7];
static int shiba_cfg_guard(struct shiba_phy_io *r, bool routed, bool enabled, u32 mem)
{
    (void)r; (void)routed; (void)enabled; (void)mem;
    assert(0);
}
static int shiba_release_active(struct shiba_phy_io *r, bool high)
{
    (void)r; (void)high;
    assert(0);
}
static int shiba_assign_check(struct shiba_phy_io *r, const struct shiba_train_trace *t,
                              unsigned count, bool *idle, struct shiba_route *layout)
{
    (void)r; (void)t; (void)count; (void)idle; (void)layout;
    assert(0);
}

static int shiba_decode_cycle(struct shiba_phy_io *r, const struct shiba_train_trace *t,
                              struct shiba_route *layout)
{
    (void)r; (void)t; (void)layout;
    assert(0);
}

static u32 readw(const void *addr)
{
    if (setup) {
        unsigned int off = (const unsigned char *)addr - (const unsigned char *)bridge;
        assert(off == 4 || off == 6 || off == 0x1c || off == 0x3e ||
               off == 0x42 || off == 0x44 || off == 0x8c || off == 0x8e);
        if (off == 0x44 && ++pm_reads == event)
            bridge[off/4] |= BIT(15);
        return ((bridge[off/4] >> ((off % 4) * 8)) & 0xffff) ^ (++reads == bad_read);
    }
    if (rrs || intx) {
        unsigned int offset = intx ? 4 : 0x8c;
        bool high = addr == (unsigned char *)bridge + offset + 2;
        assert(high || addr == &bridge[offset/4]);
        half_reads++;
        u32 sample = (bridge[offset/4] >> (high ? 16 : 0)) & 0xffff;
        return sample ^ (++reads == bad_read);
    }
    if (serr) {
        assert(addr == (unsigned char *)bridge + 0x3e);
        half_reads++;
        return (bridge[15] >> 16) ^ (++reads == bad_read);
    }
    assert(sizing && addr == &bridge[7]);
    half_reads++;
    return readl(addr) & 0xffff;
}

static void writew(u32 val, void *addr)
{
    if (setup) {
        setup_write(val, addr, 2);
        return;
    }
    assert(sizing && val <= 0xffff);
    if (serr || rrs || intx) {
        unsigned int offset = intx ? 4 : rrs ? 0x8c : 0x3e;
        unsigned int index = offset / 4;
        unsigned int shift = serr ? 16 : 0;
        u32 set = intx ? 0x400 : rrs ? 0x10 : 2;
        assert(addr == (unsigned char *)bridge + offset && writes < 3);
        assert(val == (writes ? 0 : set) && !elbi[0x54/4]);
        assert(!memcmp(atu, saved, sizeof(atu)));
        for (unsigned int i = 0; i < ARRAY_SIZE(bridge); i++) {
            u32 expected = idle[i];
            if (i == index && writes && drop != 1) expected |= set << shift;
            assert(bridge[i] == expected);
        }
        if (++writes == 2) {
            restore_reads = reads;
            restore_guards = guards;
        }
        if (writes == 3) {
            retry_reads = reads;
            retry_guards = guards;
        }
        if (writes == drop || (stuck && writes > 1)) {
            if (foreign) bridge[index] = foreign;
            if (interference) atu[interference/4] = BIT(31);
            return;
        }
        bridge[index] = (val << shift) | (bridge[index] & ~(0xffffU << shift));
        return;
    }
    size_write(val, addr, true);
}

static int shiba_phy_active(const struct shiba_phy_io *r)
{
    assert(sizing && r == &regs);
    return ++guards == bad_guard ? -EIO : 0;
}

#include "atu-stage.h"

static void reset(void)
{
    memset(bridge, 0, sizeof(bridge));
    memset(elbi, 0, sizeof(elbi));
    memset(atu, 0, sizeof(atu));
    for (unsigned int i = 0; i < 3; i++)
        atu[(0x200*i + 0x10)/4] = 0xfff;
    memcpy(saved, atu, sizeof(saved));
    bridge[1] = 0x00100000;
    bridge[3] = 0x00010000;
    bridge[9] = 0x00010001;
    bridge[15] = 0x1ff;
    regs = (struct shiba_phy_io){ .bridge = bridge, .outbound = atu, .elbi = elbi };
    reads = writes = guards = sleeps = errors = bad_read = drop = bad_guard = interference = 0;
    delay = stale_zero = clears = enables = foreign = 0;
    staged_reads = 0;
    stuck = false;
}

static void fault(void)
{
    assert(shiba_atu_stage(&regs, toggle) < 0);
    assert(!memcmp(atu, saved, sizeof(atu)));
}

static void exercise(bool active)
{
    const unsigned int offsets[] = { 0x208, 0x210, 0x214, 0x214, 0x210, 0x208 };
    const unsigned int cycle[] = { 0x208, 0x210, 0x214, 0x204, 0x204, 0x214, 0x210, 0x208 };
    toggle = active;
    reset();
    assert(!shiba_atu_stage(&regs, toggle));
    assert(!memcmp(atu, saved, sizeof(atu)) && !errors);
    if (toggle) {
        assert(writes == ARRAY_SIZE(cycle) && !memcmp(order, cycle, sizeof(cycle)));
        assert(sleeps == 5 && guards == 28 && reads == 525 && enables == 1 && clears == 1);
    } else {
        assert(writes == ARRAY_SIZE(offsets) && !memcmp(order, offsets, sizeof(offsets)));
        assert(sleeps == 3 && guards == 19 && reads == 358);
    }
    unsigned int nr = reads, ng = guards, nw = writes;
    for (unsigned int i = 1; i <= nr; i++) {
        reset();
        bad_read = i;
        fault();
        if (i <= 82)
            assert(!writes);
    }
    for (unsigned int i = 1; i <= ng; i++) {
        reset();
        bad_guard = i;
        fault();
    }
    for (unsigned int i = 1; i <= nw; i++) {
        reset();
        drop = i;
        fault();
        if (toggle && i == 4)
            assert(writes == 8 && clears == 1 && sleeps == 9);
        else if (i > 3)
            assert(writes == nw + 1 && !errors);
    }
    reset();
    regs.clkreq = &regs;
    fault();
    regs.clkreq = NULL;
    regs.cfg = &regs;
    fault();
    regs.cfg = NULL;
    regs.retained = 0x400;
    fault();
    assert(!reads && !writes);
    for (unsigned int i = 0; i < 3; i++) {
        reset();
        atu[(i*0x200 + 4)/4] = 0x80000000;
        assert(shiba_atu_stage(&regs, toggle) < 0 && !writes);
    }
    /* Never undo into an enabled viewport or overwrite a foreign value. */
    const unsigned int unsafe[] = { 0x204, 0x214 };
    for (unsigned int i = 0; i < ARRAY_SIZE(unsafe); i++) {
        reset();
        interference = unsafe[i];
        assert(shiba_atu_stage(&regs, toggle) < 0 && writes == 3 && errors == 1);
        assert(atu[interference/4] == 0x80000000);
    }
    printf("ATU %s passed %u read faults, %u guard faults and %u dropped writes.\n",
           toggle ? "toggle" : "staging", nr, ng, nw);
}

static void memory_fault(void)
{
    assert(shiba_bridge_mem(&regs) < 0 && !errors);
    assert(!bridge[8] && !memcmp(atu, saved, sizeof(atu)));
}

static void exercise_memory(void)
{
    memory = true;
    reset();
    assert(!shiba_bridge_mem(&regs));
    assert(!errors && writes == 2 && !bridge[8] && staged_reads == 3);
    assert(!memcmp(atu, saved, sizeof(atu)));
    assert(reads == 262 && guards == 13 && sleeps == 3);
    unsigned int nr = reads, ng = guards;
    for (unsigned int i = 1; i <= nr; i++) {
        reset();
        bad_read = i;
        memory_fault();
        assert(writes == (i <= 84 ? 0 : 2));
    }
    for (unsigned int i = 1; i <= ng; i++) {
        reset();
        bad_guard = i;
        memory_fault();
        assert(writes == (i <= 4 ? 0 : 2));
    }
    for (unsigned int i = 1; i <= 2; i++) {
        reset();
        drop = i;
        memory_fault();
        assert(writes == (i == 1 ? 1 : 3));
    }
    reset();
    regs.clkreq = &regs;
    memory_fault();
    regs.clkreq = NULL;
    regs.cfg = &regs;
    memory_fault();
    regs.cfg = NULL;
    regs.retained = 0x400;
    memory_fault();
    assert(!reads && !writes);

    /* Reject live command bits, non-idle windows, override and training. */
    u32 *busy[] = { &bridge[1], &bridge[8], &bridge[9], &bridge[0x8bc/4],
                    &elbi[0x54/4], &atu[1], &atu[0x204/4], &atu[0x404/4] };
    for (unsigned int i = 0; i < ARRAY_SIZE(busy); i++) {
        reset();
        *busy[i] ^= i < 5 ? 1 : BIT(31);
        assert(shiba_bridge_mem(&regs) < 0 && !writes);
    }
    /* The third live read is the undo precheck. Recheck even a false idle. */
    reset();
    stale_zero = 1;
    memory_fault();
    assert(writes == 2);
    reset();
    stuck = true;
    assert(shiba_bridge_mem(&regs) < 0 && errors == 1 && writes == 3);
    assert(bridge[8] == BRIDGE_MEM);
    reset();
    foreign = 0x60106000;
    assert(shiba_bridge_mem(&regs) < 0 && errors == 1 && writes == 1);
    assert(bridge[8] == foreign);
    for (unsigned int i = 0; i < 3; i++) {
        reset();
        interference = 0x200*i + 4;
        assert(shiba_bridge_mem(&regs) < 0 && errors == 1 && writes == 1);
        assert(bridge[8] == BRIDGE_MEM && atu[interference/4] == BIT(31));
    }
    printf("Bridge memory passed %u read faults, %u guard faults, both drops and rollback checks.\n",
           nr, ng);
}

static int run_size(void)
{
    u32 header[ARRAY_SIZE(shiba_size_idle)];
    memcpy(header, shiba_size_idle, sizeof(header));
    return shiba_bridge_size(&regs, header, masks, false);
}

static void start_size(void)
{
    reset();
    sizing = true;
    serr = rrs = intx = false;
    recovery = half_reads = 0;
    bridge[2] = 1;
    bridge[4] = 4;
    memcpy(idle, bridge, sizeof(bridge));
    memcpy(response, implemented, sizeof(response));
    memset(masks, 0, sizeof(masks));
}

static void check_idle(void)
{
    assert(!memcmp(bridge, idle, sizeof(bridge)));
    assert(!memcmp(atu, saved, sizeof(atu)));
}

static void exercise_size(void)
{
    start_size();
    assert(!run_size() && writes == 10 && !errors && half_reads == 2);
    assert(!memcmp(masks, response, sizeof(masks)));
    check_idle();
    unsigned int nr = reads, ng = guards;

    for (unsigned int i = 1; i <= nr; i++) {
        start_size();
        bad_read = i;
        assert(run_size() < 0);
        check_idle();
    }
    for (unsigned int i = 1; i <= ng; i++) {
        start_size();
        bad_guard = i;
        assert(run_size() < 0);
        check_idle();
    }
    /* No response and an ignored probe have the same readback. */
    for (unsigned int i = 0; i < 16; i++) {
        start_size();
        for (unsigned int j = 0; j < 5; j++)
            if (!(i & BIT(j ? j - 1 : 0)))
                response[j] = originals[j];
        assert(!run_size() && writes == 10 && !errors);
        assert(!memcmp(response, masks, sizeof(masks)));
        check_idle();
    }
    for (unsigned int i = 0; i < 5; i++) {
        start_size();
        drop = 2*i + 1;
        assert(!run_size() && writes == 10 && masks[i] == originals[i]);
        check_idle();

        start_size();
        drop = 2*i + 2;
        assert(run_size() == -EAGAIN && writes == drop + 1 && !errors);
        check_idle();

        start_size();
        response[i] ^= 1;
        assert(run_size() == -EIO && writes == 2*i + 2 && errors == 1);
        check_idle();

        start_size();
        drop = 2*i + 2;
        foreign = 0x1234;
        assert(run_size() == -EIO && writes == drop && errors == 1);
        assert(bridge[offsets[i]/4] == foreign);

        start_size();
        drop = 2*i + 2;
        interference = 0x204;
        assert(run_size() == -EIO && writes == drop && errors == 1);
        assert(bridge[offsets[i]/4] == implemented[i]);
    }

    start_size();
    stuck = true;
    assert(run_size() == -EIO && writes == 3 && errors == 1 && bridge[4] == implemented[0]);
    for (unsigned int i = 0; i < ARRAY_SIZE(shiba_size_idle); i++) {
        start_size();
        u32 header[ARRAY_SIZE(shiba_size_idle)];
        memcpy(header, shiba_size_idle, sizeof(header));
        header[i] ^= 1;
        assert(shiba_bridge_size(&regs, header, masks, false) == -EBUSY && !writes);
    }
    for (unsigned int i = 0; i < 4; i++) {
        start_size();
        if (i == 0) regs.clkreq = atu;
        if (i == 1) regs.cfg = atu;
        if (i == 2) regs.layout_test = true;
        if (i == 3) regs.retained = BIT(10);
        assert(run_size() == -EBUSY && !writes);
    }
    printf("Bridge sizing passed %u read faults, %u guard faults, 16 mask cases and five guarded restores.\n",
           nr, ng);
}

static int run_serr(void)
{
    u32 header[ARRAY_SIZE(shiba_size_idle)];
    u16 samples[3] = {~0, ~0, ~0};
    memcpy(header, shiba_size_idle, sizeof(header));
    serr = true;
    int ret = shiba_bridge_serr(&regs, header, samples, false);
    if (!ret)
        assert(!samples[0] && samples[1] == 2 && !samples[2]);
    return ret;
}

static void exercise_serr(void)
{
    start_size();
    assert(!run_serr() && half_reads == 4 && writes == 2 && !errors);
    check_idle();
    unsigned int nr = reads, ng = guards;
    for (unsigned int i = 1; i <= nr; i++) {
        start_size();
        bad_read = i;
        assert(run_serr() < 0 && writes != 1 && writes <= 2);
        check_idle();
    }
    for (unsigned int i = 1; i <= ng; i++) {
        start_size();
        bad_guard = i;
        assert(run_serr() < 0 && writes != 1 && writes <= 2);
        check_idle();
    }
    start_size();
    drop = 1;
    assert(run_serr() < 0 && writes == 2);
    check_idle();
    start_size();
    drop = 2;
    assert(run_serr() == -EAGAIN && writes == 3 && !errors);
    check_idle();
    unsigned int first = restore_reads, last = retry_reads;
    unsigned int gfirst = restore_guards, glast = retry_guards;
    assert(last > first && glast > gfirst);
    for (unsigned int i = first + 1; i <= last; i++) {
        start_size();
        drop = 2;
        bad_read = i;
        assert(run_serr() == -EIO && writes == 2 && errors == 1);
    }
    for (unsigned int i = gfirst + 1; i <= glast; i++) {
        start_size();
        drop = 2;
        bad_guard = i;
        assert(run_serr() == -EIO && writes == 2 && errors == 1);
    }
    start_size();
    stuck = true;
    assert(run_serr() == -EIO && writes == 3 && errors == 1 && bridge[15] == 0x201ff);
    for (unsigned int i = 0; i < 32; i++) {
        start_size();
        bridge[15] ^= BIT(i);
        assert(run_serr() < 0 && !writes);
        start_size();
        drop = 2;
        foreign = 0x201ff ^ BIT(i);
        /* Toggling the SERR bit itself produces the exact idle value. */
        int ret = run_serr();
        assert((foreign == 0x1ff ? !ret : ret < 0) && writes == 2 && bridge[15] == foreign);
    }
    for (unsigned int i = 0; i < 3; i++) {
        start_size();
        drop = 2;
        interference = i * 0x200 + 4;
        assert(run_serr() == -EIO && writes == 2 && errors == 1);
    }
    for (unsigned int i = 0; i < 4; i++) {
        start_size();
        if (i == 0) regs.clkreq = atu;
        if (i == 1) regs.cfg = atu;
        if (i == 2) regs.layout_test = true;
        if (i == 3) regs.retained = BIT(10);
        assert(run_serr() == -EBUSY && !writes);
    }
    printf("Bridge SERR passed %u read faults, %u guard faults, %u retry faults and 64 changed words.\n",
           nr, ng, last - first + glast - gfirst);
}

static void start_control(bool command)
{
    start_size();
    intx = command;
    rrs = !command;
    bridge[0x70/4] = 0x00420010;
    bridge[0x8c/4] = 0x00010000;
    memcpy(idle, bridge, sizeof(bridge));
}

static int run_control(void)
{
    u32 header[ARRAY_SIZE(shiba_size_idle)];
    memcpy(header, shiba_size_idle, sizeof(header));
    return intx ? shiba_bridge_intx(&regs, header) : shiba_bridge_rrs(&regs, header, false);
}

static void start_setup(void)
{
    static const u32 measured[] = {0xfff00004, ~0U, 0xffff0000, 0xe0f0, ~0U};
    start_control(false);
    setup = true;
    pm_reads = event = 0;
    bridge[0x40/4] = 0xc9c35001;
    bridge[0x44/4] = 8;
    memcpy(idle, bridge, sizeof(bridge));
    memcpy(response, measured, sizeof(response));
}

static int run_setup(void)
{
    u32 header[ARRAY_SIZE(shiba_size_idle)];
    memcpy(header, shiba_size_idle, sizeof(header));
    return shiba_bridge_rrs(&regs, header, true);
}

static void exercise_setup(void)
{
    start_setup();
    assert(!run_setup() && writes == 16 && pm_reads == 8 && !errors);
    check_idle();
    unsigned int nr = reads, ng = guards, nw = writes;
    for (unsigned int i = 0; i < ARRAY_SIZE(root_requests) - 1; i++) {
        assert(trace[i].offset == root_requests[i].offset);
        assert(trace[i].width == root_requests[i].width);
        assert(trace[i].value == root_requests[i].value);
    }
    assert(trace[14].offset == 0x3e && !trace[14].value);
    assert(trace[15].offset == 0x8c && !trace[15].value);
    for (unsigned int i = 1; i <= nr + ng + nw; i++) {
        start_setup();
        if (i <= nr) bad_read = i;
        else if (i <= nr + ng) bad_guard = i - nr;
        else drop = i - nr - ng;
        assert(run_setup() < 0);
        check_idle();
    }
    for (unsigned int i = 1; i <= 8; i++) {
        start_setup();
        event = i;
        assert(run_setup() < 0);
        idle[0x44/4] |= BIT(15);
        check_idle();
    }
    for (unsigned int i = 0; i < ARRAY_SIZE(response); i++) {
        start_setup();
        response[i] = i == 3 ? 0 : implemented[i];
        assert(run_setup() < 0);
        check_idle();
    }
    /* A changed Bridge Control word invalidates the outer guard too.
     * Refuse both clears in that case, even though RRS is still set.
     */
    for (unsigned int i = 0; i < 32; i++) {
        for (unsigned int j = 14; j <= 16; j++) {
            start_setup();
            drop = j;
            bool outer = j == 16;
            unsigned int index = outer ? 0x8c/4 : 0x3c/4;
            foreign = (outer ? 0x00010010 : 0x000201ff) ^ BIT(i);
            int ret = run_setup();
            if (foreign == idle[index]) {
                /* A dropped set fails. A restore that already took
                 * effect is indistinguishable from a successful write.
                 */
                assert(j == 14 ? ret < 0 : !ret);
                check_idle();
                continue;
            }
            assert(ret < 0 && writes == j && bridge[index] == foreign);
            if (!outer) assert(bridge[0x8c/4] == 0x00010010);
        }
    }
    setup = false;
    printf("Root setup passed %u read faults, %u guard faults, %u drops, 8 PME events, 5 masks and 93 changed words.\n",
           nr, ng, nw);
}

static void exercise_control(bool command)
{
    unsigned int index = command ? 4/4 : 0x8c/4;
    unsigned int bit = command ? 10 : 4;
    u32 changed = command ? 0x00100400 : 0x00010010;
    start_control(command);
    assert(!run_control() && half_reads == 6 && writes == 2 && !errors);
    check_idle();
    unsigned int nr = reads, ng = guards;
    for (unsigned int i = 1; i <= nr; i++) {
        start_control(command);
        bad_read = i;
        assert(run_control() < 0 && writes != 1 && writes <= 2);
        check_idle();
    }
    for (unsigned int i = 1; i <= ng; i++) {
        start_control(command);
        bad_guard = i;
        assert(run_control() < 0 && writes != 1 && writes <= 2);
        check_idle();
    }
    start_control(command);
    drop = 1;
    assert(run_control() == -EIO && writes == 1 && errors == 1);
    check_idle();
    start_control(command);
    drop = 2;
    assert(run_control() == -EAGAIN && writes == 3 && !errors);
    check_idle();
    unsigned int first = restore_reads, last = retry_reads;
    unsigned int gfirst = restore_guards, glast = retry_guards;
    assert(last > first && glast > gfirst);
    /* A false sample of the first restore must never be enough to
     * confirm a change. Corrupt each guard for the retry separately.
     */
    for (unsigned int i = first + 1; i <= last; i++) {
        start_control(command);
        drop = 2;
        bad_read = i;
        int ret = run_control();
        assert(ret < 0);
        if (writes == 3) {
            assert(ret == -EAGAIN && i <= first + 2);
            check_idle();
        } else {
            assert(writes == 2 && errors == 1 && bridge[index] == changed);
        }
    }
    for (unsigned int i = gfirst + 1; i <= glast; i++) {
        start_control(command);
        drop = 2;
        bad_guard = i;
        assert(run_control() == -EIO && writes == 2 && errors == 1);
    }
    start_control(command);
    stuck = true;
    assert(run_control() == -EIO && writes == 3 && errors == 1 && bridge[index] == changed);
    for (unsigned int i = 0; i < 32; i++) {
        for (unsigned int j = 0; j < 2; j++) {
            start_control(command);
            bridge[j ? index : (command ? 0x0c : 0x70)/4] ^= BIT(i);
            int ret = run_control();
            assert((command ? ret < 0 : ret == -EBUSY) && !writes);
        }
        for (unsigned int n = 1; n <= 2; n++) {
            start_control(command);
            drop = n;
            foreign = changed ^ BIT(i);
            int ret = run_control();
            assert((n == 2 && i == bit ? !ret : ret < 0));
            assert(writes == n && bridge[index] == foreign);
        }
    }
    for (unsigned int i = 0; i < 3; i++) {
        start_control(command);
        drop = 2;
        interference = i * 0x200 + 4;
        assert(run_control() == -EIO && writes == 2 && errors == 1);
    }
    for (unsigned int i = 0; i < 4; i++) {
        start_control(command);
        if (i == 0) regs.clkreq = atu;
        if (i == 1) regs.cfg = atu;
        if (i == 2) regs.layout_test = true;
        if (i == 3) regs.retained = BIT(10);
        assert(run_control() == -EBUSY && !writes);
    }
    printf("Bridge %s passed %u read faults, %u guard faults, %u retry faults and 128 changed words.\n",
           command ? "INTx" : "RRS", nr, ng, last - first + glast - gfirst);
}

int main(void)
{
    exercise(false);
    exercise(true);
    for (unsigned int i = 1; i <= 5; i++) {
        reset();
        delay = i;
        assert(shiba_atu_stage(&regs, true) == (i == 5 ? -ETIMEDOUT : 0));
        assert(!delay && enables == 1 && clears == 1 && !errors);
        assert(!memcmp(atu, saved, sizeof(atu)));
    }
    for (unsigned int i = 0; i <= 3; i++) {
        reset();
        stuck = true;
        stale_zero = i;
        assert(shiba_atu_stage(&regs, true) < 0 && errors == 1);
        assert(enables == 1 && clears == 2 && writes == 6 && atu[0x204/4] == BIT(31));
        assert(atu[0x208/4] == 0x60000000 && atu[0x210/4] == 0x605fffff);
        assert(atu[0x214/4] == 0x60000000 && !stale_zero);
    }
    /* Preserve an unknown control word. If the address changed underneath
     * the driver, stop translation and leave the foreign word untouched.
     */
    for (unsigned int i = 0; i < 2; i++) {
        reset();
        foreign = i ? 0x214 : 0x204;
        assert(shiba_atu_stage(&regs, true) < 0 && errors == 1);
        assert(atu[foreign/4] == 0x80000001 && writes == (i ? 6 : 4));
        assert(i ? !atu[0x204/4] : !clears);
    }
    puts("ATU timeout, stuck enable, stale reads and foreign words passed.");
    exercise_memory();
    exercise_size();
    exercise_serr();
    exercise_control(false);
    exercise_control(true);
    exercise_setup();
}

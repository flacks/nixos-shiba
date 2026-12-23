# SPDX-License-Identifier: GPL-2.0-only
"""Compile the stock observer callbacks with a mocked register window."""
from pathlib import Path
import subprocess
import tempfile

import pmu_trace
import reset_trace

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
#ifdef SHIBA_PHY_GATE_READBACK
static u32 gate = 4, gate_reads;
#endif
#ifndef SHIBA_ELBI_TRACE
static u32 readl(void *p);
#endif
"""
cases = r"""
static u32 readl(void *p)
{
#ifdef SHIBA_PHY_GATE_READBACK
    if (p == phy + 0x32c) {
        assert(shiba_lock && shiba_base[PHY] == phy && shiba_count < ARRAY_SIZE(shiba_events));
        gate_reads++;
        return gate;
    }
#endif
    assert(p == soc + 0x4000 || p == soc + 0x4004);
    assert((reads % 2 == 0) == (p == soc + 0x4000));
    reads++;
    return p == soc + 0x4000 ? level : source;
}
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
    shiba_write(NULL, 0, 0, 3, 16, phy + 0x32c);
    shiba_write(&port, 0, 0, 3, 32, phy + 0x328);
#ifndef SHIBA_PHY_GATE_READBACK
    shiba_write(NULL, 0, 0, 3, 32, phy + 0x32c);
#endif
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
#ifdef SHIBA_PHY_GATE_READBACK
    assert(shiba_events[3].op == 'A' && shiba_events[3].gate == 4 && gate_reads == 1);
#else
    assert(shiba_events[3].op == 'W' && shiba_events[3].offset == 0x32c);
#endif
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
#ifdef SHIBA_PHY_GATE_READBACK
    for (unsigned i = 0; i < 2; i++) {
        u32 value = i ? 0 : 3;
        unsigned idx = shiba_count;
        shiba_write(NULL, 0, 0, value, 32, phy + 0x32c);
        assert(shiba_events[idx].op == 'B' && shiba_events[idx].gate == gate);
        gate = value;
        shiba_write(&port, 0, 0, value, 32, phy + 0x32c);
        assert(shiba_events[idx+1].op == 'A' && shiba_events[idx+1].gate == value);
        assert(shiba_events[idx].value == value && shiba_events[idx+1].value == value);
        assert(shiba_events[idx].offset == 0x32c && !shiba_events[idx+1].source);
    }
    shiba_unmap(phy);
    shiba_record(PHY, phy, 'B', 0x32c, 3);
    shiba_write(&port, 0, 0, 0, 32, phy + 0x32c);
    assert(shiba_count == 15 && gate_reads == 5);
    shiba_map(&port, &p, phy);
#endif
    for (int i = 0; i < 150; i++)
        shiba_write(&port, 0, 0, 0, 32, phy + 0x32c);
    assert(shiba_full && shiba_count == 128 && reads == 8 && !shiba_lock);
#ifdef SHIBA_PHY_GATE_READBACK
    assert(gate_reads == 118);
#endif
}
"""
worker = r"""
#include <stdio.h>
#undef pr_notice
#define pr_notice printf
#define __init
#define late_initcall(fn)
#define HZ 100
struct work_struct { int unused; };
#define DECLARE_DELAYED_WORK(name, callback) struct work_struct name
static int subscriptions, pending, fail_read;
#define register_trace_rwmmio_post_write(fn, cookie) (++subscriptions, 0)
#define register_trace_rwmmio_post_read(fn, cookie) (fail_read ? -1 : (++subscriptions, 0))
#define unregister_trace_rwmmio_post_write(fn, cookie) (--subscriptions)
#define unregister_trace_rwmmio_post_read(fn, cookie) (--subscriptions)
#define schedule_delayed_work(work, delay) do { \
    assert(subscriptions == 2 && !pending && delay == HZ); pending++; \
} while (0)
"""
pmu_model = r"""
#include <errno.h>
struct device_node { int refs; };
static struct device_node port_node, pmu_node;
static unsigned fault, mapped, syncs;
static u32 status;
static bool of_machine_is_compatible(const char *s)
{
    assert(!strcmp(s, "google,ZUMA SHIBA"));
    return fault != 1;
}
static struct device_node *of_find_node_by_path(const char *s)
{
    assert(!strcmp(s, "/pcie@13120000"));
    if (fault == 2) return NULL;
    port_node.refs++;
    return &port_node;
}
static struct device_node *of_parse_phandle(struct device_node *p, const char *s, int i)
{
    assert(p == &port_node && !i && !strcmp(s, "samsung,syscon-phandle"));
    if (fault == 3) return NULL;
    pmu_node.refs++;
    return &pmu_node;
}
static bool of_device_is_compatible(struct device_node *p, const char *s)
{
    assert(p == &pmu_node && !strcmp(s, "samsung,gs101-pmu"));
    return fault != 4;
}
static void of_node_put(struct device_node *p)
{
    if (p) assert(--p->refs == 0);
}
static int of_property_read_u32(struct device_node *p, const char *s, u32 *v)
{
    assert(p == &port_node && !strcmp(s, "pmu-offset"));
    *v = fault == 5 ? 0x3ecc : 0x3ec8;
    return fault == 6;
}
static int of_address_to_resource(struct device_node *p, int i, struct resource *r)
{
    assert(p == &pmu_node && !i);
    *r = (struct resource){fault == 7 ? 0 : 0x15460000, fault == 8 ? 4 : 0x10000};
    return fault == 9;
}
static void *ioremap(u32 address, unsigned size)
{
    assert(!mapped && address == 0x15463ec8 && size == 4);
    if (fault == 10) return NULL;
    mapped++;
    return &status;
}
static u32 readl(void *p)
{
    assert(mapped && p == &status && shiba_lock);
    reads++;
    return status;
}
static void tracepoint_synchronize_unregister(void)
{
    assert(!subscriptions && mapped && !syncs);
    syncs++;
}
static void iounmap(void *p)
{
    assert(syncs && p == &status && mapped);
    mapped = syncs = 0;
}
"""
pmu_cases = r"""
int main(void)
{
    for (fault = 1; fault <= 10; fault++) {
        assert(shiba_clock_init() && !mapped && !shiba_pmu && !pending && !subscriptions);
        assert(!port_node.refs && !pmu_node.refs && !reads);
    }
    fault = 0;
    fail_read = 1;
    assert(shiba_clock_init() && !mapped && !shiba_pmu && !pending && !subscriptions);
    fail_read = 0;
    assert(!shiba_clock_init() && mapped && subscriptions == 2 && pending);
    struct resource s = {0x13130000, sizeof(soc)}, p = {0x13160000, sizeof(phy)};
    struct resource d = {0x13150000, sizeof(dbg)};
    struct device port = {"13120000.pcie"}, other = {"12100000.pcie"};
    shiba_map(&other, &d, dbg);
    shiba_read(NULL, 0, 0, 0, 32, dbg + 0xc700);
    shiba_map(&port, &d, dbg);
    shiba_map(&port, &s, soc);
    shiba_map(&port, &p, phy);
    shiba_write(NULL, 0, 0, 0, 32, soc + 0x4000);
    shiba_write(&port, 0, 0, 0, 32, dbg + 0xc704);
    shiba_read(NULL, 0, 0, 0, 16, dbg + 0xc700);
    shiba_write(&port, 0, 0, 0x5a, 32, phy + 0x204);
    assert(!shiba_count && !reads);
    status = 0x401;
    level = 0x15;
    shiba_read(NULL, 0, 0, level, 32, soc + 0x4000);
    shiba_write(&port, 0, 0, 0x14, 32, soc + 0x4000);
    shiba_read(NULL, 0, 0, 0x5a, 32, phy + 0x204);
    status = 0x4c1;
    shiba_write(&port, 0, 0, 0x5a, 32, phy + 0xc);
    shiba_read(NULL, 0, 0, 0x10141, 32, dbg + 0xc700);
    shiba_write(&port, 0, 0, 0x10140, 32, dbg + 0xc700);
    assert(shiba_count == 6 && reads == 6);
    for (unsigned i = 0; i < 6; i++) {
        struct shiba_event e = shiba_events[i];
        assert(e.op == (i % 2 ? 'W' : 'R') && !e.source);
        assert(e.pmu == (i < 3 ? 0x401U : 0x4c1U));
        if (i == 2 || i == 3) assert(!e.value);
    }
    for (unsigned i = 0; i < 1000; i++)
        shiba_read(NULL, 0, 0, 0x104, 32, dbg + 0xc734);
    assert(shiba_count == 7 && reads == 7 && shiba_events[6].value == 4);
    shiba_unmap(dbg);
    shiba_read(NULL, 0, 0, 0, 32, dbg + 0xc700);
    assert(shiba_count == 7 && reads == 7);
    for (unsigned i = 0; i < 200; i++)
        shiba_read(NULL, 0, 0, source, 32, soc + 0x4004);
    assert(shiba_count == 128 && reads == 128 && shiba_full && !shiba_lock);
    for (unsigned i = 0; i < 4; i++) {
        assert(pending && mapped);
        pending = 0;
        shiba_report(&shiba_work);
    }
    assert(!mapped && !shiba_pmu && !subscriptions && !pending && !port_node.refs && !pmu_node.refs);
}
"""
passive = r"""
int main(void)
{
    fail_read = 1;
    assert(shiba_clock_init() && !subscriptions && !pending);
    fail_read = 0;
    assert(!shiba_clock_init() && subscriptions == 2 && pending);
    static unsigned char controller[0x2000], pcs[0x5000];
    struct resource e = {0x13120000, sizeof(controller)}, c = {0x13140000, sizeof(pcs)};
    struct resource s = {0x13130000, sizeof(soc)}, p = {0x13160000, sizeof(phy)};
    struct resource d = {0x13150000, sizeof(dbg)};
    struct device port = {"13120000.pcie"}, other = {"12100000.pcie"};
    shiba_map(&other, &e, controller);
    shiba_map(&other, &c, pcs);
    e.len--; c.len--;
    shiba_map(&port, &e, controller);
    shiba_map(&port, &c, pcs);
    assert(!shiba_base[ELBI] && !shiba_base[PCS]);
    e.len++; c.len++;
    shiba_map(&port, &e, controller);
    shiba_map(&port, &c, pcs);
    shiba_map(&port, &s, soc);
    shiba_map(&port, &d, dbg);
    shiba_map(&port, &p, phy);
    shiba_write(NULL, 0, 0, 1, 32, controller + 0x1404);
    shiba_write(&port, 0, 0, 1, 16, controller + 0x1404);
    shiba_write(&port, 0, 0, 1, 32, soc + 0x1404);
    shiba_write(&port, 0, 0, 1, 32, phy + 0x113);
    shiba_write(&port, 0, 0, 1, 32, pcs + 0x113);
    shiba_write(&port, 0, 0, 1, 32, dbg + 0x1404);
    shiba_read(NULL, 0, 0, 1, 32, phy + 0x1408);
    shiba_read(NULL, 0, 0, 1, 32, pcs + 0x1408);
    assert(!shiba_count);
    const unsigned allowed[] = {0x54, 0x80, 0x3a0, 0x3a4, 0x3d8, 0x1078, 0x1400, 0x1404, 0x1408};
    for (unsigned off = 0, j = 0; off < sizeof(controller); off += 4) {
        unsigned n = shiba_count;
        shiba_write(&port, 0, 0, 0x1234, 32, controller + off);
        shiba_read(NULL, 0, 0, 0x4321, 32, controller + off);
        if (j < ARRAY_SIZE(allowed) && off == allowed[j]) {
            assert(shiba_count == n + 2);
            assert(shiba_events[n].op == 'W' && shiba_events[n].offset == off);
            assert(shiba_events[n+1].op == 'R' && shiba_events[n+1].offset == off);
            assert(shiba_events[n].value == 0x1234 && shiba_events[n+1].value == 0x4321);
            j++;
        } else assert(shiba_count == n);
    }
    assert(shiba_count == 2 * ARRAY_SIZE(allowed));
    unsigned n = shiba_count;
    shiba_write(&port, 0, 0, source, 32, soc + 0x4004);
    shiba_write(&port, 0, 0, level, 32, soc + 0x4000);
    shiba_write(&port, 0, 0, 0x421, 32, dbg + 0xc800);
    shiba_write(&port, 0, 0, 0x10141, 32, dbg + 0xc700);
    shiba_write(&port, 0, 0, 3, 32, phy + 0x32c);
    shiba_write(&port, 0, 0, 0xabcd, 32, phy + 0x1408);
    shiba_write(&port, 0, 0, 0xabcd, 32, phy + 0x1408);
    shiba_write(&port, 0, 0, 0xabcd, 32, pcs + 0x110);
    for (int i = 0; i < 10000; i++)
        shiba_read(NULL, 0, 0, 0x13, 32, phy + 0xa80);
    assert(shiba_count == n + 9 && !reads);
    for (unsigned i = n; i < n+5; i++) assert(shiba_events[i].op == 'W');
    assert(shiba_events[n+4].value == 3 && shiba_events[n+4].offset == 0x32c);
    for (unsigned i = n+5; i < n+8; i++) {
        assert(shiba_events[i].op == (i == n+7 ? 'C' : 'P'));
        assert(shiba_events[i].offset == (i == n+7 ? 0x110 : 0x1408));
        assert(!shiba_events[i].value);
    }
    assert(shiba_events[n+8].op == 'R' && shiba_events[n+8].value == 1);
    for (unsigned i = 0; i < shiba_count; i++)
        assert(!shiba_events[i].level && !shiba_events[i].source);
    shiba_unmap(controller); shiba_unmap(pcs);
    shiba_write(&port, 0, 0, 1, 32, controller + 0x1404);
    shiba_record(ELBI, controller, 'W', 0x1404, 1);
    shiba_write(&port, 0, 0, 1, 32, pcs + 0x110);
    assert(shiba_count == n + 9);
    for (unsigned i = 0; i < 520; i++) shiba_write(&port, 0, 0, 1, 32, phy);
    assert(shiba_full && shiba_count == 512 && !shiba_lock);
    for (int i = 0; i < 16; i++) {
        assert(pending && subscriptions == 2);
        pending = 0;
        shiba_report(&shiba_work);
        printf("batch\n");
    }
    assert(!subscriptions && !pending);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "clock"
    for flags in ([], ["-DSHIBA_PHY_GATE_READBACK"]):
        subprocess.run(["cc", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror",
                        *flags, "-O2", "-x", "c", "-", "-o", exe],
                       input=model + callbacks + cases, text=True, check=True)
        subprocess.run([exe], check=True)
    report = code[code.index("static void shiba_report"):]
    subprocess.run(["cc", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror",
                    "-DSHIBA_PMU_TRACE", "-O2", "-x", "c", "-", "-o", exe],
                   input=model + callbacks + worker + pmu_model + report + pmu_cases,
                   text=True, check=True)
    power = subprocess.check_output([exe], text=True).splitlines()
    assert power[:2] == ["shiba-clk armed", "shiba-clk pmu 3ec8"]
    assert power[6:8] == ["shiba-clk 004 R c700 00010141 000004c1 00000000",
                           "shiba-clk 005 W c700 00010140 000004c1 00000000"]
    assert power[-1] == "shiba-clk stopped count=128"
    print("PMU observer passed DT, lifetime, PMU-only reads and bounded reporting.")
    subprocess.run(["cc", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror",
                    "-DSHIBA_ELBI_TRACE", "-O2", "-x", "c", "-", "-o", exe],
                   input=model + callbacks + worker + report + passive, text=True, check=True)
    lines = subprocess.check_output([exe], text=True).splitlines()
    assert lines[:2] == ["shiba-clk armed", "shiba-clk passive ELBI"]
    assert lines[-2:] == ["shiba-clk stopped count=512", "batch"]
    batches = [i for i, line in enumerate(lines) if line == "batch"]
    assert batches == [34 + 33 * i for i in range(15)] + [530]
    events = [line.split() for line in lines[2:-2] if line != "batch"]
    assert len(events) == 512
    for i, fields in enumerate(events):
        assert fields[:2] == ["shiba-clk", f"{i:03d}"]
        assert len(fields) == (4 if fields[2] in ("P", "C") else 7)
print("Clock and passive reset observers passed mapping, filtering, detach and capture limits.")


def check_trace():
    def cycle(source, cdr):
        phases = [reset_trace.START, source, reset_trace.RESET, reset_trace.PROGRAM,
                  reset_trace.RELEASE, reset_trace.SHUTDOWN]
        return [word.rstrip("?") for phase in phases for word in phase.split()
                if word != "Rc734=0?" and (cdr or word != "R15c0=0?")]

    first = cycle("W4004=3 W4004=33", False)
    repeat = cycle("W4004=33 W4004=33", False)
    extra_poll = cycle("W4004=33 W4004=33", True)
    events = (reset_trace.POWER_DOWN.split() + first + repeat + extra_poll + repeat)[:512]
    assert len(first) == 142 and len(extra_poll) == 143
    assert sum(word.startswith("P") for word in reset_trace.PROGRAM.split()) == 73
    assert sum(word.startswith("C") for word in reset_trace.PROGRAM.split()) == 10
    rows = ["armed", "passive ELBI"] + [f"mapped {n}" for n in (3, 0, 1, 2, 4)]
    for i, event in enumerate(events):
        op, _, value = event.partition("=")
        tail = f" {int(value, 16):08x} 00000000 00000000" if value else ""
        rows.append(f"{i:03d} {op[0]} {op[1:]}{tail}")
    rows.append("stopped count=512")

    def report(records):
        serial = [b"unrelated message\n"] + [f"[   1.2] shiba-clk {r}\r\n".encode() for r in records]
        return reset_trace.compare(reset_trace.read_events(serial))

    assert report(rows) == ([(11, 152), (153, 294), (295, 437)], 438)
    for i, bad in [(1, "gate readback"), (2, "mapped 4"), (7, rows[8]),
                   (7 + 32, "032 W 1408 00000001 00000000 00000000"),
                   (7 + 65, "065 P 0518"), (7 + 112, "112 P 0190"),
                   (7 + 121, "121 C 0110 00000000"), (7 + 126, "126 R 0a80 00000000 00000000 00000000"),
                   (7 + 139, "139 R 03a4 0000000d 00000000 00000000"),
                   (-2, "511 P ffff"), (-1, "stopped count=511")]:
        changed = rows.copy()
        changed[i] = bad
        try:
            report(changed)
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid record {i}")


check_trace()
print("Passive trace checker passed three cycles, a partial tail and 11 rejected mutations.")


def check_pmu():
    words = pmu_trace.PROBE.split()
    for n in range(5):
        source = "R4004=33 W4004=33 R4004=33 W4004=33" if n else "R4004=7 W4004=3 R4004=3 W4004=33"
        for phase in (pmu_trace.START, source, pmu_trace.LOCK, pmu_trace.DOWN):
            words.extend(word.rstrip("?") for word in phase.split() if n % 2 or not word.endswith("?"))
    rows = ["armed", "pmu 3ec8", "mapped 2", "mapped 0", "mapped 1"]
    for number, word in enumerate(words[:128]):
        address, value = word.split("=")
        rows.append(f"{number:03d} {address[0]} {address[1:]} {int(value, 16):08x} {number:08x} 00000000")
    rows.append("stopped count=128")

    def decode(lines):
        return pmu_trace.read_events(b"prefix shiba-clk " + line.encode() + b"\r\n" for line in lines)

    events = decode(rows)
    cycles, end = pmu_trace.compare(events)
    assert len(cycles) >= 3 and cycles[-1][1] == end < 128
    assert [status for _, _, status in events] == list(range(128))
    assert list(pmu_trace.status_changes(events[:4])) == [
        (0, "R0204", 0), (1, "W000c", 1), (2, "Rc700", 2), (3, "Wc700", 3)]
    # Equal PMU samples can span several different driver operations.
    samples = [1, 0xc1, 0xc1, 0xc1, 0xc1, 0xc1, 0xc1, 0xc1, 1]
    probe = [(op, value, pmu) for (op, value, _), pmu in zip(events, samples)]
    assert list(pmu_trace.status_changes(probe)) == [
        (0, "R0204", 1), (1, "W000c", 0xc1), (8, "W032c", 1)]
    for start, stop in cycles:
        assert events[start][:2] == ("W4000", 0x15)
        assert events[stop - 2][:2] == ("Rc700", 0x10141)
        assert events[stop - 1][:2] == ("Wc700", 0x10140)
    for i, bad in [(1, "passive ELBI"), (3, "mapped 1"), (5, rows[5].replace("000 R", "001 R")),
                   (6, rows[6].replace("00000001", "ffffffff")),
                   (7, rows[7][:-1] + "1"), (10, rows[10].replace("R c700", "W c700")),
                   (end + 4, rows[end + 4].replace("00010140", "00010141")),
                   (-2, rows[-2].replace(rows[-2][6:10], "ffff")), (-1, "stopped count=127")]:
        changed = rows.copy()
        changed[i] = bad
        try:
            pmu_trace.compare(decode(changed))
        except ValueError:
            continue
        raise AssertionError(f"Accepted invalid record {i}")


check_pmu()
print("PMU capture checker passed variable polls, trailing events and nine rejected mutations.")

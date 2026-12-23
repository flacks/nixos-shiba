# SPDX-License-Identifier: GPL-2.0-only
"""Run the pin and PCIe observer against fake managed mappings."""
from pathlib import Path
import subprocess
import tempfile

from power_trace import Event, analyze, read_events

here = Path(__file__).parent
code = (here / "power-observer.c").read_text()
model = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
#define __iomem
#define DEFINE_RAW_SPINLOCK(name) int name
#define raw_spin_lock_irqsave(lock, flags) do { assert(!*(lock)); *(lock) = 1; flags = 1; } while (0)
#define raw_spin_unlock_irqrestore(lock, flags) do { assert(*(lock) && flags); *(lock) = 0; } while (0)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define pr_notice(...) ((void)0)
#define IS_ERR_OR_NULL(ptr) (!(ptr))
#define dev_name(d) ((d)->name)
#define resource_size(res) ((res)->len)
typedef unsigned long long u64;
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
struct device { const char *name; };
struct resource { u32 start, len; };
static u64 stamp;
static u64 ktime_get_mono_fast_ns(void) { return ++stamp; }
#include <stdio.h>
#undef pr_notice
#define pr_notice printf
#define __init
#define late_initcall(fn)
#define HZ 100
#define min(x,y) ((x) < (y) ? (x) : (y))
struct work_struct { int unused; };
#define DECLARE_DELAYED_WORK(name, callback) struct work_struct name
static int subscriptions, pending, fail, syncs;
#define register_trace_rwmmio_post_write(fn, cookie) (fail == 1 ? -1 : (++subscriptions, 0))
#define register_trace_rwmmio_post_read(fn, cookie) (fail == 2 ? -1 : (++subscriptions, 0))
#define unregister_trace_rwmmio_post_write(fn, cookie) (--subscriptions)
#define unregister_trace_rwmmio_post_read(fn, cookie) (--subscriptions)
#define tracepoint_synchronize_unregister() do { assert(!subscriptions); syncs++; } while (0)
#define schedule_delayed_work(work, delay) do { \
    assert(subscriptions == 2 && !pending && delay == HZ); pending++; \
} while (0)
"""
cases = r"""
int main(int argc, char **argv)
{
    for (fail = 1; fail <= 2; fail++)
        assert(shiba_power_init() && !subscriptions && !pending);
    fail = 0;
    assert(!shiba_power_init() && subscriptions == 2 && pending);
    struct device port = {"13120000.pcie"}, gpio = {"13040000.pinctrl"};
    struct resource pin = {0x13040000, 0x1000}, app = {0x13120000, 0x2000};
    struct resource phy = {0x13160000, 0x3000}, soc = {0x13130000, 0x5000};
    static u8 pins[0x1000], elbi[0x2000], lane[0x3000], level[0x5000];
    shiba_map(&port, &pin, pins);
    shiba_map(&gpio, &app, elbi);
    pin.len--;
    shiba_map(&gpio, &pin, pins);
    shiba_write(NULL, 0, 0, 0, 32, pins + 4);
    shiba_write(NULL, 0, 0, 1, 32, elbi + 0x54);
    assert(!stamp);
    pin.len++;
    shiba_map(&gpio, &pin, pins);
    shiba_map(&port, &app, elbi);
    shiba_map(&port, &phy, lane);
    shiba_map(&port, &soc, level);
    shiba_write(NULL, 0, 0, 1, 8, pins + 4);
    shiba_read(NULL, 0, 0, 1, 16, pins + 4);
    shiba_write(NULL, 0, 0, 0, 32, pins + 0x20);
    shiba_write(NULL, 0, 0, 3, 32, elbi + 0x32c);
    shiba_read(NULL, 0, 0, 3, 32, lane + 0x32c);
    shiba_write(NULL, 0, 0, 0, 32, lane + 0xc);
    assert(!stamp);
    shiba_write(NULL, 0, 0, ~0U, 32, pins);
    shiba_read(NULL, 0, 0, ~0U, 32, pins + 4);
    shiba_read(NULL, 0, 0, 0x33, 32, pins + 4);
    shiba_write(NULL, 0, 0, 0x1c, 32, pins + 4);
    shiba_write(NULL, 0, 0, 0x15, 32, level + 0x4000);
    shiba_write(NULL, 0, 0, 3, 32, lane + 0x32c);
    shiba_write(NULL, 0, 0, 1, 32, elbi + 0x1078);
    shiba_write(NULL, 0, 0, 0x11, 32, pins + 4);
    shiba_write(NULL, 0, 0, 1, 32, elbi + 0x54);
    shiba_write(NULL, 0, 0, 0xa, 32, lane + 0xc);
    assert(shiba_count == 9 && stamp == 9);
    for (unsigned i = 0; i < shiba_count; i++) {
        assert(shiba_events[i].ns == i + 1);
        assert(shiba_events[i].op == "WRWWWWWWW"[i]);
        assert(shiba_events[i].win == "GGGSPEGEP"[i]);
        assert((shiba_events[i].value == (u32[]){0xff00ff, 0x33, 0x10, 0x15, 3, 1, 0x11, 1, 10}[i]));
    }
    shiba_unmap(pins);
    shiba_write(NULL, 0, 0, 0x11, 32, pins + 4);
    assert(stamp == 9);
    if (argc == 1) {
        for (unsigned i = 0; i < 1000; i++) shiba_write(NULL, 0, 0, i, 32, elbi + 0x54);
        assert(shiba_count == ARRAY_SIZE(shiba_events) && stamp == shiba_count);
    }
    for (int i = 0; i < (argc == 1 ? 12 : 90); i++) {
        assert(pending == 1);
        pending = 0;
        shiba_report(&shiba_work);
    }
    assert(syncs == 1 && !subscriptions && !pending);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "power"
    body = code[code.index("enum shiba_window"):]
    subprocess.run(["cc", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Werror", "-O2",
                    "-x", "c", "-", "-o", exe],
                   input=model + body + cases, text=True, check=True)
    for args, size in (([], 384), (["timeout"], 9)):
        lines = subprocess.check_output([exe, *args], text=True).splitlines()
        assert lines[:5] == ["shiba-power armed", *(f"shiba-power mapped {w}" for w in "GEPS")]
        assert len(lines) == size + 6
        assert lines[5] == "shiba-power 000 1 GW 0000 00ff00ff"
        assert lines[6] == "shiba-power 001 2 GR 0004 00000033"
        assert lines[-1] == f"shiba-power stopped sent={size} count={size}"
print("Passive power observer passed mapping, pin masks, access order, width, unmap and capacity checks.")

# Parse the timeout path from the actual reporter, with unrelated serial noise.
trace = [b"other message\n", *(b"prefix " + line.encode() + b"\r\n" for line in lines)]
# The model uses all ones to exercise the pin masks, including the alternate mux.
assert read_events(trace)[1] == Event(2, "GR0004", 0x33)
invalid = [
    trace[:-1], trace[2:], trace[:3] + trace[4:], trace + trace[-1:],
    trace[:3] + trace[2:], trace[:8] + trace[9:], trace[:9] + trace[8:],
]
for old, new in ((b"GR 0004 00000033", b"GR 0004 00000037"),
                 (b"00ff00ff", b"00ff01ff"), (b"001 2", b"001 0"),
                 (b"002 3", b"002 1"), (b"SW 4000", b"SR 4000"),
                 (b"EW 0054", b"EW 0058"), (b"count=9", b"count=10")):
    altered = [line.replace(old, new) for line in trace]
    assert altered != trace
    invalid.append(altered)
for changed in invalid:
    try:
        read_events(changed)
    except ValueError:
        continue
    raise AssertionError("Invalid trace accepted")
print(f"Power trace reader accepted the host report and rejected {len(invalid)} mutations.")

# Independent startup and shutdown fixture. DAT bit 1 belongs to CLKREQ.
initial = "GW0004=2 GW0000=10000 GW0004=2 GW0000=10001 PW000c=a"
start = ("SW4000=15 PW032c=3 EW03a4=f EW03a4=d EW03a4=f PW032c=0 "
         "EW1078=1 PW032c=0 GR0004=10 GW0004=11 EW1078=1 EW0054=1")
down = "GR0004=11 GW0004=10 SW4000=14 EW0054=0 EW03a4=d EW03a4=f PW000c=a"
restore = "GR0000=10021 GR0004=10 GW0000=10021 GW0004=10 GW0008=100031 GW000c=33 PW000c=a"
sequence = " ".join([initial, "GW0004=12 GW0000=10021", start, down,
                     "GW0004=0 GR0004=2 GW0004=12", start, down, restore, start])


def simulate(words):
    events = [Event(n * 1000, op, int(v, 16)) for n, pair in enumerate(words.split(), 1)
              for op, v in [pair.split("=")]]
    return analyze(events)


low, reset, on, mux, off, again, starts, stops, extras = simulate(sequence)
assert (low, reset, on, mux, off, again) == (2000, 4000, 6000, 7000, 27000, 29000)
assert len(starts) == 3 and len(stops) == 2 and extras == [54]
assert starts[0][8] - on == 11000 and starts[0][-1] - starts[0][8] == 2000
assert simulate(sequence.replace(restore, ""))[-1] == []
for old, new in (("GW0000=10000", "GW0000=10001"), ("GW0000=10021", "GW0000=10001"),
                 ("GW0004=12", "GW0004=13"), ("GW0004=0 ", ""), ("GW0004=10 ", ""),
                 ("GR0004=10 GW0004=11", "GR0004=12 GW0004=11"),
                 ("GR0004=10 GW0004=11", "GR0004=10 GW0004=1"),
                 ("EW0054=1", "EW0054=0"), ("PW032c=3", "PW032c=0"),
                 ("GR0000=10021", "GR0000=10001"), ("GW000c=33", "GW000c=3"),
                 (restore, "PW000c=a"), (restore, restore + " GW0004=0")):
    try:
        simulate(sequence.replace(old, new, 1))
    except ValueError:
        continue
    raise AssertionError(f"Accepted change to {old}")
print("Power sequence checker passed full power-off, retained enable and pin restoration cases.")

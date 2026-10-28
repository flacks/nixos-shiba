"""Exercise the actual worker with mock MMIO/time/IRQ deferral; no hardware access.
Usage: python3 worker-deadline-regression.py SOURCE [--expect-late-write]
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

raw=Path(sys.argv[1]).read_bytes()
source='\n'.join(line for line in raw.decode().splitlines() if not line.startswith('#include'))
source=source[:source.index('static int __init shiba_boot_wdt_handoff_init')]
if '--feature-stub' in sys.argv and 'u64 shiba_boot_wdt_deadline_ns(void)' not in source:
    source='static bool shiba_wdt_feed_confirmed;\nu64 shiba_boot_wdt_deadline_ns(void) { return 0; }\n'+source
expect_late='--expect-late-write' in sys.argv[2:]
duration = next((int(a.split('=', 1)[1]) for a in sys.argv[2:] if a.startswith('--duration-seconds=')), 60)
assert 60 <= duration <= 600
prefix=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
typedef uint32_t u32;
typedef uint64_t u64;
u64 shiba_boot_wdt_deadline_ns(void);
#define NSEC_PER_MSEC 1000000ULL
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p,v) (*(p)=(v))
#define READ_ONCE(x) (x)
#define __iomem
struct work_struct { int unused; };
struct delayed_work { struct work_struct work; };
#define DECLARE_DELAYED_WORK(name,fn) struct delayed_work name
#define min_t(type,a,b) ((type)(a)<(type)(b)?(type)(a):(type)(b))
#define pr_warn(...) do {assert(!irq_disabled);assert(!shiba_boot_wdt_deadline_ns());} while(0)
#define pr_info(...) assert(!irq_disabled)
#define msecs_to_jiffies(x) (x)
static u32 registers[5];
static u64 mock_now, written_at, second_clock_time;
static unsigned int clock_calls, pause_ms, pending_pause, writes, unmaps, releases, scheduled;
static bool drop_write, irq_disabled;
#define local_irq_save(flags) do { flags=irq_disabled; irq_disabled=true; } while(0)
#define local_irq_restore(flags) do { assert(irq_disabled); irq_disabled=flags; \
    if (!irq_disabled) { mock_now+=pending_pause; pending_pause=0; } } while(0)
static u64 ktime_get_boottime(void) {
    if (++clock_calls==2 && second_clock_time) mock_now=second_clock_time;
    u64 observed=mock_now;
    /* A pause after the clock observation models ordinary IRQ-driven preemption. */
    if (clock_calls==2) {
        if (irq_disabled) pending_pause+=pause_ms;
        else mock_now+=pause_ms;
    }
    return observed;
}
static u64 ktime_to_ms(u64 t) { return t; }
static u32 readl(void *p) { return *(u32 *)p; }
static void writel(u32 value, void *p) {
    assert(p==&registers[2]); writes++; written_at=mock_now;
    if (!drop_write) *(u32 *)p=value;
}
static void iounmap(void *p) { assert(!irq_disabled && p==registers); unmaps++; }
static void release_mem_region(unsigned long addr, unsigned int size) {
    assert(!irq_disabled && addr==0x10060000 && size==0x100); releases++;
}
static bool schedule_delayed_work(struct delayed_work *w, unsigned int delay) {
    (void)w; assert(!irq_disabled); scheduled=delay; return true;
}
"""
prefix += '\n#define CONFIG_SHIBA_BOOT_WDT_HANDOFF_SECONDS ' + str(duration) + '\n'
suffix=r"""
static void reset(u64 now) {
    registers[0]=0x1af39; registers[1]=0xffaf; registers[2]=60000; registers[4]=0x8000;
    shiba_wdt_base=registers; shiba_wdt_deadline_ms=SHIBA_HANDOFF_MS;
    shiba_wdt_last_count=61000; shiba_wdt_feeds=0;shiba_wdt_feed_confirmed=false;
    mock_now=now; written_at=second_clock_time=0; clock_calls=pause_ms=pending_pause=0;
    writes=unmaps=releases=scheduled=0; drop_write=irq_disabled=false;
}
int main(void) {
    reset(1000); assert(!shiba_boot_wdt_deadline_ns());shiba_wdt_feed_work(NULL);
    assert(shiba_boot_wdt_deadline_ns()==SHIBA_HANDOFF_MS*NSEC_PER_MSEC);
    assert(writes==1 && scheduled==5000 && unmaps==0 && releases==0 && !irq_disabled);
    reset(SHIBA_HANDOFF_MS); shiba_wdt_feed_work(NULL);
    assert(writes==0 && scheduled==0 && unmaps==1 && releases==1 && !irq_disabled);assert(!shiba_boot_wdt_deadline_ns());
    reset(1000);shiba_wdt_feed_confirmed=true; registers[0]^=1; shiba_wdt_feed_work(NULL);
    assert(writes==0 && scheduled==0 && unmaps==1 && releases==1 && !irq_disabled);assert(!shiba_boot_wdt_deadline_ns());
    reset(1000);shiba_wdt_feed_confirmed=true; drop_write=true; shiba_wdt_feed_work(NULL);
    assert(writes==1 && scheduled==0 && unmaps==1 && releases==1 && !irq_disabled);assert(!shiba_boot_wdt_deadline_ns());
    reset(SHIBA_HANDOFF_MS-1); second_clock_time=SHIBA_HANDOFF_MS; shiba_wdt_feed_work(NULL);
    assert(writes==0 && scheduled==0 && unmaps==1 && releases==1 && !irq_disabled);assert(!shiba_boot_wdt_deadline_ns());
    reset(SHIBA_HANDOFF_MS-1); pause_ms=1000; shiba_wdt_feed_work(NULL);
    assert(writes==1 && scheduled==0 && unmaps==1 && releases==1 && !irq_disabled);assert(!shiba_boot_wdt_deadline_ns());
    assert((written_at>=shiba_wdt_deadline_ms)==EXPECT_LATE);
    printf("{\"worker_cases\":6,\"write_at_ms\":%llu,\"deadline_ms\":%llu,\"late_write\":%s}\n",
        (unsigned long long)written_at,(unsigned long long)shiba_wdt_deadline_ms,
        written_at>=shiba_wdt_deadline_ms ? "true" : "false");
}
"""
with tempfile.TemporaryDirectory(prefix='shiba-worker-regression-') as d:
    p=Path(d)
    (p/'worker.c').write_text(prefix+source+'\n#define EXPECT_LATE '+str(int(expect_late))+'\n'+suffix)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Wno-unused-parameter',str(p/'worker.c'),'-o',str(p/'worker')],check=True)
    result=json.loads(subprocess.check_output([str(p/'worker')],text=True))
result.update(source_sha256=hashlib.sha256(raw).hexdigest(),expect_late_write=expect_late,
              scope='Actual worker body with mock MMIO/time/ordinary IRQ preemption; not native kernel or hardware verification.')
print(json.dumps(result,indent=2))

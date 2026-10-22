"""Exercise the actual diagnostic C against mocked DT/resources/MMIO.
Usage: python3 tests/peric1-clock-snapshot.py /path/to/shiba-peric1-clock-snapshot.c
The register allowlist is independently extracted from pinned Google CAL source.
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

path = Path(sys.argv[1])
if not path.exists():
    raise SystemExit("Missing diagnostic implementation (expected initial RED)")
raw = path.read_bytes()
fixture = json.loads((Path(__file__).parent / 'fixtures/peric1-clock-registers.json').read_text())
source = '\n'.join(line for line in raw.decode().splitlines() if not line.startswith('#include'))
# No declaration for write APIs: adding any write makes compilation fail.
prefix = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef unsigned long long u64;
typedef unsigned long resource_size_t;
#define __init
#define BUILD_BUG_ON(x) _Static_assert(!(x), "array size")
#define __initconst
#define __iomem
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define IORESOURCE_MEM 0x200
#define device_initcall(fn)
struct device_node { int unused; };
struct resource { resource_size_t start, end, flags; };
static struct device_node node;
static struct resource reserved;
static unsigned char memory[2][0x8000];
static bool held[2], mapped[2];
static unsigned int reads[2][0x2000], sleeps, requests, maps, node_puts, logs;
static int fault;
static resource_size_t bases[] = { 0x26040000, 0x10c00000 };
static bool of_machine_is_compatible(const char *s) {
    assert(!strcmp(s,"google,ZUMA SHIBA")); return fault != 1;
}
static struct device_node *of_find_node_by_path(const char *s) {
    assert(!strcmp(s,"/clock-controller@26040000")); return fault==2 ? NULL : &node;
}
static bool of_device_is_available(struct device_node *n) { assert(n==&node); return fault!=3; }
static bool of_device_is_compatible(struct device_node *n, const char *s) {
    assert(n==&node && !strcmp(s,"samsung,zuma-clock")); return fault!=4;
}
static int of_address_to_resource(struct device_node *n, int i, struct resource *r) {
    assert(n==&node && i==0); r->start=bases[0]; r->end=bases[0]+0x7fff; r->flags=IORESOURCE_MEM;
    if(fault==5) return -EINVAL;
    if(fault==6) { r->start+=4; r->end+=4; }
    if(fault==7) r->end--;
    if(fault==8) r->flags=0;
    return 0;
}
static unsigned long resource_type(const struct resource *r) { return r->flags; }
static resource_size_t resource_size(const struct resource *r) { return r->end-r->start+1; }
static void of_node_put(struct device_node *n) { assert(n==&node); node_puts++; }
static unsigned int block(resource_size_t addr, unsigned long size) {
    assert(size==0x8000); assert(addr==bases[0] || addr==bases[1]); return addr==bases[1];
}
static struct resource *request_mem_region(resource_size_t addr, unsigned long size, const char *name) {
    unsigned int b=block(addr,size); assert(!strcmp(name,"shiba-cmu-snapshot")); requests++;
    assert(!held[b]); if(fault==9+(int)b) return NULL; held[b]=true; return &reserved;
}
static void *ioremap(resource_size_t addr, unsigned long size) {
    unsigned int b=block(addr,size); assert(held[b]); maps++;
    if(fault==11+(int)b) return NULL; mapped[b]=true; return memory[b];
}
static void release_mem_region(resource_size_t addr, unsigned long size) {
    unsigned int b=block(addr,size); assert(held[b] && !mapped[b]); held[b]=false;
}
static void iounmap(void *p) {
    unsigned int b=p==(void *)memory[1]; assert(p==(void *)memory[b]); assert(mapped[b]); mapped[b]=false;
}
static u32 readl(void *p) {
    assert(held[0] && held[1] && mapped[0] && mapped[1]);
    uintptr_t ptr=(uintptr_t)p;
    unsigned int b=ptr>=(uintptr_t)memory[1];
    uintptr_t off=ptr-(uintptr_t)memory[b]; assert(off<0x8000 && !(off&3));
    reads[b][off/4]++; return 0x10000000u+(b<<16)+(u32)off;
}
static void msleep(unsigned int ms) { assert(ms==100); sleeps++; }
static u64 ktime_get_boottime(void) { return 1000+sleeps*100; }
static u64 ktime_to_ms(u64 t) { return t; }
static void mock_log(const char *fmt, ...) __attribute__((format(printf,1,2)));
static void mock_log(const char *fmt, ...) { (void)fmt; logs++; }
#define pr_info(...) mock_log(__VA_ARGS__)
#define pr_warn(...) mock_log(__VA_ARGS__)
"""
expected = [(0 if r['block']=='CMU_TOP' else 1, r['offset']) for r in fixture['registers']]
suffix = r"""
int main(void) {
    unsigned int expected[2][0x2000]={0};
EXPECTED
    for(fault=0;fault<=12;fault++) {
        memset(reads,0,sizeof(reads)); sleeps=requests=maps=node_puts=logs=0;
        int ret=shiba_peric1_clock_snapshot_init();
        assert(!held[0] && !held[1] && !mapped[0] && !mapped[1]);
        assert(node_puts==((fault==1 || fault==2)?0:1));
        for(unsigned int b=0;b<2;b++) for(unsigned int r=0;r<0x2000;r++)
            assert(reads[b][r]==(fault?0:expected[b][r]));
        if(!fault) assert(ret==0 && sleeps==1 && requests==2 && maps==2);
        else { assert(sleeps==0); if(fault!=1) assert(ret<0); }
    }
    printf("13 resource/failure/success cases passed; exact allowlisted reads only\n");
    return 0;
}
""".replace('EXPECTED','\n'.join(f'    expected[{b}][{off}/4]=2;' for b,off in expected))
with tempfile.TemporaryDirectory(prefix='shiba-cmu-test-') as d:
    c=Path(d)/'test.c'; exe=Path(d)/'test'
    c.write_text(prefix+'\n'+source+'\n'+suffix)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-variable','-Wno-unused-parameter','-Wno-misleading-indentation',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print(json.dumps({'source_sha256':hashlib.sha256(raw).hexdigest(),'cases':13,'allowlisted_registers':len(expected),'reads_per_register':2,'hardware_verified':False}))

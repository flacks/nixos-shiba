"""Run the diagnostic C with modeled resources and PMU power transitions."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

path = Path(sys.argv[1]) / 'drivers/soc/samsung/shiba-hsi0-clock-snapshot.c'
if not path.exists():
    raise SystemExit('Missing HSI0 diagnostic (expected initial RED)')
raw = path.read_bytes()
source = '\n'.join(line for line in raw.decode().splitlines() if not line.startswith('#include'))
fixture = json.loads((Path(__file__).parent / 'fixtures/hsi0-clock-registers.json').read_text())
prefix = r'''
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
#define __initconst
#define __iomem
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define IORESOURCE_MEM 0x200
#define device_initcall(fn)
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
struct device_node { unsigned int index; };
struct resource { resource_size_t start, end, flags; };
struct regmap { int unused; };
static struct device_node nodes[3]={{0},{1},{2}};
static const char *paths[]={"/clock-controller@26040000", "/system-controller@15460000", "/pd-hsi0@15462A80"};
static const char *compat[]={"samsung,zuma-clock", "samsung,gs101-pmu", "samsung,exynos-pd"};
static resource_size_t dt_bases[]={0x26040000,0x15460000,0x15462a80};
static resource_size_t dt_sizes[]={0x8000,0x10000,0x20};
static struct regmap pmu;
static struct resource reserved;
static u32 memory[2][0x2000], reads[2][0x2000], expected[2][0x2000];
static u32 power[4][3];
static unsigned int pmu_reads, clocks_read, sleeps, refs, claims, maps, complete;
static bool held, mapped[2], sampling;
static int fault;
static bool of_machine_is_compatible(const char *s) {
 assert(!strcmp(s,"google,ZUMA SHIBA"));return fault!=1;
}
static struct device_node *of_find_node_by_path(const char *s) {
 for(unsigned int i=0;i<3;i++)if(!strcmp(paths[i],s)){
  if(fault==2+(int)i)return NULL; refs++;return &nodes[i];
 }
 assert(false);return NULL;
}
static bool of_device_is_available(struct device_node *n) {return fault!=5+(int)n->index;}
static bool of_device_is_compatible(struct device_node *n,const char *s) {
 if(n==&nodes[1] && !strcmp(s,"syscon"))return fault!=52;
 assert(!strcmp(s,compat[n->index]));return fault!=8+(int)n->index;
}
static bool of_property_present(struct device_node *n,const char *key) {
 static const char *properties[]={"clocks","resets","hwlocks","reg-io-width","big-endian","little-endian","native-endian"};
 assert(n==&nodes[1]);
 for(unsigned int i=0;i<ARRAY_SIZE(properties);i++)if(!strcmp(key,properties[i]))return fault==53+(int)i;
 assert(false);return false;
}
static int of_address_to_resource(struct device_node *n,int index,struct resource *r) {
 unsigned int i=n->index;assert(index==0);
 if(fault==11+(int)i)return -EIO;
 r->start=dt_bases[i];r->end=r->start+dt_sizes[i]-1;r->flags=IORESOURCE_MEM;
 if(fault==14+(int)i){r->start+=4;r->end+=4;}
 if(fault==17+(int)i)r->end--;
 if(fault==20+(int)i)r->flags=0;
 return 0;
}
static resource_size_t resource_size(const struct resource *r) {return r->end-r->start+1;}
static unsigned long resource_type(const struct resource *r) {return r->flags;}
static int of_property_read_u32(struct device_node *n,const char *key,u32 *v) {
 assert(n==&nodes[2] && !strcmp(key,"cmu_id"));if(fault==24)return -EIO;
 *v=fault==23?0x11008000:0x11000000;return 0;
}
static void of_node_put(struct device_node *n) {if(n){assert(refs);refs--;}}
static struct regmap *syscon_node_to_regmap(struct device_node *n) {
 assert(n==&nodes[1]);return fault==25?ERR_PTR(-EIO):&pmu;
}
static int regmap_read(struct regmap *map,unsigned int reg,unsigned int *v) {
 static const unsigned int offsets[]={0x2a80,0x2a84,0x3eb0};
 assert(map==&pmu && pmu_reads<12 && reg==offsets[pmu_reads%3]);
 unsigned int i=pmu_reads++;
 if(fault==29+(int)i){sampling=false;return -EIO;}
 *v=power[i/3][i%3];
 if(i%3==2){
  unsigned int phase=i/3;
  sampling=!(phase&1) && (power[phase][0]&1) && (power[phase][1]&1);
 }
 return 0;
}
static struct resource *request_mem_region(resource_size_t start,resource_size_t size,const char *name) {
 assert(start==0x11000000 && size==0x8000 && !strcmp(name,"shiba-hsi0-snapshot"));
 assert(!held);claims++;if(fault==26)return NULL;held=true;return &reserved;
}
static void release_mem_region(resource_size_t start,resource_size_t size) {
 assert(start==0x11000000 && size==0x8000 && held && !mapped[1]);held=false;
}
static void *ioremap(resource_size_t start,resource_size_t size) {
 assert(size==0x8000 && start==0x11000000 && held && !mapped[1]);
 maps++;if(fault==28)return NULL;mapped[1]=true;return memory[1];
}
static void iounmap(void *base) {
 assert(base==(void *)memory[1] && mapped[1]);mapped[1]=false;
}
static u32 readl(void *address) {
 uintptr_t a=(uintptr_t)address;unsigned int b=a>=(uintptr_t)memory[1];
 uintptr_t off=a-(uintptr_t)memory[b];
 assert(off<0x8000 && !(off&3) && mapped[0] && mapped[1] && held);
 assert(pmu_reads==3 || pmu_reads==9);
 unsigned int phase=pmu_reads/3-1;
 assert((power[phase][0]&1) && (power[phase][1]&1));
 assert(expected[b][off/4]);reads[b][off/4]++;clocks_read++;
 return 0x10000000u+(b<<16)+(u32)off;
}
static void msleep(unsigned int ms) {assert(ms==100);sleeps++;}
static u64 ktime_get_boottime(void) {return 1000+sleeps*100;}
static u64 ktime_to_ms(u64 t) {return t;}
static void mock_log(const char *fmt,...) __attribute__((format(printf,1,2)));
static void mock_log(const char *fmt,...) {
 assert(!sampling);
 if(strstr(fmt,"complete;"))complete++;
}
#define pr_info(...) mock_log(__VA_ARGS__)
#define pr_warn(...) mock_log(__VA_ARGS__)
'''
suffix = r'''
int main(void) {
SEED
 unsigned int cases=0;
 for(fault=0;fault<=59;fault++){
  if(fault==27)continue; /* No TOP mapping is created by the diagnostic. */
  memset(reads,0,sizeof(reads));pmu_reads=clocks_read=sleeps=refs=claims=maps=complete=0;
  sampling=false;
  mapped[0]=true; /* Borrowed from the existing PERIC1 provider. */
  for(unsigned int i=0;i<4;i++){power[i][0]=1;power[i][1]=1;power[i][2]=1;}
  if(fault==41)power[0][0]=0;
  if(fault==42)power[0][1]=0;
  if(fault==43)power[2][0]=0;
  if(fault==44)power[2][1]=0;
  if(fault>=45){unsigned int i=(fault-45)%3, phase=fault<48?1:3;power[phase][i]^=2;}
  int ret=shiba_hsi0_clock_snapshot(fault==51?NULL:memory[0]);cases++;
  assert(!refs && !held && mapped[0] && !mapped[1]);
  if(!fault){
   assert(!ret && complete==1 && sleeps==1 && claims==1 && maps==1 && pmu_reads==12);
   for(unsigned int b=0;b<2;b++)for(unsigned int i=0;i<0x2000;i++)assert(reads[b][i]==expected[b][i]*2);
  } else {
   assert(!complete);assert(fault==1?ret==0:ret<0);
   for(unsigned int b=0;b<2;b++)for(unsigned int i=0;i<0x2000;i++)assert(reads[b][i]<=expected[b][i]*2);
   if(fault<=28 || (fault>=29 && fault<=31) || fault==41 || fault==42 || fault>=51)assert(!clocks_read);
   if(fault==43 || fault==44 || (fault>=45 && fault<=47))assert(clocks_read==REGISTERS);
  }
 }
 printf("%u resource/power/read/state cases passed; exact allowlist and cleanup; no write APIs\n",cases);
}
'''
seed = []
for row in fixture['registers']:
    block = 0 if row['block'] == 'CMU_TOP' else 1
    seed.append(f"expected[{block}][{row['offset']}/4]=1;")
suffix = suffix.replace('SEED', '\n'.join(seed)).replace('REGISTERS', str(len(seed)))
with tempfile.TemporaryDirectory(prefix='shiba-hsi0-') as directory:
    c = Path(directory) / 'test.c'
    exe = Path(directory) / 'test'
    c.write_text(prefix + '\n' + source + '\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-misleading-indentation',
                    str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print(json.dumps(dict(source_sha256=hashlib.sha256(raw).hexdigest(), cases=59,
                      cmu_registers=len(seed), hardware_verified=False)))

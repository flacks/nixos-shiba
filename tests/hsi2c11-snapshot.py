"""Compile actual diagnostic C with instrumented DT/clock/resource/MMIO boundaries.
No clock-enable, write or FIFO-data API is provided. Native compilation and
hardware capture remain separate. Argument: shiba-hsi2c11-snapshot.c.
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

path = Path(sys.argv[1])
raw = path.read_bytes()
fixture = json.loads((Path(__file__).parent/'fixtures/hsi2c11-registers.json').read_text())
source = '\n'.join(line for line in raw.decode().splitlines() if not line.startswith('#include'))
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
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define IORESOURCE_MEM 0x200
#define late_initcall(fn)
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((int)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x) >= (uintptr_t)-4095)
struct device_node { int unused; };
struct resource { resource_size_t start, end, flags; };
struct clk { int index; };
static struct device_node nodes[4]; /* HSI2C, SYSREG, overlapping SPI/UART */
static struct clk clock_objects[2]={{0},{1}};
static struct resource reserved;
static unsigned char memory[2][0x1000];
static unsigned int reads[2][0x400], sleeps, requests, maps;
static int refs[4], clock_refs[2], fault;
static bool held[2], mapped[2];
static const resource_size_t bases[]={0x10cb0000,0x10c21000};
static bool of_machine_is_compatible(const char *s) {
 assert(!strcmp(s,"google,ZUMA SHIBA")); return fault!=1;
}
static struct device_node *get_node(int i) { refs[i]++;return &nodes[i]; }
static struct device_node *of_find_node_by_path(const char *s) {
 if(!strcmp(s,"/hsi2c@10CB0000")) return fault==2?NULL:get_node(0);
 if(!strcmp(s,"/spi@10CB0000")) return fault==28?NULL:get_node(2);
 assert(!strcmp(s,"/serial@10CB0000")); return fault==29?NULL:get_node(3);
}
static void of_node_put(struct device_node *n) { if(n) { int i=n-nodes; assert(i>=0 && i<4 && refs[i]>0);refs[i]--; } }
static bool of_device_is_available(struct device_node *n) {
 int i=n-nodes; assert(i>=0 && i<4);
 return i==0?fault!=3:i==1?fault!=30:i==2?fault==15:fault==16;
}
static bool of_device_is_compatible(struct device_node *n,const char *s) {
 if(n==nodes) {assert(!strcmp(s,"samsung,exynos5-hsi2c"));return fault!=4;}
 assert(n==nodes+1 && !strcmp(s,"syscon"));return fault!=12;
}
static bool of_property_read_bool(struct device_node *n,const char *s) {
 assert(n==nodes && !strcmp(s,"samsung,usi-i2c-v2"));return fault!=31;
}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v) {
 assert(n==nodes && !strcmp(s,"samsung,usi-offset"));*v=fault==10?0x10:0xc;return fault==9?-EINVAL:0;
}
static struct device_node *of_parse_phandle(struct device_node *n,const char *s,int i) {
 assert(n==nodes && !strcmp(s,"samsung,usi-phandle") && i==0);return fault==11?NULL:get_node(1);
}
static int of_address_to_resource(struct device_node *n,int index,struct resource *r) {
 int i=n-nodes;assert((i==0 || i==1) && index==0);
 r->start=bases[i];r->end=bases[i]+0xfff;r->flags=IORESOURCE_MEM;
 if(fault==(i?32:5))return -EINVAL;
 if(fault==(i?13:6)){r->start+=4;r->end+=4;}
 if(fault==(i?14:7))r->end--;
 if(fault==(i?33:8))r->flags=0;
 return 0;
}
static unsigned long resource_type(const struct resource *r){return r->flags;}
static resource_size_t resource_size(const struct resource *r){return r->end-r->start+1;}
static struct clk *of_clk_get_by_name(struct device_node *n,const char *name) {
 assert(n==nodes);int i=!!strcmp(name,"ipclk_hsi2c");if(i)assert(!strcmp(name,"gate_hsi2c_clk"));
 if(fault==17+i)return ERR_PTR(-ENOENT);clock_refs[i]++;return &clock_objects[i];
}
static const char *__clk_get_name(const struct clk *c) {
 int i=c->index;assert(clock_refs[i]);if(fault==19+i)return "foreign-provider";
 return i?"shiba-usi11-pclk":"shiba-usi11-ipclk";
}
static unsigned long clk_get_rate(struct clk *c) {
 int i=c->index;assert(clock_refs[i]);assert(held[0] && held[1] && mapped[0] && mapped[1]);
 if(fault==21+i || (fault==27 && sleeps))return 0;return i?66624000:399360000;
}
static void clk_put(struct clk *c){if(c){assert(clock_refs[c->index]>0);clock_refs[c->index]--;}}
static unsigned int block(resource_size_t addr,unsigned long size){assert(size==0x1000);assert(addr==bases[0] || addr==bases[1]);return addr==bases[1];}
static struct resource *request_mem_region(resource_size_t addr,unsigned long size,const char *name){
 unsigned int b=block(addr,size);assert(!strcmp(name,"shiba-hsi2c-snapshot"));requests++;assert(!held[b]);
 if(fault==23+(int)b)return NULL;held[b]=true;return &reserved;
}
static void *ioremap(resource_size_t addr,unsigned long size){
 unsigned int b=block(addr,size);assert(held[b]);maps++;if(fault==25+(int)b)return NULL;mapped[b]=true;return memory[b];
}
static void release_mem_region(resource_size_t addr,unsigned long size){unsigned int b=block(addr,size);assert(held[b] && !mapped[b]);held[b]=false;}
static void iounmap(void *p){unsigned int b=p==(void *)memory[1];assert(p==(void *)memory[b] && mapped[b]);mapped[b]=false;}
static u32 readl(void *p){
 assert(held[0] && held[1] && mapped[0] && mapped[1]);uintptr_t ptr=(uintptr_t)p;
 unsigned int b=ptr>=(uintptr_t)memory[1];uintptr_t off=ptr-(uintptr_t)memory[b];assert(off<0x1000 && !(off&3));
 reads[b][off/4]++;return 0x10000000u+(b<<16)+(u32)off;
}
static void msleep(unsigned int ms){assert(ms==100);sleeps++;}
static u64 ktime_get_boottime(void){return 1000+sleeps*100;}
static u64 ktime_to_ms(u64 t){return t;}
static void mock_log(const char *fmt,...) __attribute__((format(printf,1,2)));
static void mock_log(const char *fmt,...){(void)fmt;}
#define pr_info(...) mock_log(__VA_ARGS__)
#define pr_warn(...) mock_log(__VA_ARGS__)
'''
suffix = r'''
int main(void) {
 unsigned int expected[2][0x400]={0};
EXPECTED
 for(fault=0;fault<=33;fault++) {
  memset(reads,0,sizeof(reads));sleeps=requests=maps=0;
  int ret=shiba_hsi2c11_snapshot_init();
  for(int i=0;i<4;i++)assert(refs[i]==0);
  for(int i=0;i<2;i++)assert(!held[i] && !mapped[i] && clock_refs[i]==0);
  for(unsigned int b=0;b<2;b++)for(unsigned int r=0;r<0x400;r++)
   assert(reads[b][r]==(fault==0?2:fault==27?1:0)*expected[b][r]);
  if(fault==0)assert(ret==0 && sleeps==1 && requests==2 && maps==2);
  else if(fault==1)assert(ret==0 && requests==0);
  else assert(ret<0);
  if(fault!=0 && fault!=27)assert(sleeps==0);
 }
 puts("34 DT/clock/resource/sample cases passed; exact14-register allowlist, no writes");
}
'''.replace('EXPECTED','\n'.join(f" expected[{int(r['block']=='sysreg')}][{r['offset']}/4]=1;" for r in fixture['registers']))
with tempfile.TemporaryDirectory(prefix='shiba-hsi2c-test-') as d:
    c=Path(d)/'test.c'; exe=Path(d)/'test'
    c.write_text(prefix+'\n'+source+'\n'+suffix)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-variable','-Wno-misleading-indentation',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print(json.dumps({'source_sha256':hashlib.sha256(raw).hexdigest(),'cases':34,'registers':14,'hardware_verified':False}))

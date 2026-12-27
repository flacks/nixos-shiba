"""Run the real CMU probe against faultable OF/CCF/devres boundaries.

Clock arithmetic and the real per-consumer DT predicates have separate tests.
This checks conditional resources/consumers, one provider, and failure ordering.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/clk/samsung/clk-shiba-peric1.c').read_text()
assert 'struct shiba_wdt_clock_state *snapshot' in source, 'probe failure snapshot metadata is missing'
start = source.index('static int shiba_peric1_probe(')
end = source.index('\nstatic const struct of_device_id', start)
probe = source[start:end]
prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdarg.h>
#include <errno.h>
typedef uint32_t u32;
#define __init
#define __iomem
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_SPI_ADAPTER 0
#define CONFIG_SHIBA_WLAN_PCIE_SNAPSHOT 0
#define platform_set_drvdata(pdev, data) assert(!"unexpected SPI or WLAN consumer")
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define GFP_KERNEL 0
#define IORESOURCE_MEM 1
#define DEFINE_RES_MEM(a,s) {a,(a)+(s)-1}
#define resource_size(r) ((r)->end-(r)->start+1)
#define SHIBA_CMU_TOP 0x26040000
#define SHIBA_CMU_PERIC1 0x10c00000
#define SHIBA_CMU_MISC 0x10010000
#define SHIBA_CMU_SIZE 0x8000
#define SHIBA_OSC_RATE 24576000
#define SHIBA_IPCLK 0
#define SHIBA_PCLK 1
#define SHIBA_WDT_SOURCE 0
#define SHIBA_WDT_BUS 1
#define CLK_GET_RATE_NOCACHE 1
#define CLK_IGNORE_UNUSED 2
#define dev_info(...) ((void)0)
#define dev_warn(...) ((void)0)
struct device {int unused;};
struct device_node {int kind;};
struct platform_device {struct device dev;};
struct resource {unsigned long start,end;};
struct clk_init_data {const char *name;void *ops;unsigned int flags;};
struct clk_hw {struct clk_init_data *init;};
struct shiba_peric1;
struct shiba_inherited_clk {struct clk_hw hw;struct shiba_peric1 *cmu;unsigned int path;};
struct shiba_peric1 {void *top,*peric1,*misc;unsigned long oscillator;struct shiba_inherited_clk clocks[2],wdt_clocks[2];};
struct shiba_wdt_clock_state {u32 top_mux,top_div,top_gate,user[2],div,gate,qch,pll[4][2];};
struct clk {unsigned long rate;};
static int shiba_clock_ops,shiba_wdt_clock_ops;
static const char *shiba_stock_clock_names[]={"ipclk_hsi2c","gate_hsi2c_clk"};
static const char *shiba_adapter_clock_names[]={"hsi2c","hsi2c_pclk"};
static const char *shiba_wdt_clock_names[]={"watchdog_src","watchdog"};
static struct device_node provider={0},osc={1},usi={2},wdt={3};
static struct resource top={SHIBA_CMU_TOP,SHIBA_CMU_TOP+SHIBA_CMU_SIZE-1};
static struct shiba_peric1 allocation;
static struct clk clocks[4];
static unsigned int lookups[4],maps[3],registered,published,enables,disables,clock_puts,gets,refs;
static unsigned int calls,fail_call;
static unsigned int rate_failure,rate_path,logs;
static int fault(void){return ++calls==fail_call;}
static bool of_machine_is_compatible(const char *s){assert(!strcmp(s,"google,ZUMA SHIBA"));return !fault();}
static struct resource *platform_get_resource(struct platform_device *p,int type,int i){assert(type==IORESOURCE_MEM&&i==0);return fault()?NULL:&top;}
static struct device_node *of_find_node_by_path(const char *s){
 struct device_node *n;
 if(!strcmp(s,"/ext_24_5m"))n=&osc;
 else if(!strcmp(s,"/hsi2c@10CB0000")){assert(CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS);n=&usi;}
 else {assert(!strcmp(s,"/watchdog_cl0@10060000")&&CONFIG_SHIBA_WDT_CORE_HANDOFF);n=&wdt;}
 lookups[n->kind]++;if(fault())return NULL;refs++;return n;
}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v){assert(n==&osc&&!strcmp(s,"clock-frequency"));*v=24576000;return fault()?-EINVAL:0;}
static int of_device_is_available(struct device_node *n){assert(n==&osc);return !fault();}
static int of_device_is_compatible(struct device_node *n,const char *s){assert(n==&osc&&!strcmp(s,"fixed-clock"));return !fault();}
static void of_node_put(struct device_node *n){if(n){assert(refs);refs--;}}
static int shiba_consumer_gate(struct device_node *n,struct device_node *p){assert(n==&usi&&p==&provider);return fault()?-EINVAL:0;}
static int shiba_wdt_consumer_gate(struct device_node *n,struct device_node *p){assert(n==&wdt&&p==&provider);return fault()?-EINVAL:0;}
static void *devm_kzalloc(struct device *d,size_t sz,int g){assert(sz==sizeof(allocation));return fault()?NULL:&allocation;}
static void *devm_ioremap_resource(struct device *d,struct resource *r){
 unsigned int i=r->start==SHIBA_CMU_TOP?0:r->start==SHIBA_CMU_PERIC1?1:2;
 assert(r->start==(i==0?SHIBA_CMU_TOP:i==1?SHIBA_CMU_PERIC1:SHIBA_CMU_MISC));maps[i]++;
 return fault()?ERR_PTR(-ENOMEM):(void *)(uintptr_t)r->start;
}
static int shiba_inherited_rate(struct shiba_inherited_clk *c,unsigned long *r){assert(c->cmu->peric1);*r=c->path?66624000:399360000;return fault()?-EAGAIN:0;}
static int shiba_wdt_inherited_rate(struct shiba_inherited_clk *c,unsigned long *r,struct shiba_wdt_clock_state *s){
 assert(c->cmu->misc&&s);*r=c->path?6144000:24576000;
 *s=(struct shiba_wdt_clock_state){.top_mux=2,.top_div=0x11,.top_gate=0x22,.user={0x33,0x44},.div=0x55,.gate=0x66,.qch=0x77,.pll={[2]={0x88,0x99}}};
 if(fault()){rate_failure=1;rate_path=c->path;return -EAGAIN;}return 0;
}
static void dev_err(struct device *d,const char *format,...){
 assert(rate_failure&&!logs&&strstr(format,"after-snapshot"));logs++;
 va_list a;va_start(a,format);assert(va_arg(a,unsigned int)==rate_path);assert(va_arg(a,int)==-EAGAIN);
 unsigned int expected[]={2,0x11,0x22,0x33,0x44,0x55,0x66,0x77,2,0x88,0x99};
 for(unsigned int i=0;i<ARRAY_SIZE(expected);i++)assert(va_arg(a,unsigned int)==expected[i]);
 va_end(a);
}
static int devm_clk_hw_register(struct device *d,struct clk_hw *hw){assert(hw->init&&hw->init->ops);if(fault())return -ENOMEM;registered++;return 0;}
static void *shiba_clock_get;
static int devm_of_clk_add_hw_provider(struct device *d,void *get,void *cmu){
 assert(!published&&cmu==&allocation);assert(registered==2*(CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS+CONFIG_SHIBA_WDT_CORE_HANDOFF));
 if(fault())return -ENOMEM;
 published++;return 0;
}
static struct clk *of_clk_get_by_name(struct device_node *n,const char *s){
 assert(published);unsigned int i;
 if(n==&usi){assert(CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS);i=!strcmp(s,"ipclk_hsi2c")?0:1;assert(!strcmp(s,shiba_stock_clock_names[i]));clocks[i].rate=i?66624000:399360000;}
 else {assert(n==&wdt&&CONFIG_SHIBA_WDT_CORE_HANDOFF);i=!strcmp(s,"watchdog_src")?2:3;assert(!strcmp(s,shiba_wdt_clock_names[i-2]));clocks[i].rate=i==2?24576000:6144000;}
 if(fault())return ERR_PTR(-EINVAL);
 gets++;return &clocks[i];
}
static int clk_prepare_enable(struct clk *c){if(fault())return -EINVAL;enables++;return 0;}
static unsigned long clk_get_rate(struct clk *c){return fault()?0:c->rate;}
static void clk_disable_unprepare(struct clk *c){disables++;}
static void clk_put(struct clk *c){clock_puts++;}
static int shiba_hsi0_clock_snapshot(void *p){assert(CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS);return 0;}
'''
# The real probe reads the provider from pdev.dev.of_node.
prefix = prefix.replace('struct device {int unused;};',
                        'struct device_node; struct device {struct device_node *of_node;};')
suffix = r'''
static void reset(unsigned int fail){
 memset(&allocation,0,sizeof(allocation));memset(lookups,0,sizeof(lookups));memset(maps,0,sizeof(maps));
 registered=published=enables=disables=clock_puts=gets=refs=calls=rate_failure=rate_path=logs=0;fail_call=fail;
}
int main(void){
 struct platform_device p={.dev={.of_node=&provider}};
 reset(0);assert(shiba_peric1_probe(&p)==0);
 assert(lookups[1]==1&&lookups[2]==CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS&&lookups[3]==CONFIG_SHIBA_WDT_CORE_HANDOFF);
 assert(maps[0]==1&&maps[1]==CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS&&maps[2]==CONFIG_SHIBA_WDT_CORE_HANDOFF);
 assert(published==1&&refs==0&&enables==disables&&gets==clock_puts);
 unsigned int total=calls;
 for(unsigned int i=1;i<=total;i++){
  reset(i);assert(shiba_peric1_probe(&p)<0);assert(refs==0&&enables==disables&&gets==clock_puts&&published<=1);
  assert(logs==rate_failure);
 }
 printf("CMU probe legacy=%u core=%u: success and %u failure boundaries passed\n",CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS,CONFIG_SHIBA_WDT_CORE_HANDOFF,total);
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-cmu-probe-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    c.write_text(prefix + '\n' + probe + '\n' + suffix)
    for core, peric in [(1, 0), (0, 1), (1, 1)]:
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-unused-variable',
                        '-DCONFIG_SHIBA_HSI2C11_ADAPTER=0',
                        f'-DCONFIG_SHIBA_WDT_CORE_HANDOFF={core}',
                        f'-DCONFIG_SHIBA_PERIC1_INHERITED_CLOCKS={peric}',
                        '-fsanitize=undefined', '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)

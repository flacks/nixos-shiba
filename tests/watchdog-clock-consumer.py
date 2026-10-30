"""Run the real CL0 clock-consumer predicate, including swapped tuple rejection."""
from pathlib import Path
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/clk/samsung/clk-shiba-peric1.c').read_text()
gate = source[source.index('static int shiba_wdt_consumer_gate'):source.index('static int shiba_peric1_probe')]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
#define SHIBA_OSCCLK 1
#define SHIBA_WDT_CL0_PCLK 1253
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define IORESOURCE_MEM 1
struct device_node {int refs;};
struct of_phandle_args {struct device_node *np;unsigned int args_count;u32 args[2];};
struct resource {unsigned long start,size,flags;};
static struct device_node consumer,provider,other;
static unsigned int fault;
static const char *shiba_wdt_clock_names[]={"watchdog_src","watchdog"};
static bool of_device_is_available(struct device_node *n){assert(n==&consumer);return fault!=1;}
static bool of_device_is_compatible(struct device_node *n,const char *s){assert(n==&consumer&&!strcmp(s,"google,zuma-wdt"));return fault!=2;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v){assert(n==&consumer&&!strcmp(s,"samsung,cluster-index"));*v=fault==4?1:0;return fault==3?-EINVAL:0;}
static int of_property_count_strings(struct device_node *n,const char *s){assert(n==&consumer&&!strcmp(s,"clock-names"));return fault==5?3:2;}
static int of_address_to_resource(struct device_node *n,int i,struct resource *r){assert(n==&consumer&&!i);*r=(struct resource){fault==7?0x10070000:0x10060000,fault==8?0x80:0x100,fault==9?2:IORESOURCE_MEM};return fault==6?-EINVAL:0;}
static unsigned long resource_type(struct resource *r){return r->flags;}
static unsigned long resource_size(struct resource *r){return r->size;}
static int of_property_match_string(struct device_node *n,const char *s,const char *v){
 assert(n==&consumer&&!strcmp(s,"clock-names"));
 if(!strcmp(v,"watchdog_src"))return fault==10?-EINVAL:1;
 assert(!strcmp(v,"watchdog"));return fault==11?-EINVAL:0;
}
static int of_parse_phandle_with_args(struct device_node *n,const char *s,const char *cells,int index,struct of_phandle_args *a){
 assert(n==&consumer&&!strcmp(s,"clocks")&&!strcmp(cells,"#clock-cells")&&(index==0||index==1));
 if(fault==12)return -EINVAL;
 a->np=fault==13?&other:&provider;a->np->refs++;
 a->args_count=fault==14?2:1;
 a->args[0]=fault==15?(index?1253:1):(index?1:1253);return 0;
}
static void of_node_put(struct device_node *n){assert(n->refs);n->refs--;}
'''
suffix = r'''
int main(void){
 assert(shiba_wdt_consumer_gate(&consumer,&provider)==0);
 for(fault=1;fault<=15;fault++){assert(shiba_wdt_consumer_gate(&consumer,&provider)<0);assert(provider.refs==0&&other.refs==0);}
 puts("CL0 real consumer predicate: valid bus/source lookup and 15 refused topology controls passed");
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-wdt-consumer-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    c.write_text(prefix + '\n' + gate + '\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

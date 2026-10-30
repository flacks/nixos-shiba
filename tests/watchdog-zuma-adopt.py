"""Run the actual Zuma adoption/keepalive functions against faulted hardware.

Only the reload register may be written, and only after the inherited state,
secure PMU, source clock, and moving counter pass. No core publication occurs
in the tested helper. IRQ routing, complete probe/devres, and silicon remain
outside this host seam.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/watchdog/s3c2410_wdt.c').read_text()
assert 'static int s3c2410wdt_adopt_zuma(' in source, 'Zuma inherited watchdog adoption is missing'

def function(name):
    match = re.search(r'static (?:int|unsigned int|void) ' + re.escape(name) + r'\(', source)
    assert match, name
    start = match.start(); pos = source.index('{', start); depth = 1
    end = pos + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}'); end += 1
    return source[start:end]

prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1UL << (n))
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_WDT_DIAGNOSTICS 0
#define __iomem
#define S3C2410_WTCON 0
#define S3C2410_WTDAT 4
#define S3C2410_WTCNT 8
#define S3C2410_WTMINCNT 0x10
#define S3C2410_WTCON_WINDOWED BIT(20)
#define S3C2410_WTCON_PRESCALE(x) ((x)<<8)
#define S3C2410_WTCON_PRESCALE_MASK (0xff<<8)
#define S3C2410_WTCON_PRESCALE_MAX 0xff
#define QUIRK_ZUMA_BOOT_HANDOFF BIT(7)
#define S3C2410_WTCON_DIV128 (3<<3)
#define S3C2410_WTCON_DIV16 (0<<3)
#define S3C2410_WTCON_DBGACK_MASK BIT(16)
#define S3C2410_WTCON_ENABLE BIT(5)
#define S3C2410_WTCON_RSTEN BIT(0)
#define S3C2410_WTCON_INTEN BIT(2)
#define WDOG_HW_RUNNING 0
#define WDOG_NO_WAY_OUT 1
#define dev_info(...) ((void)0)
#define dev_err(...) ((void)0)
#define dev_dbg(...) ((void)0)
#define dev_err_probe(d,e,...) (e)
#define div_u64(n,d) ((n)/(d))
#define DIV_ROUND_UP(n,d) (((n)+(d)-1)/(d))
#define NSEC_PER_SEC 1000000000ULL
struct device {int unused;};
struct clk {int kind;};
struct regmap {int unused;};
struct s3c2410_wdt;
struct watchdog_device {struct s3c2410_wdt *data;unsigned int timeout,max_timeout,max_hw_heartbeat_ms;unsigned long status;};
struct s3c2410_wdt_variant {int cnt_en_reg,cnt_en_bit,mask_reset_reg,mask_bit;u32 quirks;};
struct s3c2410_wdt {struct device *dev;struct clk *src_clk,*bus_clk;void *reg_base;struct regmap *pmureg;const struct s3c2410_wdt_variant *drv_data;unsigned int count,max_cnt;int lock;struct watchdog_device wdt_device;};
static const struct s3c2410_wdt_variant variant={.cnt_en_reg=0x1220,.cnt_en_bit=4,.mask_reset_reg=0x1244,.mask_bit=2,.quirks=QUIRK_ZUMA_BOOT_HANDOFF};
static struct clk source_clock={0},bus_clock={1};
static u32 registers[5];
static unsigned int fault,phase,writes,pmu_reads,clock_reads,locked;
static bool runtime;
static unsigned int trace[16],trace_count;
static bool soft_noboot;
static unsigned int tmr_margin;
static void set_bit(unsigned int bit,unsigned long *s){*s|=BIT(bit);}
static void watchdog_set_nowayout(struct watchdog_device *d,bool value){assert(value);d->status|=BIT(WDOG_NO_WAY_OUT);}
static void *watchdog_get_drvdata(struct watchdog_device *d){return d->data;}
#define spin_lock_irqsave(l,f) do{assert(!locked);locked=1;(f)=0;}while(0)
#define spin_unlock_irqrestore(l,f) do{assert(locked);locked=0;(void)(f);}while(0)
static unsigned long clk_get_rate(struct clk *c){
 clock_reads++;
 if(c->kind==1)return fault==6?0:6144000;
 return fault==4?0:fault==5?24000000:fault==24&&phase?24000000:24576000;
}
static unsigned long s3c2410wdt_get_freq(struct s3c2410_wdt *d){return clk_get_rate(d->src_clk);}
static int regmap_read(struct regmap *m,u32 reg,u32 *v){
 assert(reg==0x1220||reg==0x1244);pmu_reads++;
 if((reg==0x1220&&fault==7)||(reg==0x1244&&fault==8))return -EIO;
 *v=reg==0x1220?BIT(4):BIT(2);
 if((reg==0x1220&&fault==9)||(reg==0x1244&&fault==10)||(reg==0x1220&&fault==25&&phase))*v=0;
 return 0;
}
static u32 readl(void *p){
 uintptr_t off=(uintptr_t)p-(uintptr_t)registers;
 assert(off==S3C2410_WTCON||off==S3C2410_WTDAT||off==S3C2410_WTCNT||off==S3C2410_WTMINCNT);
 if(runtime)return registers[off/4];
 if(off==S3C2410_WTCON)return fault==11&&!phase?0:registers[0]^(fault==17&&phase?BIT(20):0);
 if(off==S3C2410_WTDAT)return fault==12&&!phase?1:registers[1]^(fault==18&&phase?1:0);
 if(off==S3C2410_WTMINCNT)return fault==13&&!phase?0:registers[4]^(fault==19&&phase?1:0);
 if(writes){assert(locked);return fault==26?0:fault==27?59977:fault==28?0xff80:registers[2];}
 if(!phase)return fault==14?0:fault==15?0x10000:fault==16?100:60000;
 return fault==20?60000:fault==21?60001:fault==22?0:fault==23?100:59978;
}
static void writel(u32 value,void *p){
 if(runtime){
  uintptr_t offset=(uintptr_t)p-(uintptr_t)registers;
  assert(locked&&(offset==0||offset==4||offset==8)&&trace_count<16);
  if(offset==0&&(variant.quirks&QUIRK_ZUMA_BOOT_HANDOFF))assert((value&(BIT(5)|BIT(0)))==(BIT(5)|BIT(0)));
  trace[trace_count++]=offset;registers[offset/4]=value;return;
 }
 assert((uintptr_t)p-(uintptr_t)registers==S3C2410_WTCNT && locked);
 assert(phase&&pmu_reads>=4&&clock_reads>=4&&value==0xffaf);
 assert(fault==0||(fault>=26&&fault<=28));writes++;registers[2]=value;
}
static void msleep(unsigned int ms){assert(ms==20&&!phase&&!writes);phase=1;}
static void mdelay(unsigned int ms){assert(ms==500&&locked);}
'''
suffix = r'''
static void setup(struct s3c2410_wdt *d,unsigned int f){
 memset(d,0,sizeof(*d));fault=f;phase=writes=pmu_reads=clock_reads=locked=0;
 runtime=false;trace_count=0;
 soft_noboot=f==1;tmr_margin=f==2?30:0;
 d->src_clk=f==3?NULL:&source_clock;d->bus_clk=&bus_clock;d->reg_base=registers;d->drv_data=&variant;d->wdt_device.data=d;
 memset(registers,0,sizeof(registers));registers[0]=0x1af39;registers[1]=0xffaf;registers[4]=0x8000;
}
int main(void){
 struct s3c2410_wdt d;setup(&d,0);
 assert(s3c2410wdt_adopt_zuma(&d)==0);
 assert(writes==1&&d.count==0xffaf&&d.wdt_device.timeout==60&&d.wdt_device.max_hw_heartbeat_ms==60000);
 assert(d.wdt_device.status==(BIT(WDOG_HW_RUNNING)|BIT(WDOG_NO_WAY_OUT)));
 for(unsigned int f=1;f<=28;f++){
  setup(&d,f);assert(s3c2410wdt_adopt_zuma(&d)<0);assert(!locked);
  assert(writes==(f>=26?1:0));assert(!d.wdt_device.status);
 }
 puts("Zuma inherited adoption: success plus 28 refusal/readback controls; only WTCNT reload, no stop/PMU writes");
 setup(&d,0);runtime=true;d.max_cnt=0xffff;d.wdt_device.max_timeout=87;
 unsigned int timeouts[]={1,15,30,60,87};
 for(unsigned int i=0;i<sizeof(timeouts)/sizeof(timeouts[0]);i++){
  trace_count=0;
  assert(s3c2410wdt_set_heartbeat(&d.wdt_device,timeouts[i])==0);
  assert(trace_count==3&&trace[0]==8&&trace[1]==4&&trace[2]==0);
  assert(d.wdt_device.timeout==timeouts[i]&&d.wdt_device.max_hw_heartbeat_ms==timeouts[i]*1000);
  assert(registers[1]==registers[2]&&registers[2]==d.count&&d.count<=0xffff);
  trace_count=0;assert(s3c2410wdt_start(&d.wdt_device)==0);
  assert(trace_count==3&&trace[0]==4&&trace[1]==8&&trace[2]==0);
  trace_count=0;assert(s3c2410wdt_keepalive(&d.wdt_device)==0);
  assert(trace_count==1&&trace[0]==8&&registers[2]==d.count);
 }
 unsigned int refused[]={0,88,0x80000000,0xffffffff};
 for(unsigned int i=0;i<sizeof(refused)/sizeof(refused[0]);i++){
  trace_count=0;assert(s3c2410wdt_set_heartbeat(&d.wdt_device,refused[i])==-EINVAL);assert(!trace_count&&!locked);
 }
 fault=4;trace_count=0;assert(s3c2410wdt_set_heartbeat(&d.wdt_device,30)==-EINVAL);assert(!trace_count);
 fault=5;assert(s3c2410wdt_set_heartbeat(&d.wdt_device,30)==-EINVAL);assert(!trace_count);
 fault=0;assert(s3c2410wdt_stop(&d.wdt_device)==-EBUSY);assert(!trace_count&&!locked);
 /* The restart callback runs at the kernel's atomic restart boundary. */
 locked=1;assert(s3c2410wdt_restart(&d.wdt_device,0,NULL)==0);locked=0;
 assert(trace_count==3&&trace[0]==8&&trace[1]==4&&trace[2]==0);
 assert(registers[1]==0x80&&registers[2]==0x80);
 puts("Zuma runtime start/timeout/stop: no disarm, locked reload-before-prescale, timeout and rate refusals passed");
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-wdt-adopt-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    names = ['s3c2410wdt_keepalive', 's3c2410wdt_adopt_zuma', '__s3c2410wdt_stop',
             's3c2410wdt_stop', 's3c2410wdt_start', 's3c2410wdt_set_heartbeat', 's3c2410wdt_restart']
    c.write_text(prefix + '\n' + '\n'.join(function(name) for name in names) + '\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

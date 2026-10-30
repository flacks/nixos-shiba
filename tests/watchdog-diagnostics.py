"""Actual callback tracing with bounded MMIO and logging outside the IRQ lock."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1])/'drivers/watchdog/s3c2410_wdt.c').read_text()
def function(name):
    match = re.search(r'static (?:int|unsigned int|void) '+name+r'\(', source)
    assert match, name
    start = match.start(); end = source.index('{', start)+1; depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}'); end += 1
    return source[start:end]

prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1U<<(n))
#define IS_ENABLED(x) (x)
#define S3C2410_WTCON 0
#define S3C2410_WTCNT 8
#define S3C2410_WTCON_RSTEN BIT(0)
#define S3C2410_WTCON_ENABLE BIT(5)
#define S3C2410_WTCON_INTEN BIT(2)
#define S3C2410_WTCON_WINDOWED BIT(20)
#define QUIRK_ZUMA_BOOT_HANDOFF BIT(7)
#define div_u64(n,d) ((n)/(d))
struct device {int unused;};
struct clk {int unused;};
struct s3c2410_wdt;
struct variant {u32 quirks;};
struct watchdog_device {struct s3c2410_wdt *data;unsigned int timeout,max_hw_heartbeat_ms,min_hw_heartbeat_ms;bool active;};
struct s3c2410_wdt {struct clk *src_clk;void *reg_base;unsigned int max_cnt,count;int lock;struct device *dev;const struct variant *drv_data;u64 diagnostic_ping_count;};
static unsigned int locked,reads,writes,time_calls;
static u32 registers[3];
static unsigned long rate=24576000;
static u64 boottime=12345000000ULL;
static int pid=1;
static struct clk source_clock;
static char log_buffer[4096];
static void *watchdog_get_drvdata(struct watchdog_device *d){return d->data;}
static bool watchdog_active(struct watchdog_device *d){return d->active;}
#define current NULL
static int task_pid_nr(void *unused){assert(!locked);return pid;}
static u64 ktime_get_boottime_ns(void){time_calls++;return boottime;}
static unsigned long clk_get_rate(struct clk *c){assert(c==&source_clock&&!locked);return rate;}
#define spin_lock_irqsave(l,f) do{assert(!locked);locked=1;(f)=0;}while(0)
#define spin_unlock_irqrestore(l,f) do{assert(locked);locked=0;(void)(f);}while(0)
static u32 readl(void *p){
 unsigned int offset=(uintptr_t)p-(uintptr_t)registers;
 assert(locked&&(offset==0||offset==8));reads++;return registers[offset/4];
}
static void writel(u32 value,void *p){
 unsigned int offset=(uintptr_t)p-(uintptr_t)registers;
 assert(locked&&offset==8);writes++;registers[2]=value;
}
static void model_log(struct device *d,const char *format,...) __attribute__((format(printf,2,3)));
static void model_log(struct device *d,const char *format,...){
 assert(d&&!locked);va_list args;va_start(args,format);
 size_t length=strlen(log_buffer);
 int n=vsnprintf(log_buffer+length,sizeof(log_buffer)-length,format,args);
 assert(n>=0&&(size_t)n<sizeof(log_buffer)-length);va_end(args);
}
#define dev_info model_log
'''
suffix = r'''
int main(void){
 struct device dev={0};struct variant v={.quirks=MODEL_ZUMA?QUIRK_ZUMA_BOOT_HANDOFF:0};
 struct s3c2410_wdt w={.src_clk=&source_clock,.reg_base=registers,.max_cnt=0xffff,.count=0xffaf,.dev=&dev,.drv_data=&v};
 struct watchdog_device d={.data=&w,.timeout=60,.max_hw_heartbeat_ms=60000,.min_hw_heartbeat_ms=0,.active=true};
 bool diagnostic=CONFIG_SHIBA_WDT_DIAGNOSTICS&&MODEL_ZUMA;
 assert(s3c2410wdt_keepalive(&d)==0);
 assert(!locked&&writes==1&&reads==0&&registers[2]==0xffaf);
 if(diagnostic){
  assert(strstr(log_buffer,"SHIBA_WDT_PING_WRITE")&&strstr(log_buffer,"sequence=1")&&strstr(log_buffer,"pid=1"));
  assert(strstr(log_buffer,"boottime_ns=12345000000")&&strstr(log_buffer,"reload=65455"));
  assert(strstr(log_buffer,"timeout=60 max_hw_ms=60000 min_hw_ms=0 active=1"));
 }else assert(!*log_buffer&&!time_calls&&!w.diagnostic_ping_count);
 log_buffer[0]=0;pid=314;boottime+=5000000000ULL;
 assert(s3c2410wdt_keepalive(&d)==0);
 assert(!locked&&writes==2&&reads==0);
 if(diagnostic)assert(strstr(log_buffer,"sequence=2")&&strstr(log_buffer,"pid=314"));
 else assert(!*log_buffer&&!time_calls);
 if(MODEL_ZUMA){
  log_buffer[0]=0;registers[0]=0x1af39;registers[2]=32768;
  assert(s3c2410wdt_zuma_timeleft(&d)==30);
  assert(reads==2&&writes==2&&!locked);
  if(diagnostic){
   assert(strstr(log_buffer,"SHIBA_WDT_SAMPLE")&&strstr(log_buffer,"control=0001af39 count=32768"));
   assert(strstr(log_buffer,"frequency=24576000")&&strstr(log_buffer,"timeleft=30 valid=1"));
  }else assert(!*log_buffer);
  log_buffer[0]=0;registers[2]=0;
  assert(s3c2410wdt_zuma_timeleft(&d)==0&&reads==4&&writes==2);
  if(diagnostic)assert(strstr(log_buffer,"count=0")&&strstr(log_buffer,"timeleft=0 valid=1"));
  log_buffer[0]=0;registers[0]|=BIT(2);registers[2]=123;
  assert(s3c2410wdt_zuma_timeleft(&d)==0&&reads==6&&writes==2);
  if(diagnostic)assert(strstr(log_buffer,"count=123")&&strstr(log_buffer,"valid=0"));
  log_buffer[0]=0;rate=0;
  assert(s3c2410wdt_zuma_timeleft(&d)==0&&reads==6&&writes==2);
  if(diagnostic)assert(strstr(log_buffer,"SHIBA_WDT_SOURCE_REFUSED")&&strstr(log_buffer,"frequency=0"));
 }
 puts("actual watchdog diagnostics: issued ping/count samples, no extra MMIO/write, no logging under lock");
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-watchdog-diagnostic-') as directory:
    root=Path(directory)
    for enabled,zuma in [(1,1),(0,1),(1,0),(0,0)]:
        c=root/'test.c';exe=root/'test'
        c.write_text(prefix+'\n'+function('s3c2410wdt_keepalive')+'\n'+
                     function('s3c2410wdt_zuma_timeleft')+'\n'+suffix)
        subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                        '-Wno-unused-function',f'-DCONFIG_SHIBA_WDT_DIAGNOSTICS={enabled}',
                        f'-DMODEL_ZUMA={zuma}','-fsanitize=undefined','-fno-sanitize-recover=all',
                        str(c),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)

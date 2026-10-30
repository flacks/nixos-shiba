"""Execute actual Zuma GETTIMELEFT and ops routing with read-only MMIO."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = (Path(sys.argv[1]) / 'drivers/watchdog/s3c2410_wdt.c').read_text()
match = re.search(r'static unsigned int s3c2410wdt_zuma_timeleft\(.*?\n\}', source, re.S)
assert match, 'Zuma read-only timeleft callback is missing'
tables = []
for name in ['s3c2410wdt_ops', 's3c2410wdt_zuma_ops']:
    table = re.search(r'static const struct watchdog_ops ' + name + r' = \{.*?\n\};', source, re.S)
    assert table, name
    tables.append(table.group())
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1U<<(n))
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_WDT_DIAGNOSTICS 0
#define S3C2410_WTCON 0
#define S3C2410_WTCNT 8
#define S3C2410_WTCON_RSTEN BIT(0)
#define S3C2410_WTCON_ENABLE BIT(5)
#define S3C2410_WTCON_INTEN BIT(2)
#define S3C2410_WTCON_WINDOWED BIT(20)
#define div_u64(n,d) ((n)/(d))
#define THIS_MODULE NULL
struct clk {int unused;};
struct s3c2410_wdt;
struct watchdog_device {struct s3c2410_wdt *data;};
struct s3c2410_wdt {struct clk *src_clk;void *reg_base;unsigned int max_cnt;int lock;};
struct watchdog_ops {
 void *owner;int (*start)(struct watchdog_device *),(*stop)(struct watchdog_device *),(*ping)(struct watchdog_device *);
 int (*set_timeout)(struct watchdog_device *,unsigned int);
 int (*restart)(struct watchdog_device *,unsigned long,void *);
 unsigned int (*get_timeleft)(struct watchdog_device *);
};
static int s3c2410wdt_start(struct watchdog_device *d){return 0;}
static int s3c2410wdt_stop(struct watchdog_device *d){return 0;}
static int s3c2410wdt_keepalive(struct watchdog_device *d){return 0;}
static int s3c2410wdt_set_heartbeat(struct watchdog_device *d,unsigned int t){return 0;}
static int s3c2410wdt_restart(struct watchdog_device *d,unsigned long a,void *p){return 0;}
static unsigned int locked,reads,rate_reads;
static unsigned long rate=24576000;
static u32 registers[3];
static struct clk source_clock;
static void *watchdog_get_drvdata(struct watchdog_device *d){return d->data;}
static unsigned long clk_get_rate(struct clk *c){assert(c==&source_clock&&!locked);rate_reads++;return rate;}
#define spin_lock_irqsave(l,f) do{assert(!locked);locked=1;(f)=0;}while(0)
#define spin_unlock_irqrestore(l,f) do{assert(locked);locked=0;(void)(f);}while(0)
static u32 readl(void *p){
 unsigned int offset=(uintptr_t)p-(uintptr_t)registers;
 assert(locked&&(offset==0||offset==8));reads++;return registers[offset/4];
}
'''
suffix = r'''
static void check(struct watchdog_device *d,u32 control,u32 count,unsigned int expected,unsigned int expected_reads){
 registers[0]=control;registers[2]=count;locked=reads=rate_reads=0;
 assert(s3c2410wdt_zuma_ops.get_timeleft(d)==expected);
 assert(!locked&&reads==expected_reads&&rate_reads==(d->data->src_clk?1:0));
}
int main(void){
 struct s3c2410_wdt w={.src_clk=&source_clock,.reg_base=registers,.max_cnt=0xffff};
 struct watchdog_device d={.data=&w};
 assert(!s3c2410wdt_ops.get_timeleft&&s3c2410wdt_zuma_ops.get_timeleft);
 assert(s3c2410wdt_zuma_ops.start==s3c2410wdt_ops.start);
 assert(s3c2410wdt_zuma_ops.stop==s3c2410wdt_ops.stop);
 assert(s3c2410wdt_zuma_ops.ping==s3c2410wdt_ops.ping);
 check(&d,0x1af39,0xffaf,60,2);
 check(&d,0x1af39,0,0,2);check(&d,0x1af39,1,0,2);
 check(&d,0x1af39,0x10000,0,2);check(&d,0x1af39,0xffffffff,0,2);
 for(unsigned int p=1;p<=256;p++)for(unsigned int div=0;div<4;div++){
  u32 control=BIT(16)|BIT(5)|BIT(0)|((p-1)<<8)|(div<<3);
  u32 counts[]={1,0x8000,0xffaf,0xffff};
  for(unsigned int n=0;n<4;n++)check(&d,control,counts[n],(u64)counts[n]*p*(16<<div)/24576000,2);
 }
 unsigned int times[]={1,15,30,60,87};
 for(unsigned int n=0;n<5;n++){
  unsigned int divisor=(times[n]*192000+65534)/65535;
  unsigned int count=(times[n]*192000+divisor-1)/divisor;
  check(&d,BIT(16)|BIT(5)|BIT(0)|((divisor-1)<<8)|(3<<3),count,times[n],2);
 }
 check(&d,0x1af39&~BIT(5),0xffaf,0,2);check(&d,0x1af39&~BIT(0),0xffaf,0,2);
 check(&d,0x1af39|BIT(20),0xffaf,0,2);check(&d,0x1af39|BIT(2),0xffaf,0,2);
 unsigned long invalid[]={0,1,24000000,26000000};
 for(unsigned int n=0;n<4;n++){rate=invalid[n];check(&d,0x1af39,0xffaf,0,0);}rate=24576000;
 w.src_clk=NULL;check(&d,0x1af39,0xffaf,0,0);
 puts("Zuma actual timeleft: all256prescalers/fourdividers, timeouts and invalid states; only two locked MMIO reads, legacy ops unchanged");
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-timeleft-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    c.write_text(prefix + '\n' + match.group() + '\n' + '\n'.join(tables) + '\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

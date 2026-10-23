"""Run the unmodified one-shot C helper against scheduled MMIO/IRQ faults."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

root = Path(sys.argv[1]).resolve()
regmap_mode = "--regmap" in sys.argv[2:]
revision = "--revision" in sys.argv[2:] or regmap_mode
driver = root / "drivers/i2c/busses/i2c-exynos5.c"
header = driver.with_name("i2c-exynos5-shiba-id.h")
assert header.exists(), "RED: the dedicated one-shot helper does not exist"
raw = driver.read_text()
registers = raw[raw.index("/* Register Map */"):raw.index("enum i2c_type_exynos")]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
typedef int irqreturn_t;
#define __iomem
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_HSI2C11_ID_READ 1
#define CONFIG_SHIBA_HSI2C11_REGMAP_READ REGMAP_MODE
#define CONFIG_SHIBA_HSI2C11_REV_READ REVISION_MODE
#define I2C_M_RD 1
struct i2c_msg { u16 addr,flags,len;u8 *buf; };
static inline void might_sleep(void){}
enum { expected_len=REVISION_MODE?2:1, expected_reg=REVISION_MODE?4:2 };
#define BIT(n) (1U << (n))
#define GENMASK(h,l) ((~0U << (l)) & (~0U >> (31-(h))))
#define IRQ_HANDLED 1
#define IRQ_NONE 0
#define msecs_to_jiffies(n) (n)
#define time_before(a,b) ((long)((a)-(b)) < 0)
struct device { int dummy; };
struct i2c_adapter { int dummy; };
struct completion { bool done; };
struct zuma_hsi2c_xfer;
struct exynos5_i2c { struct i2c_adapter adap; struct zuma_hsi2c_xfer *zuma_xfer; void *regs; unsigned int irq; int lock; struct device *dev; };
typedef struct { int value; } atomic_t;
#define ATOMIC_INIT(n) {n}
static int atomic_cmpxchg(atomic_t *a,int old,int v){int r=a->value;if(r==old)a->value=v;return r;}
static void atomic_set(atomic_t *a,int n){a->value=n;}
struct cpumask { unsigned int bits; };
static struct cpumask online={0x1ff};
#define cpu_online_mask (&online)
static void cpumask_copy(struct cpumask *a,const struct cpumask *b){a->bits=b->bits;}
static void cpumask_clear_cpu(unsigned int n,struct cpumask *a){a->bits &= ~BIT(n);}
static bool cpumask_empty(const struct cpumask *a){return !a->bits;}
static unsigned long jiffies;
static u32 mmio[0xc0/4];
static struct device device;
static struct exynos5_i2c bus={.regs=mmio,.irq=87,.dev=&device};
enum scenario { NORMAL, PID79, BAD_PID, TX_TIMEOUT, RX_TIMEOUT,
 RX_BYTE_FIRST, RX_DONE_FIRST, RX_NO_DONE, RX_NO_BYTE, ERROR_IRQ,
 RX_OVERFLOW, TX_NOT_EMPTY, AFFINITY_FAIL, CPU8_ONLY, INITIAL_BUSY,
 INITIAL_TENBIT, INITIAL_FIFO, INITIAL_RUN, INITIAL_IRQ, RESET_FAIL,
 RESET_READBACK, STOP_STUCK, LATE_IRQ, RX_DEADLINE, ENABLE_READBACK,
 INITIAL_IE, INITIAL_HS, INITIAL_MANUAL, INITIAL_TIMEOUT, RESET_CONF,
 TX_STATE_STUCK, RX_STATE_STUCK, TICK_RACE, MASKED_TX_EMPTY, ONLY_TX_EMPTY,
 RX_FIFO_SHRINK, REV_ZERO, REV_FFFF, RX_HIGH_BITS, RX_SPLIT_BEFORE_DONE,
 RX_DONE_BEFORE_SPLIT, RX_DONE_BETWEEN, RX_PARTIAL, RX_PARTIAL_DONE,
 RX_POP_DEADLINE, RX_EXCESS_AFTER_POP, RX_EXCESS_LATER, RX_EMPTY_MISMATCH,
 RX_LEVEL_MISMATCH, RX_EMPTY_IRQ, RX_ZERO_STATUS, REGMAP_CLIENT_FAIL, REGMAP_INIT_FAIL, REGMAP_READ_FAIL };
static enum scenario scenario;
static unsigned int fault_phase, error_bits, starts, tx_writes, rx_reads;
static unsigned int syncs, affinity_calls, resets, cases, io_calls;
static unsigned int race_reads;
static bool synchronized, cleaned;
static u8 pid;
static u16 payload;
static unsigned long observed_jiffies(void){
 if(scenario==TICK_RACE && starts==2){
  if(race_reads==0)jiffies+=99;
  else if(race_reads==1)jiffies+=2;
  race_reads++;
 }
 return jiffies;
}
static void (*scheduled_irq)(void);
#define spin_lock(l) do { assert(*(l)==0);*(l)=1; } while(0)
#define spin_unlock(l) do { assert(*(l)==1);*(l)=0; } while(0)
#define spin_lock_irqsave(l,f) do { (f)=0;spin_lock(l); } while(0)
#define spin_unlock_irqrestore(l,f) do { (void)(f);spin_unlock(l); } while(0)
static void reinit_completion(struct completion *c){assert(!bus.lock);c->done=false;}
static void complete(struct completion *c){assert(bus.lock);c->done=true;}
static u32 readl(void *p){
 unsigned int off=(unsigned char *)p-(unsigned char *)mmio;
 assert(off<0xc0 && !(off&3));io_calls++;
 if(off==0x20 && scenario==ENABLE_READBACK && tx_writes && !cleaned)return mmio[off/4]^0x80;
 if(off==0x38){
  u32 count=mmio[0x30/4]>>16&0x7f;assert(count && rx_reads<expected_len);
  u32 value=(payload>>(rx_reads*8))&0xff;rx_reads++;count--;
  mmio[0x30/4]=(count?count<<16:0x01000000)|0x100;
  if(scenario==RX_FIFO_SHRINK && rx_reads==1)mmio[0x30/4]=0x01000100;
  if(scenario==RX_POP_DEADLINE && rx_reads==1)jiffies+=100;
  if(scenario==RX_EXCESS_AFTER_POP && rx_reads==expected_len)mmio[0x30/4]=0x00010100;
  if(scenario==RX_HIGH_BITS)value|=0xa5ffff00;
  return value;
 }
 assert(off!=0x34);
 return mmio[off/4];
}
static void writel(u32 v,void *p){
 unsigned int off=(unsigned char *)p-(unsigned char *)mmio;
 assert(off<0xc0 && !(off&3) && off!=0x4c);io_calls++;
 if(off==0x34){assert(v==expected_reg && starts==0);tx_writes++;mmio[0x30/4]=0x01000001;}
 if(off==0x44 && (v&BIT(31))){
  assert(affinity_calls==1 && bus.lock && !cleaned);
  assert((v&0xffff)==(starts?expected_len:1) && !!(v&BIT(16))==!!starts);
  assert(!!(v&BIT(17))==!!starts);
  assert(mmio[0x70/4]==0x07a09400);
  assert(mmio[0x04/4]==0x00010013);
  assert(mmio[0]==(starts?0x48:0x88));
  assert(tx_writes==1 && starts<2);starts++;
 }
 if(off==0x24)mmio[off/4]&=~v;else mmio[off/4]=v;
}
static void zuma_hsi2c_mask(struct exynos5_i2c *i){writel(0,i->regs+0x20);readl(i->regs+0x20);}
static void exynos5_i2c_clr_pend_irq(struct exynos5_i2c *i){u32 v=readl(i->regs+0x24);writel(v,i->regs+0x24);}
static void synchronize_irq(unsigned int irq){
 assert(irq==87 && !bus.lock && mmio[0x20/4]==0);syncs++;synchronized=true;
 if(scenario==LATE_IRQ && starts && scheduled_irq){scheduled_irq();scheduled_irq=NULL;}
}
static int irq_set_affinity(unsigned int irq,const struct cpumask *mask){
 assert(irq==87 && mask->bits==0xff && mmio[0x20/4]==0);affinity_calls++;
 return scenario==AFFINITY_FAIL?-EIO:0;
}
static int exynos5_i2c_reset(struct exynos5_i2c *i){
 assert(i==&bus && synchronized && !bus.lock && mmio[0x20/4]==0);resets++;cleaned=true;
 if(scenario==RESET_FAIL)return -EIO;
 mmio[0]=scenario==RESET_READBACK?9:8;mmio[0x24/4]=0;
 mmio[0x30/4]=0x01000100;mmio[0x44/4]=0x00030001;mmio[0x50/4]=0x00080001;
 if(scenario==RESET_CONF)mmio[0x40/4]|=BIT(30);
 return 0;
}
static void usleep_range(unsigned int lo,unsigned int hi){assert(lo<=hi);jiffies++;assert(jiffies<1000);}
static unsigned long wait_for_completion_timeout(struct completion *,unsigned long);
static void log_message(const char *s,...) __attribute__((format(printf,1,2)));
static void log_message(const char *s,...){(void)s;}
#define dev_info(d,...) do{(void)(d);log_message(__VA_ARGS__);}while(0)
#define dev_err(d,...) do{(void)(d);log_message(__VA_ARGS__);}while(0)
'''
regmap_stubs = r'''
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define REGCACHE_NONE 0
struct i2c_client { struct device dev;struct i2c_adapter *adapter;u16 addr; };
struct regmap { int dummy; };
struct regmap_config { int reg_bits,val_bits,max_register,cache_type;size_t max_raw_read;bool (*writeable_reg)(struct device *,unsigned int);bool (*readable_reg)(struct device *,unsigned int); };
static struct i2c_client client;
static struct regmap map;
static unsigned int client_calls,map_calls,raw_calls,map_exits,client_exits;
static bool client_live,map_live;
static struct i2c_client *i2c_new_dummy_device(struct i2c_adapter *adap,u16 addr){
 assert(adap==&bus.adap&&addr==0x25&&!client_live&&!map_live);client_calls++;
 if(scenario==REGMAP_CLIENT_FAIL)return ERR_PTR(-EBUSY);
 client=(struct i2c_client){.adapter=adap,.addr=addr};client_live=true;return &client;
}
static void i2c_unregister_device(struct i2c_client *c){assert(c==&client&&client_live&&!map_live);client_live=false;client_exits++;}
static struct regmap *regmap_init_i2c(struct i2c_client *c,const struct regmap_config *config){
 assert(c==&client&&client_live&&!map_live);map_calls++;
 assert(config->reg_bits==8&&config->val_bits==8&&config->max_register==5&&config->max_raw_read==0&&config->cache_type==REGCACHE_NONE);
 for(unsigned int reg=0;reg<256;reg++){
  assert(config->readable_reg(&c->dev,reg)==(reg==4||reg==5));
  assert(!config->writeable_reg(&c->dev,reg));
 }
 if(scenario==REGMAP_INIT_FAIL)return ERR_PTR(-ENOMEM);
 map_live=true;return &map;
}
static int regmap_raw_read(struct regmap *,unsigned int,void *,size_t);
static void regmap_exit(struct regmap *m){assert(m==&map&&client_live&&map_live);map_live=false;map_exits++;}
'''
suffix = r'''
static int regmap_raw_read(struct regmap *m,unsigned int reg,void *data,size_t length){
 assert(m==&map&&map_live&&client_live&&reg==4&&length==2);raw_calls++;
 if(scenario==REGMAP_READ_FAIL)return -EIO;
 u8 pointer=reg;struct i2c_msg msgs[2]={{0x25,0,1,&pointer},{0x25,I2C_M_RD,length,data}};
 return zuma_hsi2c_transfer(bus.zuma_xfer,msgs,2);
}

static struct zuma_hsi2c_xfer engine;
static struct shiba_hsi2c_id id;
static void deliver(u32 status,unsigned int count){
 if(scenario==MASKED_TX_EMPTY)status|=BIT(0);
 if(scenario==ONLY_TX_EMPTY)status=BIT(0);
 mmio[0x24/4]=status;mmio[0x30/4]=(count?count<<16:0x01000000)|0x100;
 if(scenario==TX_NOT_EMPTY && starts==1)mmio[0x30/4]=0x01000001;
 mmio[0x44/4]&=~BIT(31);
 if(scenario==STOP_STUCK && starts==2)mmio[0x50/4]|=BIT(17);
 if((scenario==TX_STATE_STUCK && starts==1)||(scenario==RX_STATE_STUCK && starts==2))mmio[0x50/4]=(mmio[0x50/4]&~0xfU)|0xd;
 if(starts==2 && scenario==RX_EMPTY_MISMATCH)mmio[0x30/4]|=BIT(24);
 if(starts==2 && scenario==RX_LEVEL_MISMATCH)mmio[0x30/4]&=~BIT(24);
 unsigned int before=io_calls;
 zuma_hsi2c_xfer_irq(87,id.xfer);
 assert(io_calls-before<=12);
}
static void late_irq(void){deliver(BIT(7),false);}
static unsigned long wait_for_completion_timeout(struct completion *c,unsigned long timeout){
 assert(!bus.lock && timeout>0 && timeout<=100 && starts);
 unsigned int phase=starts-1;
 jiffies++;
 if(scenario==RX_DEADLINE && phase){jiffies=id.xfer->deadline;deliver(BIT(7)|BIT(1),true);return 1;}
 if((scenario==TX_TIMEOUT && !phase)||(scenario==RX_TIMEOUT && phase))goto timeout;
 if(scenario==ERROR_IRQ && phase==fault_phase){deliver(BIT(7)|error_bits,!!phase);goto done;}
 if(scenario==TX_NOT_EMPTY && !phase){deliver(BIT(7),false);goto done;}
 if(phase){
  if(scenario==RX_OVERFLOW){deliver(BIT(7)|BIT(1),expected_len+1);goto done;}
  if(scenario==RX_BYTE_FIRST||scenario==RX_NO_DONE){deliver(BIT(1),scenario==RX_NO_DONE?expected_len:1);assert(!c->done);if(scenario==RX_NO_DONE)goto timeout;deliver(BIT(7),expected_len-1);goto done;}
  if(scenario==RX_DONE_FIRST||scenario==RX_NO_BYTE){deliver(BIT(7),0);assert(!c->done);if(scenario==RX_NO_BYTE)goto timeout;deliver(BIT(1),expected_len);goto done;}
  if(scenario==RX_SPLIT_BEFORE_DONE){deliver(BIT(1),1);assert(!c->done);deliver(BIT(1),1);assert(!c->done);deliver(BIT(7),0);goto done;}
  if(scenario==RX_DONE_BEFORE_SPLIT){deliver(BIT(7),0);assert(!c->done);deliver(BIT(1),1);assert(!c->done);deliver(BIT(1),1);goto done;}
  if(scenario==RX_DONE_BETWEEN){deliver(BIT(1),1);assert(!c->done);deliver(BIT(7),0);assert(!c->done);deliver(BIT(1),1);goto done;}
  if(scenario==RX_PARTIAL||scenario==RX_PARTIAL_DONE){deliver(BIT(1)|(scenario==RX_PARTIAL_DONE?BIT(7):0),1);assert(!c->done);goto timeout;}
  if(scenario==RX_EXCESS_LATER){deliver(BIT(1),expected_len);assert(!c->done);deliver(BIT(7)|BIT(1),1);goto done;}
  if(scenario==RX_LEVEL_MISMATCH){deliver(BIT(7),0);goto done;}
  if(scenario==RX_ZERO_STATUS){deliver(0,expected_len);goto done;}
  if(scenario==RX_EMPTY_IRQ){deliver(BIT(6),0);assert(!c->done);}
  deliver(BIT(7)|BIT(1),expected_len);
 }else deliver(BIT(7),false);
 done:
 if(scenario==LATE_IRQ && phase==1)scheduled_irq=late_irq;
 if(c->done)return timeout-1;
 timeout:jiffies+=timeout;return 0;
}
static int run(enum scenario sc,unsigned int phase,unsigned int bits){
 scenario=sc;fault_phase=phase;error_bits=bits;starts=tx_writes=rx_reads=0;
 syncs=affinity_calls=resets=io_calls=race_reads=0;synchronized=cleaned=false;scheduled_irq=NULL;
 jiffies=0;pid=sc==PID79?0x79:sc==BAD_PID?0xff:0x59;online.bits=sc==CPU8_ONLY?0x100:0x1ff;
 payload=REVISION_MODE?(sc==REV_ZERO?0:sc==REV_FFFF?0xffff:0x3412):pid;
 memset(mmio,0,sizeof(mmio));memset(&id,0,sizeof(id));bus.lock=0;memset(&engine,0,sizeof(engine));id.xfer=&engine;id.xfer->i2c=&bus;bus.zuma_xfer=&engine;
 client_calls=map_calls=raw_calls=map_exits=client_exits=0;client_live=map_live=false;
 mmio[0]=8;mmio[0x30/4]=0x01000100;mmio[0x40/4]=0x980110ff;
 mmio[0x44/4]=0x000300ff;mmio[0x50/4]=0x00080001;mmio[0x70/4]=0x00a00000;
 mmio[0x60/4]=0x01f0ff00;mmio[0x64/4]=0x030003e0;mmio[0x68/4]=0x003e0000;
 if(sc==INITIAL_BUSY)mmio[0x50/4]|=BIT(17);
 if(sc==INITIAL_TENBIT)mmio[0x40/4]|=BIT(30);
 if(sc==INITIAL_FIFO)mmio[0x30/4]=0x00010100;
 if(sc==INITIAL_RUN)mmio[0x44/4]|=BIT(31);
 if(sc==INITIAL_IRQ)mmio[0x24/4]=BIT(7);
 if(sc==INITIAL_IE)mmio[0x20/4]=BIT(7);
 if(sc==INITIAL_HS)mmio[0x40/4]|=BIT(29);
 if(sc==INITIAL_MANUAL)mmio[0x40/4]&=~BIT(31);
 if(sc==INITIAL_TIMEOUT)mmio[0x48/4]=BIT(31);
 atomic_set(&shiba_hsi2c_id_attempted,0);
 int ret=shiba_hsi2c_read_identity(&id);
 if(REGMAP_MODE){
  assert(client_calls==1&&!client_live&&!map_live);
  assert(map_calls==(sc!=REGMAP_CLIENT_FAIL));
  assert(raw_calls==(sc!=REGMAP_CLIENT_FAIL&&sc!=REGMAP_INIT_FAIL));
  assert(client_exits==(sc!=REGMAP_CLIENT_FAIL));
  assert(map_exits==(sc!=REGMAP_CLIENT_FAIL&&sc!=REGMAP_INIT_FAIL));
 }else assert(!client_calls&&!map_calls&&!raw_calls&&!client_exits&&!map_exits);
 assert(!id.xfer->active && !bus.lock && mmio[0x20/4]==0);
 assert(tx_writes<=1 && rx_reads<=expected_len && starts<=2);
 if(starts)assert(resets==1 && synchronized);
 if(sc==NORMAL||sc==PID79||sc==RX_BYTE_FIRST||sc==RX_DONE_FIRST||
    sc==REV_ZERO||sc==REV_FFFF||sc==RX_HIGH_BITS||sc==RX_SPLIT_BEFORE_DONE||
    sc==RX_DONE_BEFORE_SPLIT||sc==RX_DONE_BETWEEN||sc==RX_EMPTY_IRQ){
  assert(ret==0 && starts==2 && tx_writes==1 && rx_reads==expected_len && id.value==payload);
  assert(id.xfer->phases[0].irqs==1 && id.xfer->phases[1].irqs>=1 && !id.xfer->idle_irqs);
 }
 unsigned int before=io_calls,aff_before=affinity_calls;
 assert(zuma_hsi2c_xfer_irq(88,id.xfer)==IRQ_NONE && io_calls==before);
 struct shiba_hsi2c_id second={.xfer=&engine};
 assert(shiba_hsi2c_read_identity(&second)==-EALREADY && io_calls==before && affinity_calls==aff_before);
 cases++;return ret;
}
int main(void){
 assert(run(NORMAL,0,0)==0);
 if(REGMAP_MODE){
  assert(run(REGMAP_CLIENT_FAIL,0,0)==-EBUSY&&starts==0);
  assert(run(REGMAP_INIT_FAIL,0,0)==-ENOMEM&&starts==0);
  assert(run(REGMAP_READ_FAIL,0,0)==-EIO&&starts==0);
 }
 if(!REVISION_MODE){assert(run(PID79,0,0)==0);assert(run(BAD_PID,0,0)==-ENODEV);}
 assert(run(RX_BYTE_FIRST,0,0)==0);assert(run(RX_DONE_FIRST,0,0)==0);
 assert(run(TX_TIMEOUT,0,0)==-ETIMEDOUT && starts==1);
 assert(run(RX_TIMEOUT,0,0)==-ETIMEDOUT && starts==2);
 assert(run(RX_NO_DONE,0,0)==-ETIMEDOUT);assert(run(RX_NO_BYTE,0,0)==-ETIMEDOUT);
 for(unsigned int phase=0;phase<2;phase++)for(unsigned int bit=2;bit<12;bit++){
  if(bit==6||bit==7)continue;
  int expected=bit==11?-ETIMEDOUT:bit==8?-EAGAIN:(bit==9||bit==10)?-ENXIO:-EIO;
  assert(run(ERROR_IRQ,phase,BIT(bit))==expected);
  assert(rx_reads==0 && starts==phase+1);
 }
 assert(run(RX_OVERFLOW,0,0)==-EIO && rx_reads==0);
 assert(run(TX_NOT_EMPTY,0,0)==-EIO && starts==1);
 assert(run(AFFINITY_FAIL,0,0)<0 && starts==0);assert(run(CPU8_ONLY,0,0)<0 && starts==0);
 assert(run(INITIAL_BUSY,0,0)<0 && starts==0);assert(run(INITIAL_TENBIT,0,0)<0 && starts==0);
 assert(run(INITIAL_FIFO,0,0)<0 && starts==0);assert(run(INITIAL_RUN,0,0)<0 && starts==0);
 assert(run(INITIAL_IRQ,0,0)<0 && starts==0);
 assert(run(RESET_FAIL,0,0)==-EIO);assert(run(RESET_READBACK,0,0)==-EIO);
 assert(run(STOP_STUCK,0,0)==-ETIMEDOUT && jiffies<=102);
 assert(run(LATE_IRQ,0,0)<0);
 assert(run(RX_DEADLINE,0,0)==-ETIMEDOUT && rx_reads==0);
 assert(run(ENABLE_READBACK,0,0)==-EIO && starts==0);
 assert(run(INITIAL_IE,0,0)==-EIO && starts==0);
 assert(run(INITIAL_HS,0,0)==-EIO && starts==0);
 assert(run(INITIAL_MANUAL,0,0)==-EIO && starts==0);
 assert(run(INITIAL_TIMEOUT,0,0)==-EIO && starts==0);
 assert(run(RESET_CONF,0,0)==-EIO);
 assert(run(TX_STATE_STUCK,0,0)==-ETIMEDOUT && starts==1);
 assert(run(RX_STATE_STUCK,0,0)==-ETIMEDOUT && starts==2);
 assert(run(TICK_RACE,0,0)==-ETIMEDOUT && rx_reads==0);
 assert(run(MASKED_TX_EMPTY,0,0)==0 && rx_reads==expected_len);
 assert(run(ONLY_TX_EMPTY,0,0)==-EIO && starts==1 && rx_reads==0);
 assert(run(RX_HIGH_BITS,0,0)==0);
 assert(run(RX_EXCESS_AFTER_POP,0,0)==-EIO && rx_reads==expected_len);
 assert(run(RX_EXCESS_LATER,0,0)==-EIO && rx_reads==expected_len);
 assert(run(RX_EMPTY_MISMATCH,0,0)==-EIO && rx_reads==0);
 assert(run(RX_LEVEL_MISMATCH,0,0)==-EIO && rx_reads==0);
 assert(run(RX_ZERO_STATUS,0,0)==-EIO && rx_reads==0);
 assert(run(RX_EMPTY_IRQ,0,0)==0);
 if(REVISION_MODE){
  assert(run(REV_ZERO,0,0)==0);assert(run(REV_FFFF,0,0)==0);
  assert(run(RX_FIFO_SHRINK,0,0)==-ETIMEDOUT && rx_reads==1);
  assert(run(RX_SPLIT_BEFORE_DONE,0,0)==0);assert(run(RX_DONE_BEFORE_SPLIT,0,0)==0);
  assert(run(RX_DONE_BETWEEN,0,0)==0);
  assert(run(RX_PARTIAL,0,0)==-ETIMEDOUT && rx_reads==1);
  assert(run(RX_PARTIAL_DONE,0,0)==-ETIMEDOUT && rx_reads==1);
  assert(run(RX_POP_DEADLINE,0,0)==-ETIMEDOUT && rx_reads==1);
 }
 printf("%u actual-C %s one-shot/IRQ/FIFO/deadline/failure cases passed\n",cases,REGMAP_MODE?"regmap revision (regmap lifecycle mocked)":REVISION_MODE?"revision":"PID");
}
'''
with tempfile.TemporaryDirectory(prefix="shiba-id-read-") as d:
    q = Path(d)
    (q / "linux").mkdir()
    for name in ["atomic.h", "cpumask.h", "irq.h", "jiffies.h", "regmap.h"]:
        (q / "linux" / name).write_text("")
    source = f"#define REVISION_MODE {int(revision)}\n#define REGMAP_MODE {int(regmap_mode)}\n" + prefix + registers + regmap_stubs + '\n#define jiffies observed_jiffies()\n#include "' + str(header) + '"\n#undef jiffies\n' + suffix
    (q / "test.c").write_text(source)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-parameter", "-I", str(q), str(q / "test.c"), "-o", str(q / "test")], check=True)
    subprocess.run([str(q / "test")], check=True, timeout=5)

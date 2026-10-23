"""Exercise the real bounded transport against scheduled MMIO and IRQ events."""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1]).resolve()
header = root / 'drivers/i2c/busses/i2c-exynos5-zuma-xfer.h'
assert header.exists(), 'RED: reusable Zuma message transport is missing'
driver = header.with_name('i2c-exynos5.c').read_text()
registers = driver[driver.index('/* Register Map */'):driver.index('enum i2c_type_exynos')]
prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
typedef int irqreturn_t;
#define __iomem
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) ((~0U<<(l))&(~0U>>(31-(h))))
#define I2C_M_RD 1
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define msecs_to_jiffies(n) (n)
#define time_before(a,b) ((long)((a)-(b))<0)
struct i2c_msg { u16 addr,flags,len;u8 *buf; };
struct completion { bool done; };
struct exynos5_i2c { void *regs;unsigned int irq;int lock; };
static u32 mmio[0xc0/4];
static struct exynos5_i2c bus={mmio,87,0};
static unsigned int io_calls;
static unsigned long jiffies;
static unsigned int starts,tx_count,rx_count,resets,affinity_calls,syncs;
static struct i2c_msg *expected_msgs;
static unsigned int expected_num;
enum fault { NONE, RESET_TIMEOUT, NACK, PRELOAD_FULL, PRELOAD_LOST,
 PRELOAD_DEADLINE, READ_TIMEOUT, REENTER, FINAL_FULL };
static enum fault fault;
static void (*on_sync)(void),(*on_reset)(void);
struct cpumask { unsigned int bits; };
static struct cpumask online={0x1ff};
#define cpu_online_mask (&online)
static inline void cpumask_copy(struct cpumask *a,const struct cpumask *b){a->bits=b->bits;}
static inline void cpumask_clear_cpu(unsigned int n,struct cpumask *a){a->bits&=~BIT(n);}
static inline bool cpumask_empty(const struct cpumask *a){return !a->bits;}
#define spin_lock(l) do{assert(!*(l));*(l)=1;}while(0)
#define spin_unlock(l) do{assert(*(l));*(l)=0;}while(0)
#define spin_lock_irqsave(l,f) do{(f)=0;spin_lock(l);}while(0)
#define spin_unlock_irqrestore(l,f) do{(void)(f);spin_unlock(l);}while(0)
static inline void might_sleep(void){assert(!bus.lock);}
static inline void reinit_completion(struct completion *c){assert(!bus.lock);c->done=false;}
static inline void complete(struct completion *c){assert(bus.lock);c->done=true;}
static inline u32 readl(void *p){
 unsigned int off=(unsigned char *)p-(unsigned char *)mmio;assert(off<0xc0&&!(off&3));io_calls++;
 if(off==0x30&&mmio[0]==0x88&&!starts){
  if(fault==PRELOAD_FULL&&tx_count+1==expected_msgs[0].len)return mmio[off/4]|BIT(7);
  if(fault==PRELOAD_LOST&&tx_count)return mmio[off/4]-1;
 }
 if(off==0x38){
  unsigned int count=mmio[0x30/4]>>16&0x7f;assert(count&&starts&&rx_count<expected_msgs[starts-1].len);
  count--;mmio[0x30/4]=(count?count<<16:0x01000000)|0x100;
  return 0xa5ffff00|((rx_count++*17+0x12)&0xff);
 }
 assert(off!=0x34);return mmio[off/4];
}
static inline void writel(u32 v,void *p){
 unsigned int off=(unsigned char *)p-(unsigned char *)mmio;assert(off<0xc0&&!(off&3)&&off!=0x4c);io_calls++;
 if(off==0x34){
  unsigned int level=mmio[0x30/4]&0x7f;assert(level<16&&!(mmio[0x30/4]&BIT(7)));
  assert(v==expected_msgs[starts].buf[tx_count++]);level++;
  mmio[0x30/4]=0x01000000|level|(level==16?0x80:0);
  if(fault==FINAL_FULL&&tx_count==expected_msgs[0].len)mmio[0x30/4]|=BIT(7);
  if(fault==PRELOAD_DEADLINE&&tx_count==1)jiffies+=100;
 }
 if(off==0x44&&(v&BIT(31))){
  struct i2c_msg *msg=&expected_msgs[starts];assert(bus.lock&&starts<expected_num&&affinity_calls==1);
  assert((v&0xffff)==msg->len&&!!(v&BIT(16))==!!(msg->flags&I2C_M_RD));
  assert(!!(v&BIT(17))==(starts==expected_num-1));starts++;
  assert(((mmio[0x70/4]>>10)&0x3ff)==msg->addr);
  assert((mmio[0x70/4]&0xfff00000)==0x07a00000);
 }
 if(off==0x24)mmio[off/4]&=~v;else mmio[off/4]=v;
}
static inline void zuma_hsi2c_mask(struct exynos5_i2c *i){writel(0,i->regs+0x20);readl(i->regs+0x20);}
static inline void exynos5_i2c_clr_pend_irq(struct exynos5_i2c *i){u32 v=readl(i->regs+0x24);writel(v,i->regs+0x24);}
static inline void synchronize_irq(unsigned int irq){assert(irq==87&&!bus.lock&&!mmio[0x20/4]);syncs++;if(on_sync){void (*fn)(void)=on_sync;on_sync=NULL;fn();}}
static inline int irq_set_affinity(unsigned int irq,const struct cpumask *mask){assert(irq==87&&mask->bits==0xff&&!mmio[0x20/4]);affinity_calls++;return 0;}
static inline int exynos5_i2c_reset(struct exynos5_i2c *i){
 assert(i==&bus&&!bus.lock&&syncs&&!mmio[0x20/4]);resets++;
 if(fault==RESET_TIMEOUT)return -ETIMEDOUT;
 mmio[0]=8;mmio[0x24/4]=0;mmio[0x30/4]=0x01000100;mmio[0x44/4]=0x30001;mmio[0x50/4]=0x80001;
 if(on_reset){void (*fn)(void)=on_reset;on_reset=NULL;fn();}
 return 0;
}
static inline void usleep_range(unsigned int lo,unsigned int hi){assert(lo<=hi);jiffies++;assert(jiffies<1000);}
static inline unsigned long wait_for_completion_timeout(struct completion *,unsigned long);
'''
suffix = r'''
static struct zuma_hsi2c_xfer *running;
static void late_irq(void){mmio[0x24/4]=BIT(7)|BIT(1);mmio[0x30/4]=0x00010100;zuma_hsi2c_xfer_irq(87,running);}
static inline unsigned long wait_for_completion_timeout(struct completion *c,unsigned long timeout){
 assert(!bus.lock&&timeout&&timeout<=100&&starts);jiffies++;
 struct i2c_msg *msg=&expected_msgs[starts-1];unsigned int remaining=msg->flags&I2C_M_RD?msg->len:0;
 if(fault==REENTER){unsigned int before=io_calls;assert(zuma_hsi2c_transfer(running,expected_msgs,expected_num)==-EBUSY&&io_calls==before&&running->busy);}
 if(fault==NACK){mmio[0x24/4]=BIT(7)|BIT(9);zuma_hsi2c_xfer_irq(87,running);assert(c->done);return timeout-1;}
 if(fault==READ_TIMEOUT&&(msg->flags&I2C_M_RD)){
  mmio[0x24/4]=BIT(1);mmio[0x30/4]=0x00010100;zuma_hsi2c_xfer_irq(87,running);assert(!c->done);
  jiffies+=timeout;on_sync=late_irq;return 0;
 }
 do{
  unsigned int count=remaining>16?16:remaining;remaining-=count;
  mmio[0x24/4]=(!remaining?BIT(7):0)|(count?BIT(1):0);
  mmio[0x30/4]=(count?count<<16:0x01000000)|0x100;mmio[0x44/4]&=~BIT(31);
  zuma_hsi2c_xfer_irq(87,running);
  if(remaining)assert(!c->done);
 }while(remaining);
 assert(c->done);return timeout-1;
}
static void prepare(struct zuma_hsi2c_xfer *x,struct i2c_msg *msgs,unsigned int num){
 running=x;memset(mmio,0,sizeof(mmio));bus.lock=0;fault=NONE;on_sync=on_reset=NULL;
 jiffies=starts=tx_count=rx_count=resets=affinity_calls=syncs=0;expected_msgs=msgs;expected_num=num;
 mmio[0]=8;mmio[0x30/4]=0x01000100;mmio[0x40/4]=0x980110ff;mmio[0x44/4]=0x300ff;
 mmio[0x50/4]=0x80001;mmio[0x60/4]=0x01f0ff00;mmio[0x64/4]=0x030003e0;mmio[0x68/4]=0x003e0000;
 mmio[0x70/4]=0x00a00000;
}
static void setup(struct zuma_hsi2c_xfer *x,struct i2c_msg *msgs,unsigned int num){
 memset(x,0,sizeof(*x));x->i2c=&bus;prepare(x,msgs,num);
}
static void retired(struct zuma_hsi2c_xfer *x){
 assert(!x->busy&&!x->active&&!x->msg&&!bus.lock&&!mmio[0x20/4]);
 unsigned int before=io_calls;assert(zuma_hsi2c_xfer_irq(88,x)==IRQ_NONE&&io_calls==before);
}
int main(void){
 assert(online.bits==0x1ff);
 struct zuma_hsi2c_xfer x={.i2c=&bus};u8 byte=4,buf[65]={0};
 struct i2c_msg msgs[3]={{0x25,0,1,&byte},{0x25,I2C_M_RD,2,buf},{0x25,0,1,&byte}};
 assert(zuma_hsi2c_transfer(&x,NULL,1)==-EINVAL);
 assert(zuma_hsi2c_transfer(NULL,msgs,2)==-EINVAL);
 assert(zuma_hsi2c_transfer(&x,msgs,0)==-EINVAL);
 assert(zuma_hsi2c_transfer(&x,msgs,-1)==-EINVAL);
 assert(zuma_hsi2c_transfer(&x,msgs,3)==-EOPNOTSUPP);
 for(unsigned int n=0;n<2;n++){
  struct i2c_msg saved=msgs[n];
  msgs[n].buf=NULL;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EINVAL);msgs[n]=saved;
  msgs[n].len=0;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EINVAL);msgs[n]=saved;
  msgs[n].len=65;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);msgs[n]=saved;
  if(!n){msgs[n].len=17;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);msgs[n]=saved;}
  for(unsigned int bit=1;bit<16;bit++){
   msgs[n].flags|=1U<<bit;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);msgs[n]=saved;
  }
  for(unsigned int addr=0;addr<0x400;addr++){
   if(addr>=8&&addr<=0x77)continue;
   msgs[n].addr=addr;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);msgs[n]=saved;
  }
 }
 msgs[1].addr=0x3e;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);msgs[1].addr=0x25;
 msgs[0].flags=I2C_M_RD;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);msgs[0].flags=0;
 msgs[1].flags=0;assert(zuma_hsi2c_transfer(&x,msgs,2)==-EOPNOTSUPP);
 assert(io_calls==0&&!bus.lock);
 puts("bounded vector validation passed with zero MMIO");
 msgs[1].flags=I2C_M_RD;setup(&x,msgs,2);
 assert(zuma_hsi2c_transfer(&x,msgs,2)==0);
 assert(starts==2&&tx_count==1&&rx_count==2&&resets==1&&affinity_calls==1);
 assert(buf[0]==0x12&&buf[1]==0x23);
 puts("actual-C combined pointer/RX2 transport passed");
 setup(&x,msgs,2);fault=RESET_TIMEOUT;
 assert(zuma_hsi2c_transfer(&x,msgs,2)==-ETIMEDOUT);
 assert(x.poisoned&&x.reset_result==-ETIMEDOUT&&!x.busy&&!x.active&&!x.msg);
 unsigned int before=io_calls;
 assert(zuma_hsi2c_transfer(&x,msgs,2)==-EIO&&io_calls==before);
 puts("reset errno and permanent poison passed");
 u8 tx[16],rx[66];for(unsigned int i=0;i<16;i++)tx[i]=i*7;
 unsigned int shapes=0;
 for(unsigned int len=1;len<=16;len++){
  struct i2c_msg msg={0x3e,0,len,tx};setup(&x,&msg,1);
  assert(zuma_hsi2c_transfer(&x,&msg,1)==0&&starts==1&&tx_count==len&&resets==1);retired(&x);shapes++;
 }
 for(unsigned int len=1;len<=64;len++){
  memset(rx,0xa5,sizeof(rx));struct i2c_msg msg={0x77,I2C_M_RD,len,rx+1};prepare(&x,&msg,1);
  assert(zuma_hsi2c_transfer(&x,&msg,1)==0&&starts==1&&rx_count==len&&resets==1);retired(&x);
  assert(rx[0]==0xa5&&rx[len+1]==0xa5);
  for(unsigned int i=0;i<len;i++)assert(rx[i+1]==((i*17+0x12)&0xff));
  shapes++;
 }
 unsigned int tx_lengths[]={1,2,15,16},rx_lengths[]={1,2,15,16,17,32,63,64};
 for(unsigned int t=0;t<4;t++)for(unsigned int r=0;r<8;r++){
  struct i2c_msg pair[2]={{0x08,0,tx_lengths[t],tx},{0x08,I2C_M_RD,rx_lengths[r],rx+1}};
  memset(rx,0xa5,sizeof(rx));prepare(&x,pair,2);
  assert(zuma_hsi2c_transfer(&x,pair,2)==0&&starts==2&&tx_count==tx_lengths[t]&&rx_count==rx_lengths[r]);
  retired(&x);assert(rx[0]==0xa5&&rx[rx_lengths[r]+1]==0xa5);shapes++;
 }
 struct i2c_msg pair[2]={{0x25,0,16,tx},{0x25,I2C_M_RD,64,rx+1}};
 for(enum fault f=PRELOAD_FULL;f<=PRELOAD_DEADLINE;f++){
  setup(&x,pair,2);fault=f;int expected=f==PRELOAD_DEADLINE?-ETIMEDOUT:-EIO;
  assert(zuma_hsi2c_transfer(&x,pair,2)==expected&&starts==0&&resets==1);retired(&x);
  assert(tx_count==(f==PRELOAD_FULL?15:1));
 }
 setup(&x,pair,2);fault=NACK;
 assert(zuma_hsi2c_transfer(&x,pair,2)==-ENXIO&&!x.poisoned&&starts==1&&resets==1);retired(&x);
 prepare(&x,pair,2);assert(zuma_hsi2c_transfer(&x,pair,2)==0);retired(&x);
 setup(&x,pair,2);fault=REENTER;assert(zuma_hsi2c_transfer(&x,pair,2)==0);retired(&x);
 setup(&x,pair,2);memset(rx,0xa5,sizeof(rx));fault=READ_TIMEOUT;
 assert(zuma_hsi2c_transfer(&x,pair,2)==-ETIMEDOUT&&rx_count==1);retired(&x);
 assert(rx[0]==0xa5&&rx[1]==0x12);for(unsigned int i=2;i<66;i++)assert(rx[i]==0xa5);
 unsigned int pops=rx_count;late_irq();assert(rx_count==pops&&x.poisoned&&x.idle_irqs==1);retired(&x);
 before=io_calls;assert(zuma_hsi2c_transfer(&x,pair,2)==-EIO&&io_calls==before);
 pair[0].len=15;setup(&x,pair,2);fault=FINAL_FULL;
 assert(zuma_hsi2c_transfer(&x,pair,2)==-EIO&&starts==0&&tx_count==15);retired(&x);
 setup(&x,pair,2);on_sync=late_irq;
 assert(zuma_hsi2c_transfer(&x,pair,2)==-EIO&&x.poisoned&&x.idle_irqs==1&&starts==1);retired(&x);
 setup(&x,pair,2);on_reset=late_irq;
 assert(zuma_hsi2c_transfer(&x,pair,2)==-EIO&&x.poisoned&&x.idle_irqs==1&&starts==2);retired(&x);
 before=io_calls;assert(zuma_hsi2c_transfer(&x,pair,2)==-EIO&&io_calls==before);
 printf("%u valid message shapes plus preload/reuse/reservation/late-IRQ/canary faults passed\n",shapes);
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-xfer-') as d:
    p = Path(d)
    (p / 'linux').mkdir()
    for name in ['cpumask.h', 'irq.h', 'jiffies.h']:
        (p / 'linux' / name).write_text('')
    (p / 'test.c').write_text(prefix + registers + '\n#include "' + str(header) + '"\n' + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-I', str(p),
                    str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True, timeout=5)

"""Actual contaminant C against register, sleep and lock fixtures; no wire proof."""
from pathlib import Path
import re,subprocess,sys,tempfile
root=Path(sys.argv[1]).resolve()
source=(root/'drivers/usb/typec/tcpm/maxim_contaminant.c').read_text()
header=(root/'drivers/usb/typec/tcpm/tcpci_maxim.h').read_text()
public='max_contaminant_check' if 'int max_contaminant_check(' in source else 'max_contaminant_is_contaminant'
chip='struct max_tcpci_chip {'+header.split('struct max_tcpci_chip {')[1].split('};')[0]+'};'
constants='\n'.join(l for l in (root/'include/linux/usb/tcpci.h').read_text().splitlines() if l.startswith(('#define TCPC_','#define PLUG_ORNT_')))
constants+='\n'+header[header.index('#define VENDOR_CC_STATUS2'):header.index('/*\n * @potential_contaminant:')]
prefix=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;typedef uint16_t u16;typedef uint32_t u32;
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) (((~0U)<<(l))&(~0U>>(31-(h))))
#define FIELD_PREP(mask,v) (((v)<<__builtin_ctz(mask))&(mask))
#define FIELD_GET(mask,v) (((v)&(mask))>>__builtin_ctz(mask))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define MODULE_DESCRIPTION(x)
#define MODULE_AUTHOR(x)
#define MODULE_LICENSE(x)
#define dev_err_once(...) ((void)0)
#define dev_err(...) ((void)0)
#define dev_err_ratelimited(...) ((void)error_reports++)
struct mutex {int locked;};static int lock_depth;
static inline void mutex_lock(struct mutex *m){assert(!m->locked);m->locked=1;lock_depth++;}
static inline void mutex_unlock(struct mutex *m){assert(m->locked);m->locked=0;lock_depth--;}
static inline void mutex_init(struct mutex *m){m->locked=0;}
struct regmap {int unused;};struct tcpci_data {struct regmap *regmap;};
struct tcpci {};struct device {};struct i2c_client {};struct tcpm_port {};struct regulator {};
"""
model=r"""
static u8 regs[256],baseline[256];
static int operations,fail_at,second_fail,primary,secondary,write_count,delay_count,error_reports;
static bool accept_failed_write;
struct event {unsigned int reg,mask,value;int error;bool write;};
static struct event trace[1024];
static int event(unsigned int r,unsigned int mask,unsigned int v,bool write){
 assert(lock_depth==1);assert(operations<1024);int n=++operations;
 int ret=n==fail_at?primary:n==second_fail?secondary:0;
 trace[n-1]=(struct event){r,mask,v,ret,write};
 if(write){write_count++;if(!ret||accept_failed_write)regs[r]=(regs[r]&~mask)|(v&mask);}
 return ret;
}
static int max_tcpci_read8(struct max_tcpci_chip *c,unsigned int r,u8 *v){(void)c;int ret=event(r,0,0,false);if(!ret)*v=regs[r];return ret;}
static int max_tcpci_write8(struct max_tcpci_chip *c,unsigned int r,u8 v){(void)c;return event(r,0xff,v,true);}
static int regmap_update_bits(struct regmap *m,unsigned int r,unsigned int mask,unsigned int v){(void)m;return event(r,mask,v,true);}
static void usleep_range(int a,int b){(void)a;(void)b;delay_count++;}
static void msleep(int ms){(void)ms;delay_count++;}
static void setup(struct max_tcpci_chip *c){
 memset(c,0,sizeof(*c));memset(regs,0,sizeof(regs));
 operations=fail_at=second_fail=write_count=delay_count=lock_depth=0;
 error_reports=0;primary=-ENXIO;secondary=-ETIMEDOUT;accept_failed_write=false;
 regs[TCPC_CC_STATUS]=TCPC_CC_STATUS_TOGGLING;
 regs[TCPC_ROLE_CTRL]=0x4a;regs[TCPC_TCPC_CTRL]=0x24;
 regs[TCPC_VENDOR_CC_CTRL1]=0x13;regs[TCPC_VENDOR_CC_CTRL2]=0x24;
 regs[TCPC_VENDOR_CC_CTRL3]=6;regs[TCPC_VENDOR_ADC_CTRL1]=0x1e;
 regs[VENDOR_CC_STATUS2]=CC1_VUFP_RD0P5|CC2_VUFP_RD0P5;
 regs[TCPC_VENDOR_FLADC_STATUS]=40;
 memcpy(baseline,regs,sizeof(regs));
}
"""
main=r"""
int main(void){
 struct max_tcpci_chip chip;bool handled=false;
 setup(&chip);chip.contaminant_state=DETECTED;fail_at=1;
 int ret=PUBLIC(&chip,false,&handled);
 if(ret!=primary)fprintf(stderr,"failed contaminant read returned %d, expected errno %d\n",ret,primary);
 assert(ret==primary && chip.contaminant_state==DETECTED && !lock_depth);
 puts("register failure preserves errno and previous classification");
 if(TEST_ALL){
  unsigned int scenarios=0,failures=0,cleanup_failures=0;
  const unsigned int owned_regs[]={TCPC_VENDOR_ADC_CTRL1,TCPC_VENDOR_CC_CTRL1,TCPC_VENDOR_CC_CTRL2,TCPC_VENDOR_CC_CTRL3,TCPC_TCPC_CTRL,TCPC_ROLE_CTRL};
  for(int prior=0;prior<3;prior++)for(int toggling=0;toggling<2;toggling++)
  for(int open=0;open<2;open++)for(int low=0;low<2;low++)for(int sink=0;sink<2;sink++){
   setup(&chip);chip.contaminant_state=prior;
   regs[TCPC_CC_STATUS]=toggling?TCPC_CC_STATUS_TOGGLING:open?0:1;
   regs[TCPC_VENDOR_FLADC_STATUS]=low?0:40;regs[VENDOR_CC_STATUS2]=sink?0:CC1_VUFP_RD0P5|CC2_VUFP_RD0P5;
   memcpy(baseline,regs,sizeof(regs));u8 initial[256];memcpy(initial,regs,sizeof(regs));
   int expected=toggling||(!open && prior!=DETECTED)?prior:sink?SINK:low?DETECTED:NOT_DETECTED;
   ret=PUBLIC(&chip,false,&handled);assert(ret==(expected==DETECTED) && chip.contaminant_state==expected && !lock_depth);
   int total=operations;scenarios++;
   for(int f=1;f<=total;f++)for(int accept=0;accept<2;accept++){
    setup(&chip);chip.contaminant_state=prior;memcpy(regs,initial,sizeof(regs));fail_at=f;accept_failed_write=accept;
    handled=false;ret=PUBLIC(&chip,false,&handled);
    if(ret!=primary||chip.contaminant_state!=prior)fprintf(stderr,"scenario%d fault%d/%d accept%d: ret%d state%d prior%d\n",scenarios,f,total,accept,ret,chip.contaminant_state,prior);
    assert(ret==primary && chip.contaminant_state==prior && !lock_depth);
    bool mutated=false;for(int j=0;j<f;j++)if(trace[j].write)mutated=true;
    if(!mutated)assert(!write_count);
    for(unsigned int i=0;i<ARRAY_SIZE(owned_regs);i++)assert(regs[owned_regs[i]]==initial[owned_regs[i]]);
    failures++;
    if(mutated)for(unsigned int second=1;second<=ARRAY_SIZE(owned_regs);second++){
     setup(&chip);chip.contaminant_state=prior;memcpy(regs,initial,sizeof(regs));
     fail_at=f;second_fail=f+second;accept_failed_write=accept;
     ret=PUBLIC(&chip,false,&handled);
     assert(ret==primary && chip.contaminant_state==prior && handled && !lock_depth);
     assert(operations==f+6 && error_reports==1);
     for(unsigned int i=0;i<ARRAY_SIZE(owned_regs);i++)if(i!=second-1)assert(regs[owned_regs[i]]==initial[owned_regs[i]]);
     cleanup_failures++;
    }
   }
  }
  printf("%u success scenarios and %u single-fault cases preserve classification and owned registers\n",scenarios,failures);
  printf("%u secondary restore failures preserve primary errno and attempt every remaining restore\n",cleanup_failures);
 }

}
""".replace('PUBLIC',public).replace('TEST_ALL','1' if '--all' in sys.argv else '0')
body=re.sub(r'^#include.*\n','',source,flags=re.M)
with tempfile.TemporaryDirectory(prefix='shiba-contaminant-') as d:
 c=Path(d)/'test.c';exe=Path(d)/'test';c.write_text(prefix+constants+'\n'+chip+'\n'+model+body+main)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-sign-compare','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)

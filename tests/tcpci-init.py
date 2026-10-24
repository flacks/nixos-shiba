"""Actual generic and Maxim TCPCI init callbacks against a register fixture."""
from pathlib import Path
import re,subprocess,sys,tempfile
root=Path(sys.argv[1]).resolve()
def function(source,name):
 m=re.search(r'^(?:static )?[^;\n]*\b'+name+r'\([^;]*?\)\n\{',source,re.M);assert m,name
 start=source.index('{',m.start());end=start+1;depth=1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[m.start():end]+'\n'
header=(root/'include/linux/usb/tcpci.h').read_text()
constants='\n'.join(l for l in header.splitlines() if l.startswith('#define TCPC_'))
source=(root/'drivers/usb/typec/tcpm/tcpci.c').read_text()
maxim=(root/'drivers/usb/typec/tcpm/tcpci_maxim_core.c').read_text()
prefix=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint16_t u16;
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) (((~0U)<<(l))&(~0U>>(31-(h))))
#define msecs_to_jiffies(x) (x)
#define time_before_eq(a,b) ((long)((a)-(b))<=0)
#define time_after(a,b) ((long)((a)-(b))>0)
struct tcpc_dev {int unused;};struct tcpci;
struct tcpci_data {void *regmap;int (*init)(struct tcpci *,struct tcpci_data *);bool vbus_vsafe0v;};
struct tcpci {struct tcpc_dev tcpc;struct tcpci_data *data;void *regmap;bool controls_vbus;u16 alert_mask;};
#define tcpc_to_tcpci(p) ((struct tcpci *)((char *)(p)-__builtin_offsetof(struct tcpci,tcpc)))
static unsigned long jiffies;
static int operations,fail_at,error,vendor_result,vendor_calls;
static unsigned int power;
static int io(void){return ++operations==fail_at?error:0;}
static void usleep_range(int a,int b){(void)a;(void)b;jiffies+=20;}
static int regmap_read(void *m,unsigned int r,unsigned int *v){(void)m;(void)r;int ret=io();if(!ret)*v=power;return ret;}
static int regmap_write(void *m,unsigned int r,unsigned int v){(void)m;(void)r;(void)v;return io();}
static int tcpci_write16(struct tcpci *t,unsigned int r,u16 v){(void)t;(void)r;(void)v;return io();}
static inline int vendor_init(struct tcpci *t,struct tcpci_data *d){(void)t;(void)d;vendor_calls++;return vendor_result;}
static void setup(void){jiffies=operations=fail_at=vendor_calls=power=0;error=-EIO;}
"""
main=r"""
int main(void){
 struct tcpci_data data={.init=vendor_init};struct tcpci t={.data=&data,.controls_vbus=true};
 setup();vendor_result=1;
 assert(tcpci_init(&t.tcpc)==0);
 if(operations!=2)fprintf(stderr,"vendor completion did %d register operations; expected common preamble only (2)\n",operations);
 assert(operations==2 && vendor_calls==1);
 setup();vendor_result=0;assert(tcpci_init(&t.tcpc)==0 && operations==5 && vendor_calls==1);
 setup();data.init=NULL;assert(tcpci_init(&t.tcpc)==0 && operations==5 && !vendor_calls);
 data.init=vendor_init;
 int errors[]={-EIO,-ENXIO,-ETIMEDOUT,-EAGAIN};
 for(unsigned int e=0;e<4;e++){
  setup();vendor_result=errors[e];assert(tcpci_init(&t.tcpc)==errors[e] && operations==2 && vendor_calls==1);
  for(int f=1;f<=5;f++){
   setup();vendor_result=0;fail_at=f;error=errors[e];assert(tcpci_init(&t.tcpc)==error && operations==f);
  }
 }
 setup();power=TCPC_POWER_STATUS_UNINIT;vendor_result=0;
 assert(tcpci_init(&t.tcpc)==-ETIMEDOUT && !vendor_calls);
 puts("vendor completion skips generic tail; zero/missing callback preserve generic init; 24 errors and readiness timeout pass");
}
"""
body=function(source,'tcpci_init')
if '--maxim' in sys.argv:
 body+=function(maxim,'tcpci_init').replace('static int tcpci_init(','static int maxim_init(')
 main=main.replace(' setup();vendor_result=1;', ' assert(maxim_init(&t,&data)>0);\n setup();vendor_result=1;')
if '--register' in sys.argv:
 registration=function(source,'tcpci_register_port')
 assignments=dict(re.findall(r'tcpci->tcpc\.(\w+)\s*=\s*(\w+);',registration))
 stubs={name for field,name in assignments.items() if field!='init'}
 fields=''.join('void (*'+field+')(void);' for field in assignments if field!='init')
 prefix=prefix.replace('struct tcpc_dev {int unused;};struct tcpci;', 'struct tcpci;struct tcpc_dev {void *fwnode;int (*init)(struct tcpc_dev *);'+fields+'};')
 prefix=prefix.replace('bool vbus_vsafe0v;', 'bool vbus_vsafe0v,auto_discharge_disconnect,set_orientation;void (*check_contaminant)(void);')
 prefix=prefix.replace('struct tcpci {struct tcpc_dev tcpc;', 'struct device;struct tcpm_port;struct tcpci {struct device *dev;struct tcpm_port *port;struct tcpc_dev tcpc;')
 boundary=r"""
#include <string.h>
#define GFP_KERNEL 0
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define ERR_CAST(p) ((void *)(p))
#define EXPORT_SYMBOL_GPL(x)
#define dev_err(...) ((void)0)
struct device {int unused;};struct tcpm_port {int unused;};
static struct tcpci allocated;
static struct tcpm_port port;
static int refs,port_regs,port_error;
static void *devm_kzalloc(struct device *d,unsigned int n,int flags){(void)d;(void)n;(void)flags;memset(&allocated,0,sizeof(allocated));return &allocated;}
static void *device_get_named_child_node(struct device *d,const char *name){(void)d;(void)name;refs++;return (void *)1;}
static void fwnode_handle_put(void *n){assert(n==(void *)1 && refs==1);refs--;}
static struct tcpm_port *tcpm_register_port(struct device *d,struct tcpc_dev *t){(void)d;(void)t;port_regs++;return port_error?ERR_PTR(port_error):&port;}
static int regmap_update_bits(void *map,unsigned int r,unsigned int mask,unsigned int val){(void)map;(void)r;(void)mask;(void)val;return io();}
"""
 boundary+=''.join('static void '+n+'(void){}\n' for n in sorted(stubs))
 body+=boundary+function(source,'tcpci_parse_config')+registration
 main=r"""
int main(void){
 struct device dev={0};struct tcpci_data data={.auto_discharge_disconnect=true};
 int errors[]={-EIO,-ENXIO,-ETIMEDOUT,-EAGAIN};
 for(unsigned int e=0;e<4;e++){
  setup();refs=port_regs=port_error=0;fail_at=1;error=errors[e];
  struct tcpci *t=tcpci_register_port(&dev,&data);
  if(!IS_ERR(t))fprintf(stderr,"failed auto-discharge setup still registered a port\n");
  assert(IS_ERR(t) && PTR_ERR(t)==error && operations==1 && !refs && !port_regs);
 }
 setup();refs=port_regs=port_error=0;
 assert(tcpci_register_port(&dev,&data)==&allocated && refs==1 && port_regs==1 && operations==1);
 setup();refs=port_regs=0;port_error=-EIO;
 struct tcpci *t=tcpci_register_port(&dev,&data);
 assert(IS_ERR(t) && PTR_ERR(t)==-EIO && !refs && port_regs==1);
 puts("4 auto-discharge errors stop before fwnode/TCPM registration; later registration failure releases fwnode");
}
"""
if '--fault-width' in sys.argv:
 prefix=prefix.replace('static int regmap_write(void *m,unsigned int r,unsigned int v){(void)m;(void)r;(void)v;return io();}',
  'static int write_bytes(unsigned int r,const void *v,unsigned int n);\nstatic int regmap_write(void *m,unsigned int r,unsigned int v){(void)m;unsigned char b=v;return write_bytes(r,&b,1);}')
 prefix=prefix.replace('static int tcpci_write16(struct tcpci *t,unsigned int r,u16 v){(void)t;(void)r;(void)v;return io();}',
  'static int regmap_raw_write(void *m,unsigned int r,const void *v,unsigned int n){(void)m;return write_bytes(r,v,n);}')
 boundary=r"""
static unsigned char regs[256];static unsigned int last_width;
static int write_bytes(unsigned int r,const void *v,unsigned int n){
 int ret=io();last_width=n;if(ret)return ret;
 const unsigned char *b=v;
 for(unsigned int i=0;i<n;i++)if(r+i==TCPC_FAULT_STATUS)regs[r+i]&=~b[i];else if(r+i!=TCPC_EXTENDED_STATUS)regs[r+i]=b[i];
 return 0;
}
"""
 body=boundary+function(source,'tcpci_write16')+function(source,'tcpci_init')
 main=r"""
int main(void){
 struct tcpci_data data={.init=vendor_init};struct tcpci t={.data=&data,.controls_vbus=true};
 setup();vendor_result=1;regs[TCPC_FAULT_STATUS]=TCPC_FAULT_STATUS_ALL_REG_RST_TO_DEFAULT|TCPC_FAULT_STATUS_VCONN_OC;
 regs[TCPC_EXTENDED_STATUS]=TCPC_EXTENDED_STATUS_VSAFE0V;
 assert(tcpci_init(&t.tcpc)==0);
 if(last_width!=1)fprintf(stderr,"fault clear spans %u bytes; expected one\n",last_width);
 assert(last_width==1 && regs[TCPC_EXTENDED_STATUS]==TCPC_EXTENDED_STATUS_VSAFE0V);
 assert(regs[TCPC_FAULT_STATUS]==TCPC_FAULT_STATUS_VCONN_OC && vendor_calls==1);
 int errors[]={-EIO,-ENXIO,-ETIMEDOUT,-EAGAIN};
 for(unsigned int e=0;e<4;e++){
  setup();vendor_result=1;fail_at=2;error=errors[e];regs[TCPC_FAULT_STATUS]=0x82;
  assert(tcpci_init(&t.tcpc)==error && operations==2 && !vendor_calls && regs[TCPC_FAULT_STATUS]==0x82);
 }
 puts("actual transport uses byte fault clear, preserves adjacent status/other faults and propagates four errors");
}
"""
with tempfile.TemporaryDirectory(prefix='shiba-tcpci-init-') as d:
 c=Path(d)/'test.c';exe=Path(d)/'test';c.write_text(prefix+constants+'\n'+body+main)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-function','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)

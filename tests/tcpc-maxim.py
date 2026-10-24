"""Execute actual Maxim C with modeled register/TCPM/IRQ boundaries; no hardware proof."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1]).resolve()
source = (root / 'drivers/usb/typec/tcpm/tcpci_maxim_core.c').read_text()
def function(name):
    m = re.search(r'^static [^;\n]*\b' + name + r'\([^;]*?\)\n\{', source, re.M)
    assert m, name
    start = source.index('{', m.start()); end = start + 1; depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}'); end += 1
    return source[m.start():end] + '\n'

prefix = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
#define BIT(n) (1U << (n))
#define GENMASK(h,l) (((~0U) << (l)) & (~0U >> (31-(h))))
#define dev_err(...) ((void)0)
#define dev_err_ratelimited(...) ((void)error_reports++)
struct mutex {int initialized;};
static inline void mutex_init(struct mutex *m){m->initialized=1;}
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-__builtin_offsetof(type,member)))
struct tcpci {}; struct tcpci_data { void *regmap; };
enum typec_cc_status { TYPEC_CC_RD };
struct device {}; struct i2c_client { int irq; }; struct tcpm_port {}; struct regulator {};
enum contamiant_state { NOT_DETECTED, DETECTED, SINK };
struct max_tcpci_chip {
	struct tcpci_data data;
	struct tcpci *tcpci;
	struct device *dev;
	struct i2c_client *client;
	struct tcpm_port *port;
	enum contamiant_state contaminant_state;
	bool veto_vconn_swap;
	struct regulator *vbus_reg;
};
typedef int irqreturn_t;
#define IRQ_HANDLED 1
#define IRQ_WAKE_THREAD 2
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define dev_info(...) ((void)0)
#define msecs_to_jiffies(x) (x)
#define time_after_eq(a,b) ((long)((a)-(b))>=0)
#define cpu_to_le16(x) (x)
#define cpu_to_le32(x) (x)
#define pd_header_cnt_le(x) (((x)>>12)&7)
#define PD_ACTIVITY_TIMEOUT_MS 10000
struct pd_message { u16 header; u32 payload[7]; };
enum tcpm_transmit_type { TCPC_TX_SOP, TCPC_TX_SOP_PRIME };
enum { TCPC_TX_SUCCESS, TCPC_TX_DISCARDED, TCPC_TX_FAILED };
static unsigned long jiffies, step;
static int operations, fail_at, injected, notifications, disabled, alert_reads;
static struct pd_message received;
static unsigned int alert_value, power_value, reg_value;
static bool persistent;
static int events[256], n_events;
static void notify(void) { events[n_events++]=operations; notifications++; }
static void tcpm_pd_receive(struct tcpm_port *p,struct pd_message *m,enum tcpm_transmit_type t) { (void)p;(void)t;received=*m;notify(); }
static void tcpm_sourcing_vbus(struct tcpm_port *p) { (void)p;notify(); }
static void tcpm_vbus_change(struct tcpm_port *p) { (void)p;notify(); }
static void tcpm_pd_transmit_complete(struct tcpm_port *p,int t) { (void)p;(void)t;notify(); }
static void tcpm_port_error_recovery(struct tcpm_port *p) { (void)p;notify(); }
static void tcpm_sink_frs(struct tcpm_port *p) { (void)p;notify(); }
static void tcpm_port_clean(struct tcpm_port *p) { (void)p;notify(); }
static void tcpm_cc_change(struct tcpm_port *p) { (void)p;notify(); }
static void tcpm_pd_hard_reset(struct tcpm_port *p) { (void)p;notify(); }
static bool tcpm_port_is_toggling(struct tcpm_port *p) { (void)p;return false; }
static int contaminant_result,contaminant_calls,error_reports;
static int max_contaminant_check(struct max_tcpci_chip *c,bool b,bool *handled) { (void)c;(void)b;contaminant_calls++;*handled=contaminant_result<0;return contaminant_result; }
#define max_contaminant_is_contaminant max_contaminant_check
static void pm_wakeup_event(struct device *d,int ms) { (void)d;(void)ms; }
static void disable_irq_nosync(int irq) { assert(irq==7); disabled++; }
static int io(void) { jiffies+=step; assert(operations<2048);return ++operations==fail_at ? injected : 0; }
static int max_tcpci_read8(struct max_tcpci_chip *c,unsigned int r,u8 *v);
static int max_tcpci_read16(struct max_tcpci_chip *c,unsigned int r,u16 *v);
static int regmap_raw_read(void *map,unsigned int r,void *v,unsigned int len);

static u8 registers[256];static bool accept_failed_write;
static struct {unsigned int reg,value,width;} writes[2048];static int n_writes;
static int write_reg(unsigned int reg, unsigned int value, int width) {
 int ret=io();writes[n_writes++]=(typeof(writes[0])){reg,value,width};
 if(!ret || accept_failed_write)for(int i=0;i<width;i++)registers[reg+i]=value>>(8*i);
 return ret;
}
static int max_tcpci_write8(struct max_tcpci_chip *c,unsigned int r,u8 v) {(void)c;return write_reg(r,v,1);}
static int max_tcpci_write16(struct max_tcpci_chip *c,unsigned int r,u16 v) {(void)c;return write_reg(r,v,2);}
static int regmap_update_bits(void *map,unsigned int r,unsigned int mask,unsigned int value){
 (void)map;int ret=io();if(ret)return ret;
 unsigned int next=(registers[r]&~mask)|(value&mask);
 return next==registers[r]?0:write_reg(r,next,1);
}
"""
# Use actual constants, not duplicated alert numbers.
header = (root / 'include/linux/usb/tcpci.h').read_text()
constants = '\n'.join(line for line in header.splitlines() if line.startswith('#define TCPC_'))
constants += '\n' + '\n'.join(line for line in source.splitlines() if line.startswith(('#define TCPC_', '#define MAX_TCPCI_')))
model = r"""
static int max_tcpci_read8(struct max_tcpci_chip *c,unsigned int r,u8 *v) { (void)c;int ret=io();if(!ret)*v=r==TCPC_POWER_STATUS?power_value:reg_value;return ret; }
static int max_tcpci_read16(struct max_tcpci_chip *c,unsigned int r,u16 *v) { (void)c;assert(r==TCPC_ALERT);int ret=io();alert_reads++;if(!ret)*v=(persistent || alert_reads==1)?alert_value:0;return ret; }
static u8 packet[32]={3,0,0,0};
static int regmap_raw_read(void *map,unsigned int r,void *v,unsigned int len) { (void)map;assert(r==TCPC_RX_BYTE_CNT);int ret=io();if(!ret)memcpy(v,packet,len);return ret; }
static void setup(void) { memset(registers,0,sizeof(registers));n_writes=0;accept_failed_write=false;contaminant_result=contaminant_calls=error_reports=0;operations=fail_at=notifications=disabled=alert_reads=n_events=0;injected=-EIO;alert_value=power_value=reg_value=0;jiffies=step=0;persistent=false; }
"""
main = r"""
int main(void) {
 struct max_tcpci_chip chip = {0};
 const int errors[] = {-ENXIO, -EIO, -ETIMEDOUT, -EAGAIN};
 for (unsigned int e=0;e<sizeof(errors)/sizeof(errors[0]);e++) {
  for (int i=1;i<=8;i++) {
   operations=0; fail_at=i; injected=errors[e];
   int ret=max_tcpci_start_toggling(NULL,&chip.data,TYPEC_CC_RD);
   if(ret!=injected)fprintf(stderr,"write %d: got %d, expected %d\n",i,ret,injected);
   assert(ret==injected); assert(operations==i);
  }
 }
 operations=0;fail_at=0;
 assert(max_tcpci_start_toggling(NULL,&chip.data,TYPEC_CC_RD)==0 && operations==8);
 puts("32 initialization failures preserve errno, stop later writes, and reach toggling caller; success writes all eight");
 if (sys_irq) {
  setup();chip.port=(void *)1;struct i2c_client client={.irq=7};chip.client=&client;
  fail_at=1;
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1 && operations==1);
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1 && operations==1);
  assert(max_tcpci_isr(7,&chip)==IRQ_HANDLED);
  puts("failed ALERT read quarantines IRQ once; repeated calls do no I/O");
  unsigned int statuses[]={TCPC_ALERT_POWER_STATUS, TCPC_ALERT_TX_SUCCESS|TCPC_ALERT_TX_FAILED,
   TCPC_ALERT_RX_HARD_RST, TCPC_ALERT_EXTENDED_STATUS, TCPC_ALERT_FAULT, TCPC_ALERT_EXTND, TCPC_ALERT_RX_STATUS};
  unsigned int failures=0;
  for(unsigned int i=0;i<sizeof(statuses)/sizeof(statuses[0]);i++) {
   setup();chip.irq_quarantined=false;alert_value=statuses[i];power_value=0xff;
   assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && !disabled);
   int total=operations;
   for(int f=1;f<=total;f++) {
    setup();chip.irq_quarantined=false;alert_value=statuses[i];power_value=0xff;fail_at=f;
    assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED);
    if(disabled!=1 || operations!=f)fprintf(stderr,"status %x operation %d: disabled=%d ops=%d\n",statuses[i],f,disabled,operations);
    assert(disabled==1 && operations==f);
    for(int n=0;n<n_events;n++)assert(events[n]<f);
    if(i==1 || i==2) { if(f<total)assert(!notifications); }
    failures++;
   }
  }
  printf("%u IRQ register failures stop immediately and quarantine, including all reset init writes\n",failures);
  setup();chip.irq_quarantined=false;alert_value=TCPC_ALERT_VBUS_DISCNCT;persistent=true;
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1);
  assert(alert_reads==33 && notifications==32);
  setup();chip.irq_quarantined=false;alert_value=TCPC_ALERT_VBUS_DISCNCT;persistent=true;step=500;
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1);
  assert(notifications<=1);
  puts("stuck ALERT bounded by pass count and elapsed budget between passes");
  for(unsigned int count=1;count<=2;count++) {
   setup();chip.irq_quarantined=false;alert_value=TCPC_ALERT_RX_STATUS;packet[0]=count;
   assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1 && !notifications && operations==2);
  }
  setup();chip.irq_quarantined=false;alert_value=TCPC_ALERT_RX_STATUS;
  u8 data[]={7,0,0,0x10,0x78,0x56,0x34,0x12};memcpy(packet,data,sizeof(data));
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && !disabled && notifications==1);
  assert(!memcmp(&received.header,data+2,2) && !memcmp(received.payload,data+4,4));
  puts("short RX rejected before header access; valid RX preserves little-endian bytes");
 }
}
"""
irq_mode = '--irq' in sys.argv
# Take the actual chip layout so state added to the driver is covered too.
actual_header = (root / 'drivers/usb/typec/tcpm/tcpci_maxim.h').read_text()
chip_type = re.search(r'enum max_tcpci_type \{.*?\};', actual_header, re.S)
if chip_type:
    prefix = prefix.replace('enum contamiant_state {', chip_type[0]+'\nenum contamiant_state {')
    prefix += '\n#define SET_MAX77759(c) ((c).type=MAX_TCPCI_MAX77759)\n#define TEST_CHIP_TYPE enum max_tcpci_type\n'
else:
    prefix += '\n#define SET_MAX77759(c) ((void)(c))\n#define TEST_CHIP_TYPE int\n'
prefix = re.sub(r'struct max_tcpci_chip \{.*?\};', 'struct max_tcpci_chip {'+actual_header.split('struct max_tcpci_chip {')[1].split('};')[0]+'};', prefix, flags=re.S)
if irq_mode:
    names = ['tdata_to_max_tcpci','max_tcpci_init_regs','process_rx','process_power_status','process_tx','_max_tcpci_irq']
    if 'static void max_tcpci_quarantine_irq(' in source:
        names.append('max_tcpci_quarantine_irq')
    names += ['max_tcpci_irq','max_tcpci_isr','max_tcpci_start_toggling']
    if '--contaminant-callers' in sys.argv:
        names.append('max_tcpci_check_contaminant')
else:
    names = ['tdata_to_max_tcpci','max_tcpci_init_regs','max_tcpci_start_toggling']
    # Keep init-only regression runnable while IRQ coverage evolves.
    main = main[:main.index(' if (sys_irq)')]+'}\n'
profile_mode = '--max77759' in sys.argv
probe_mode = '--probe' in sys.argv or profile_mode
if probe_mode:
    prefix = prefix.replace('struct tcpci {}; struct tcpci_data { void *regmap; };\nenum typec_cc_status { TYPEC_CC_RD };', r"""
struct tcpci {}; enum typec_cc_status { TYPEC_CC_RD };
struct tcpci_data {
 void *regmap;
 int (*start_drp_toggling)(struct tcpci *,struct tcpci_data *,enum typec_cc_status);
 void (*set_vbus)(void), (*init)(void), (*frs_sourcing_vbus)(void),
  (*set_partner_usb_comm_capable)(void), (*check_contaminant)(void),
  (*attempt_vconn_swap_discovery)(void);
 bool TX_BUF_BYTE_x_hidden,auto_discharge_disconnect,vbus_vsafe0v,cable_comm_capable;
};
""")
    prefix = prefix.replace('struct i2c_client { int irq; };', 'struct i2c_client { int irq;struct device dev; };')
    model += r"""
#define GFP_KERNEL 0
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((long)(p))
#define IRQF_TRIGGER_LOW 1
#define IRQF_ONESHOT 2
static struct max_tcpci_chip allocated;
static int registered, action_added, irq_requested, wakeup;
static int max_tcpci_regmap_config;
static TEST_CHIP_TYPE selected_type;
static bool null_match=true;
static const void *i2c_get_match_data(struct i2c_client *c) {(void)c;return null_match?NULL:&selected_type;}
#define EPROBE_DEFER 517
static void *devm_kzalloc(struct device *d,unsigned int n,int f) {(void)d;(void)n;(void)f;memset(&allocated,0,sizeof(allocated));return &allocated;}
static void *devm_regmap_init_i2c(struct i2c_client *c,void *cfg) {(void)c;(void)cfg;return (void *)1;}
static int dev_err_probe(struct device *d,int e,const char *s) {(void)d;(void)s;return e;}
static void i2c_set_clientdata(struct i2c_client *c,void *p) {(void)c;(void)p;}
static void max_tcpci_set_vbus(void) {}
static void tcpci_init(void) {}
static void max_tcpci_frs_sourcing_vbus(void) {}
static void max_tcpci_set_partner_usb_comm_capable(void) {}
static void max_tcpci_check_contaminant(void) {}
static void max_tcpci_attempt_vconn_swap_discovery(void) {}
static void max_tcpci_unregister_tcpci_port(void *t) {(void)t;}
static struct tcpci *tcpci_register_port(struct device *d,struct tcpci_data *data) {(void)d;(void)data;assert(allocated.contaminant_lock.initialized);registered++;return (void *)1;}
static int devm_add_action_or_reset(struct device *d,void (*f)(void *),void *p) {(void)d;(void)f;(void)p;action_added++;return 0;}
static struct tcpm_port *tcpci_get_tcpm_port(struct tcpci *t) {(void)t;return (void *)1;}
static const char *dev_name(struct device *d) {(void)d;return "test";}
static int devm_request_threaded_irq(struct device *d,int irq,irqreturn_t (*a)(int,void *),irqreturn_t (*b)(int,void *),unsigned int f,const char *s,void *p) {(void)d;(void)irq;(void)a;(void)b;(void)f;(void)s;(void)p;irq_requested++;return 0;}
static int devm_device_init_wakeup(struct device *d) {(void)d;wakeup++;return 0;}
"""
    names += ['max_tcpci_probe']
    main = r"""
int main(void) {
 struct i2c_client client={.irq=7};
 const int errors[]={-ENXIO,-EIO,-ETIMEDOUT,-EAGAIN};
 for(unsigned int e=0;e<4;e++)for(int f=1;f<=9;f++) {
  setup();fail_at=f;injected=errors[e];
  int ret=max_tcpci_probe(&client);
  if(ret!=injected)fprintf(stderr,"probe operation %d returned %d, expected %d\n",f,ret,injected);
  assert(ret==injected && operations==f);
  assert(!registered && !action_added && !irq_requested && !wakeup);
 }
 setup();assert(max_tcpci_probe(&client)==0 && operations==9);
 assert(registered==1 && action_added==1 && irq_requested==1 && wakeup==1);
 puts("36 probe failures preserve errno and stop before port/IRQ registration; success registers once");
}
"""
body = ''.join(function(n) for n in names)
if '--contaminant-callers' in sys.argv:
    marker='  puts("failed ALERT read quarantines IRQ once; repeated calls do no I/O");'
    main=main.replace(marker,marker+r"""
  setup();chip.irq_quarantined=false;chip.contaminant_state=DETECTED;
  alert_value=TCPC_ALERT_CC_STATUS;contaminant_result=-ENXIO;
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1 && !notifications && contaminant_calls==1);
  setup();contaminant_result=-EIO;
  max_tcpci_check_contaminant(NULL,&chip.data);
  assert(!notifications && !disabled && error_reports==1 && contaminant_calls==1);
  for(int classified=0;classified<=1;classified++){
   setup();contaminant_result=classified;max_tcpci_check_contaminant(NULL,&chip.data);
   assert(notifications==!classified && !disabled && !error_reports && contaminant_calls==1);
  }
  chip.contaminant_state=NOT_DETECTED;
  puts("contaminant errno quarantines IRQ; TCPM callback reports without clean/IRQ disable; success notifications preserved");
""")
main = main.replace('if (sys_irq)', 'if (1)')
if profile_mode:
    model = model.replace('r==TCPC_POWER_STATUS?power_value:reg_value', 'registers[r]')
    main = r"""
static void seed(void){setup();registers[TCPC_POWER_CTRL]=0xc5;registers[0x8b]=0xf9;}
static void reset_framework(void){registered=action_added=irq_requested=wakeup=0;}
int main(void){
 struct max_tcpci_chip chip={0};SET_MAX77759(chip);
 seed();assert(max_tcpci_start_toggling(NULL,&chip.data,TYPEC_CC_RD)==0);
 if(writes[0].reg!=0x82 || writes[1].reg!=0x83)fprintf(stderr,"MAX77759 did not mask vendor alert banks before initialization\n");
 assert(writes[0].reg==0x82 && writes[0].value==0 && writes[0].width==1);
 assert(writes[1].reg==0x83 && writes[1].value==0 && writes[1].width==1);
 assert(writes[2].reg==TCPC_ALERT && writes[2].width==2);
 assert(writes[3].reg==0x80 && writes[3].width==2);
 assert(writes[4].reg==TCPC_EXTENDED_STATUS_MASK && writes[5].reg==TCPC_ALERT_EXTENDED);
 assert(n_writes==11);
 unsigned int mask=TCPC_POWER_CTRL_VBUS_VOLT_MON|TCPC_DIS_VOLT_ALRM|TCPC_POWER_CTRL_BLEED_DISCHARGE;
 unsigned int cases=0;
 for(unsigned int p=0;p<256;p++)for(unsigned int v=0;v<256;v++){
  setup();registers[TCPC_POWER_CTRL]=p;registers[0x8b]=v;
  assert(max_tcpci_start_toggling(NULL,&chip.data,TYPEC_CC_RD)==0);
  assert(registers[TCPC_POWER_CTRL]==((p&~mask)|TCPC_POWER_CTRL_BLEED_DISCHARGE));
  assert(registers[0x8b]==((v&~7U)|2U));
  assert(!registers[0x82] && !registers[0x83]);
  unsigned int alert=registers[TCPC_ALERT_MASK]|(registers[TCPC_ALERT_MASK+1]<<8);
  assert(!(alert&BIT(15)) && (alert&TCPC_ALERT_FAULT));cases++;
 }
 printf("%u POWER_CTRL/VCONN input pairs preserve unrelated bits; vendor banks masked and serviced FAULT retained\n",cases);
 const int errors[]={-ENXIO,-EIO,-ETIMEDOUT,-EAGAIN};unsigned int failures=0;
 for(unsigned int p=0;p<2;p++)for(unsigned int v=0;v<2;v++){
  seed();if(p)registers[TCPC_POWER_CTRL]=(0xc5&~mask)|TCPC_POWER_CTRL_BLEED_DISCHARGE;if(v)registers[0x8b]=0xfa;
  u8 initial[256];memcpy(initial,registers,sizeof(initial));
  assert(max_tcpci_start_toggling(NULL,&chip.data,TYPEC_CC_RD)==0);int total=operations;
  for(unsigned int e=0;e<4;e++)for(int f=1;f<=total;f++)for(int accept=0;accept<2;accept++){
   setup();memcpy(registers,initial,sizeof(initial));fail_at=f;injected=errors[e];accept_failed_write=accept;
   assert(max_tcpci_start_toggling(NULL,&chip.data,TYPEC_CC_RD)==injected && operations==f);failures++;
  }
 }
 printf("%u init faults preserve errno and stop immediately, including RMW no-op and accepted-error paths\n",failures);
 struct i2c_client client={.irq=7};seed();reset_framework();null_match=false;selected_type=1;registers[TCPC_POWER_STATUS]=TCPC_POWER_STATUS_UNINIT;
 assert(max_tcpci_probe(&client)==-EPROBE_DEFER && operations==1 && !n_writes && !registered && !irq_requested);
 seed();reset_framework();selected_type=1;assert(max_tcpci_probe(&client)==0);
 assert(registered==1 && action_added==1 && irq_requested==1 && wakeup==1);
 int total=operations;
 for(unsigned int e=0;e<4;e++)for(int f=1;f<=total;f++){
  seed();reset_framework();fail_at=f;injected=errors[e];
  assert(max_tcpci_probe(&client)==injected && operations==f && !registered && !irq_requested);
 }
 printf("MAX77759 probe defers UNINIT before writes; %d I/O faults prevent framework registration\n",4*total);
 seed();reset_framework();null_match=true;selected_type=0;assert(max_tcpci_probe(&client)==0 && operations==9 && n_writes==8);
 const unsigned int legacy_regs[]={TCPC_ALERT,0x80,TCPC_ALERT_EXTENDED,TCPC_EXTENDED_STATUS_MASK,TCPC_FAULT_STATUS_MASK,TCPC_ALERT_MASK,TCPC_POWER_CTRL,TCPC_ALERT_EXTENDED_MASK};
 for(int i=0;i<8;i++)assert(writes[i].reg==legacy_regs[i]);
 assert(registers[TCPC_POWER_CTRL]==0);
 puts("legacy null match retains eight-write ordering and zero POWER_CTRL behavior");
 seed();reset_framework();null_match=false;assert(max_tcpci_probe(&client)==0 && operations==9 && n_writes==8);
 chip.client=&client;chip.port=(void *)1;unsigned int irq_failures=0;
 const unsigned int statuses[]={TCPC_ALERT_TX_SUCCESS|TCPC_ALERT_TX_FAILED,TCPC_ALERT_RX_HARD_RST,TCPC_ALERT_POWER_STATUS};
 for(unsigned int s=0;s<3;s++){
  seed();chip.irq_quarantined=false;alert_value=statuses[s];if(s==2)registers[TCPC_POWER_STATUS]=0xff;
  assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && !disabled);int count=operations;
  for(unsigned int e=0;e<4;e++)for(int f=1;f<=count;f++)for(int accept=0;accept<2;accept++){
   seed();chip.irq_quarantined=false;alert_value=statuses[s];if(s==2)registers[TCPC_POWER_STATUS]=0xff;
   fail_at=f;injected=errors[e];accept_failed_write=accept;
   assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1 && operations==f);
   for(int n=0;n<n_events;n++)assert(events[n]<f);
   assert(max_tcpci_irq(7,&chip)==IRQ_HANDLED && disabled==1 && operations==f);irq_failures++;
  }
 }
 printf("%u profile IRQ faults quarantine once across TX reset, RX reset and power-reset initialization\n",irq_failures);
}
"""
with tempfile.TemporaryDirectory(prefix='shiba-tcpc-test-') as d:
    c = Path(d)/'test.c'; exe = Path(d)/'test'; c.write_text(prefix+constants+'\n'+model+body+main)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-function','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

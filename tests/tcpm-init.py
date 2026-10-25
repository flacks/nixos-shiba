"""Actual TCPM register/init/reset control flow with modeled framework lifetimes."""
from pathlib import Path
import re,subprocess,sys,tempfile
root=Path(sys.argv[1]).resolve();source=(root/'drivers/usb/typec/tcpm/tcpm.c').read_text()
def function(name):
 m=re.search(r'^(?:static )?[^;\n]*\b'+name+r'\([^;]*?\)\n\{',source,re.M);assert m,name
 start=source.index('{',m.start());end=start+1;depth=1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[m.start():end]+'\n'
prefix=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#define GFP_KERNEL 0
#define CLOCK_MONOTONIC 0
#define HRTIMER_MODE_REL 0
#define SVDM_VER_2_0 0
#define ALTMODE_DISCOVERY_MAX 2
#define PORT_RESET 7
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define ERR_CAST(p) ((void *)(p))
#define EXPORT_SYMBOL_GPL(x)
#define READ_ONCE(x) (*(volatile __typeof__(x) *)&(x))
#define WRITE_ONCE(x, v) (READ_ONCE(x) = (v))
struct device {int unused;};struct tcpc_dev;
enum typec_cc_status {TYPEC_CC_OPEN};
struct tcpc_dev {
 int (*init)(struct tcpc_dev *),(*get_vbus)(struct tcpc_dev *);
 int (*get_cc)(struct tcpc_dev *,enum typec_cc_status *,enum typec_cc_status *);
 bool (*is_vbus_vsafe0v)(struct tcpc_dev *);
 void (*set_cc)(void),(*set_polarity)(void),(*set_vconn)(void),(*set_vbus)(void),(*set_pd_rx)(void),(*set_roles)(void),(*pd_transmit)(void);
 void *fwnode;
};
struct kthread_worker {void *task;};struct work {int unused;};struct timer {int unused;};
struct typec_port {int unused;};
struct typec_caps {int prefer_role,revision,pd_revision,svdm_version,orientation_aware;void *driver_data;const void *ops;void *pd;};
struct tcpm_port {
 struct device *dev;struct tcpc_dev *tcpc;int lock,swap_lock,pd_event_lock;
 struct kthread_worker *wq;
 struct work state_machine,vdm_state_machine,event_work,enable_frs,vdm_discovery_work;
 struct timer state_machine_timer,vdm_state_machine_timer,enable_frs_timer,vdm_discovery_timer;
 int tx_complete,swap_complete,aug_supply_req_complete;
 struct typec_caps typec_caps;int try_role;
 struct {unsigned int rev_major,rev_minor,ver_major,ver_minor;}pd_rev;
 struct {void *identity;}partner_desc;int partner_ident;
 void *role_sw,*psy,**pds;
 struct typec_port *typec_port;void *port_altmode[ALTMODE_DISCOVERY_MAX];
 bool registered,vbus_present,vbus_never_low,vbus_vsafe0v;int vbus_status;
};
static struct tcpm_port allocated;
static struct kthread_worker worker;
static struct typec_port typec;
static void *pd_list[1]={(void *)1};
static int hw_result,init_calls,policy_calls,reset_calls,error_logs,state_calls;
static int worker_live,role_live,pd_live,debug_live,typec_live,alt_live,exposed_before_init;
static int caps_error,vdos_error,pd_error,typec_error,step,init_step,typec_step;
static int mutex_depth;
static int publication_checks,reset_status_checks;
static void stub(void){}
#define tcpm_state_machine_work stub
#define vdm_state_machine_work stub
#define tcpm_pd_event_handler stub
#define tcpm_enable_frs_work stub
#define tcpm_vdm_discovery_work stub
#define state_machine_timer_handler stub
#define vdm_state_machine_timer_handler stub
#define enable_frs_timer_handler stub
#define vdm_discovery_timer_handler stub
static int tcpm_ops,tcpm_altmode_ops,tcpm_cable_ops;
static int hardware_init(struct tcpc_dev *t){(void)t;assert(mutex_depth==1);assert(allocated.vbus_status==-ENODATA);reset_status_checks++;init_calls++;init_step=++step;return hw_result;}
static int get_vbus(struct tcpc_dev *t){(void)t;policy_calls++;return 0;}
static int get_cc(struct tcpc_dev *t,enum typec_cc_status *a,enum typec_cc_status *b){(void)t;*a=*b=TYPEC_CC_OPEN;policy_calls++;return 0;}
static void tcpm_reset_port(struct tcpm_port *p){(void)p;reset_calls++;}
static int tcpm_default_state(struct tcpm_port *p){(void)p;return 0;}
static void tcpm_set_state(struct tcpm_port *p,int s,int delay){(void)p;(void)s;(void)delay;state_calls++;}
static void _tcpm_cc_change(struct tcpm_port *p,enum typec_cc_status a,enum typec_cc_status b){(void)p;(void)a;(void)b;}
static void *devm_kzalloc(struct device *d,unsigned int n,int f){(void)d;(void)n;(void)f;memset(&allocated,0,sizeof(allocated));return &allocated;}
static const char *dev_name(struct device *d){(void)d;return "tcpm-test";}
static void mutex_init(int *m){*m=0;}
static void mutex_lock(int *m){assert(!*m);*m=1;mutex_depth++;}
static void mutex_unlock(int *m){assert(*m==1);*m=0;mutex_depth--;}
static void spin_lock_init(int *m){*m=0;}
static void init_completion(int *p){*p=0;}
static struct kthread_worker *kthread_run_worker(int flags,const char *name){(void)flags;(void)name;worker_live++;return &worker;}
static void kthread_destroy_worker(struct kthread_worker *w){assert(w==&worker && worker_live==1);worker_live--;}
static void sched_set_fifo(void *p){(void)p;}
static void kthread_init_work(struct work *w,void (*fn)(void)){(void)w;(void)fn;}
static void hrtimer_setup(struct timer *t,void (*fn)(void),int c,int m){(void)t;(void)fn;(void)c;(void)m;}
static void tcpm_debugfs_init(struct tcpm_port *p){(void)p;debug_live++;}
static void tcpm_debugfs_exit(struct tcpm_port *p){(void)p;assert(debug_live==1);debug_live--;}
static int tcpm_fw_get_caps(struct tcpm_port *p,void *f){(void)p;(void)f;return caps_error;}
static int tcpm_fw_get_snk_vdos(struct tcpm_port *p,void *f){(void)p;(void)f;return vdos_error;}
static void tcpm_fw_get_timings(struct tcpm_port *p,void *f){(void)p;(void)f;}
static void tcpm_fw_get_pd_revision(struct tcpm_port *p,void *f){(void)p;(void)f;}
static void *fwnode_usb_role_switch_get(void *f){(void)f;role_live++;return (void *)1;}
static void *usb_role_switch_get(struct device *d){(void)d;assert(0);return NULL;}
static void usb_role_switch_put(void *s){assert(s==(void *)1 && role_live==1);role_live--;}
static int devm_tcpm_psy_register(struct tcpm_port *p){assert(p->vbus_status==-ENODATA);publication_checks++;p->psy=(void *)1;return 0;}
static void power_supply_changed(void *p){assert(p==(void *)1);}
static int tcpm_port_register_pd(struct tcpm_port *p){if(pd_error)return pd_error;pd_live++;p->pds=pd_list;return 0;}
static void tcpm_port_unregister_pd(struct tcpm_port *p){(void)p;assert(pd_live==1);pd_live--;}
static struct typec_port *typec_register_port(struct device *d,struct typec_caps *c){(void)d;(void)c;typec_step=++step;if(!init_calls)exposed_before_init++;if(typec_error)return ERR_PTR(typec_error);typec_live++;return &typec;}
static void typec_port_register_altmodes(struct typec_port *t,void *ops,struct tcpm_port *p,void **a,int n){(void)t;(void)ops;(void)p;for(int i=0;i<n;i++)a[i]=(void *)(uintptr_t)(i+1);alt_live+=n;}
static void typec_port_register_cable_ops(void **a,unsigned int n,void *o){(void)a;(void)n;(void)o;}
static inline void dev_err_ratelimited(struct device *d,const char *s,int e){(void)d;(void)s;assert(e==hw_result);error_logs++;}
#define tcpm_log(...) ((void)0)
static void setup(void){
 hw_result=init_calls=policy_calls=reset_calls=error_logs=state_calls=0;
 worker_live=role_live=pd_live=debug_live=typec_live=alt_live=exposed_before_init=0;
 caps_error=vdos_error=pd_error=typec_error=step=init_step=typec_step=mutex_depth=0;
 publication_checks=reset_status_checks=0;
}
"""
main=r"""
int main(void){
 struct device dev={0};struct tcpc_dev tcpc={.init=hardware_init,.get_vbus=get_vbus,.get_cc=get_cc,
 .set_cc=stub,.set_polarity=stub,.set_vconn=stub,.set_vbus=stub,.set_pd_rx=stub,.set_roles=stub,.pd_transmit=stub};
 int errors[]={-EIO,-ENXIO,-ETIMEDOUT,-EAGAIN,-EPROBE_DEFER};
 for(unsigned int e=0;e<5;e++){
  setup();hw_result=errors[e];struct tcpm_port *p=tcpm_register_port(&dev,&tcpc);
  if(!IS_ERR(p))fprintf(stderr,"failed hardware init %d still returned a registered port\n",hw_result);
  assert(IS_ERR(p) && PTR_ERR(p)==hw_result && init_calls==1);
  assert(!policy_calls && !reset_calls && !state_calls && !allocated.registered);
  assert(!worker_live && !role_live && !pd_live && !debug_live && !typec_live && !alt_live && !mutex_depth);
 }
 setup();struct tcpm_port *p=tcpm_register_port(&dev,&tcpc);
 assert(p==&allocated && p->registered && init_calls==1 && init_step<typec_step && !exposed_before_init);
 assert(worker_live==1 && role_live==1 && pd_live==1 && debug_live==1 && typec_live==1 && alt_live==2 && !mutex_depth);
 assert(policy_calls==2 && reset_calls==1 && state_calls==2);
 for(unsigned int e=0;e<5;e++){
  p->vbus_status=1;
  hw_result=errors[e];init_calls=policy_calls=reset_calls=state_calls=error_logs=0;
  tcpm_tcpc_reset(p);
  assert(init_calls==1 && !policy_calls && !reset_calls && !state_calls && error_logs==1 && !mutex_depth);
 }
 hw_result=0;init_calls=policy_calls=reset_calls=state_calls=error_logs=0;tcpm_tcpc_reset(p);
 assert(init_calls==1 && policy_calls==2 && reset_calls==1 && state_calls==2 && !error_logs && !mutex_depth);
 puts("5 hardware init errors unwind before Type-C exposure; reset errors report without restarting init policy; success initializes once");
}
"""
if '--no-init' in sys.argv:
 main=main[:main.index(' int errors[]')]+r'''
 setup();tcpc.init=NULL;struct tcpm_port *p=tcpm_register_port(&dev,&tcpc);
 assert(IS_ERR(p) && PTR_ERR(p)==-EINVAL);
 assert(!worker_live && !role_live && !pd_live && !debug_live && !typec_live && !alt_live && !init_calls);
 puts("missing mandatory init callback rejected before allocation");
}
'''
body=''.join(function(n) for n in ['tcpm_set_vbus_status','tcpm_read_vbus','tcpm_init','tcpm_tcpc_reset','tcpm_register_port'])
with tempfile.TemporaryDirectory(prefix='shiba-tcpm-init-') as d:
 c=Path(d)/'test.c';exe=Path(d)/'test';c.write_text('#define EPROBE_DEFER 517\n'+prefix+body+main)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=undefined','-fno-sanitize-recover=all',str(c),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)

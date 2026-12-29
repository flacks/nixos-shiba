"""Run the actual early DT adapter against instrumented OF/changeset APIs.
Fault every construction call and check no partial topology can unlock probes.
"""
from pathlib import Path
import hashlib, subprocess, sys, tempfile
raw=(Path(sys.argv[1])/'drivers/soc/samsung/shiba-hsi2c11-adapter.c').read_text()
clock_raw=(Path(sys.argv[1])/'drivers/clk/samsung/clk-shiba-peric1.c').read_text()
clock_gate=clock_raw[clock_raw.index('static const char * const shiba_stock_clock_names[]'):clock_raw.index('static const char * const shiba_wdt_clock_names[]')]
source='\n'.join(l for l in raw.splitlines() if not l.startswith('#include'))
prefix=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <setjmp.h>
typedef uint32_t u32;
#define __init
#define __initdata
#define __ro_after_init
#define early_initcall(f)
#define arch_initcall(f)
#define BIT(i) (1U<<(i))
#define GENMASK(h,l) ((~0U<<(l))&(~0U>>(31-(h))))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define IORESOURCE_MEM 1
#define OF_POPULATED 1
#define USI_MODE_I2C 3
#define SHIBA_USI11_IPCLK 0x585
#define SHIBA_USI11_PCLK 0x57c
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_HSI2C11_ADAPTER adapter_mode
static bool adapter_mode=true;
struct property {char name[48];u32 u[8];char s[128];unsigned int count;int type;};
struct device_node {struct device_node *parent;const char *name;u32 phandle;int refs;struct property props[24];unsigned int count;};
struct of_phandle_args {struct device_node *np;unsigned int args_count;u32 args[8];};
struct resource {unsigned long start,size,flags;};
struct of_changeset {int unused;};
/* root, old, sysreg, clock, pins, pinctrl, spi, uart, gic, six clients, new USI/I2C */
static struct device_node n[17];static struct device_node *of_root=n;
static unsigned int op_count,fail_op,changes,applied,destroyed;static bool late,panicked;
static int fault;static jmp_buf panic_env;
static struct {struct device_node *np;struct property prop;bool attach;} pending[48];
static struct property *prop(struct device_node *np,const char *name){if(!np)return NULL;for(unsigned int i=0;i<np->count;i++)if(!strcmp(np->props[i].name,name))return &np->props[i];return NULL;}
static struct property makeprop(const char *name){struct property p={0};assert(strlen(name)<sizeof(p.name));strcpy(p.name,name);return p;}
static void setprop(struct device_node *np,struct property p){struct property *old=prop(np,p.name);if(old)*old=p;else{assert(np->count<24);np->props[np->count++]=p;}}
static void seed_u(int id,const char *name,u32 v){struct property p=makeprop(name);p.u[0]=v;p.count=1;p.type=1;setprop(n+id,p);}
static void seed_s(int id,const char *name,const char *v){struct property p=makeprop(name);strcpy(p.s,v);p.count=1;p.type=2;setprop(n+id,p);}
static struct device_node *get(struct device_node *np){if(np)np->refs++;return np;}
static void of_node_put(struct device_node *np){if(np){assert(np->refs>0);np->refs--;}}
static struct device_node *next_child(struct device_node *np,struct device_node *prev){int start=prev?(int)(prev-n)+1:0;of_node_put(prev);for(int i=start;i<15;i++)if(n[i].parent==np)return get(n+i);return NULL;}
#define for_each_child_of_node(np,child) for(child=next_child(np,NULL);child;child=next_child(np,child))
static bool of_machine_is_compatible(const char *s){assert(!strcmp(s,"google,ZUMA SHIBA"));return fault!=1;}
static struct device_node *of_find_node_by_path(const char *s){
 if(!strcmp(s,"/usi@10cb00c0"))return fault==3?get(n+15):NULL;
 if(!strcmp(s,"/hsi2c@10CB0000"))return fault==4?NULL:get(n+1);
 if(!strcmp(s,"/clock-controller@26040000"))return get(n+3);
 if(!strcmp(s,"/spi@10CB0000"))return fault==26?NULL:get(n+6);
 assert(!strcmp(s,"/serial@10CB0000"));return get(n+7);
}
static int of_property_read_u32(struct device_node *np,const char *name,u32 *v){struct property *p=prop(np,name);if(!p||p->type!=1||!p->count)return -EINVAL;*v=p->u[0];return 0;}
static int of_property_count_u32_elems(struct device_node *np,const char *name){struct property *p=prop(np,name);return p&&p->type==1?(int)p->count:-EINVAL;}
static int of_property_read_u32_array(struct device_node *np,const char *name,u32 *v,size_t len){struct property *p=prop(np,name);if(!p||p->type!=1||p->count<len)return -EINVAL;memcpy(v,p->u,len*sizeof(u32));return 0;}
static int of_property_count_strings(struct device_node *np,const char *name){struct property *p=prop(np,name);return p&&p->type==2?(int)p->count:-EINVAL;}
static int of_property_match_string(struct device_node *np,const char *name,const char *v){struct property *p=prop(np,name);if(!p||p->type!=2)return -EINVAL;const char *s=p->s;for(unsigned int i=0;i<p->count;i++){if(!strcmp(s,v))return i;s+=strlen(s)+1;}return -EINVAL;}
static bool of_property_read_bool(struct device_node *np,const char *name){return !!prop(np,name);}
static struct property *of_find_property(struct device_node *np,const char *name,int *len){(void)len;return prop(np,name);}
static unsigned int of_get_child_count(struct device_node *np){unsigned int count=0;for(int i=0;i<17;i++)if(n[i].parent==np)count++;return count;}
static bool of_device_is_available(struct device_node *np){struct property *p=prop(np,"status");return np&&(!p||!strcmp(p->s,"okay"));}
static bool of_device_is_compatible(struct device_node *np,const char *name){return of_property_match_string(np,"compatible",name)>=0;}
static bool of_node_check_flag(struct device_node *np,int flag){assert(np==n+1&&flag==OF_POPULATED);return fault==14;}
static struct device_node *of_parse_phandle(struct device_node *np,const char *name,int index){assert(index==0);if(!np)return NULL;assert(np==n+1);if(!strcmp(name,"samsung,usi-phandle"))return get(n+2);assert(!strcmp(name,"pinctrl-0"));return get(n+4);}
static int of_parse_phandle_with_args(struct device_node *np,const char *name,const char *cells,int index,struct of_phandle_args *a){assert((np==n+1||np==n+16)&&!strcmp(name,"clocks")&&!strcmp(cells,"#clock-cells")&&(index==0||index==1));if(fault==24)return -EINVAL;a->np=get(n+3);a->args_count=1;struct property *p=prop(np,"clocks");a->args[0]=fault==25?0:p?p->u[index*2+1]:index?0x57c:0x585;return 0;}
static int of_address_to_resource(struct device_node *np,int i,struct resource *r){assert(i==0);struct property *p=prop(np,"reg");if(!p||p->count!=3)return -EINVAL;r->start=p->u[1];r->size=p->u[2];r->flags=IORESOURCE_MEM;return 0;}
static unsigned long resource_type(struct resource *r){return r->flags;}
static unsigned long resource_size(struct resource *r){return r->size;}
static int of_irq_parse_one(struct device_node *np,int i,struct of_phandle_args *a){assert(np==n+1&&i==0);if(fault==31){a->np=n+8;return -EINVAL;}a->np=get(n+8);a->args_count=4;a->args[0]=0;a->args[1]=fault==32?658:659;a->args[2]=4;a->args[3]=0;return 0;}
static void of_changeset_init(struct of_changeset *cs){(void)cs;assert(!changes);}
static int queue(struct device_node *np,struct property p,bool attach){op_count++;if(fail_op==op_count)return -ENOMEM;assert(changes<48);pending[changes].np=get(np);pending[changes].prop=p;pending[changes++].attach=attach;return 0;}
static struct device_node *of_changeset_create_node(struct of_changeset *cs,struct device_node *parent,const char *name){(void)cs;int i=parent==n?15:16;assert(!n[i].refs);n[i].name=name;n[i].parent=parent;get(n+i);if(queue(n+i,makeprop(""),true)){of_node_put(n+i);return NULL;}return n+i;}
static int of_changeset_add_prop_string(struct of_changeset *cs,struct device_node *np,const char *name,const char *s){(void)cs;struct property p=makeprop(name);p.type=2;p.count=1;strcpy(p.s,s);return queue(np,p,false);}
static int of_changeset_update_prop_string(struct of_changeset *cs,struct device_node *np,const char *name,const char *s){assert(prop(np,name));return of_changeset_add_prop_string(cs,np,name,s);}
static int of_changeset_add_prop_u32_array(struct of_changeset *cs,struct device_node *np,const char *name,const u32 *v,size_t count){(void)cs;struct property p=makeprop(name);assert(count<=8);p.type=1;p.count=count;memcpy(p.u,v,count*sizeof(u32));return queue(np,p,false);}
static int of_changeset_add_prop_u32(struct of_changeset *cs,struct device_node *np,const char *name,u32 v){return of_changeset_add_prop_u32_array(cs,np,name,&v,1);}
static int of_changeset_add_prop_string_array(struct of_changeset *cs,struct device_node *np,const char *name,const char *const *v,size_t count){(void)cs;struct property p=makeprop(name);p.type=2;p.count=count;char *s=p.s;for(size_t i=0;i<count;i++){strcpy(s,v[i]);s+=strlen(s)+1;assert(s<p.s+sizeof(p.s));}return queue(np,p,false);}
static int of_changeset_add_prop_bool(struct of_changeset *cs,struct device_node *np,const char *name){return of_changeset_add_prop_u32_array(cs,np,name,NULL,0);}
static int of_changeset_apply(struct of_changeset *cs){(void)cs;assert(!late);applied++;for(unsigned int i=0;i<changes;i++)if(!pending[i].attach)setprop(pending[i].np,pending[i].prop);return fault==40?-EIO:0;}
static void of_changeset_destroy(struct of_changeset *cs){(void)cs;assert(late);destroyed++;while(changes)of_node_put(pending[--changes].np);}
static void panic(const char *s,...){(void)s;panicked=true;longjmp(panic_env,1);}
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
"""
suffix=r"""
static void seed(void){
 memset(n,0,sizeof(n));memset(pending,0,sizeof(pending));
 changes=applied=destroyed=op_count=0;late=panicked=false;
 shiba_adapter_ready=shiba_adapter_cleanup_pending=false;
 for(int i=1;i<15;i++){n[i].parent=n;n[i].phandle=i;}
 n[4].parent=n+5;
 seed_u(0,"#address-cells",fault==2?1:2);seed_u(0,"#size-cells",1);
 seed_s(1,"compatible",fault==6?"bad":"samsung,exynos5-hsi2c");
 seed_s(1,"status",fault==5?"disabled":"okay");
 if(fault!=7)seed_u(1,"samsung,usi-i2c-v2",0);
 seed_s(2,"compatible",fault==10?"bad":"syscon");if(fault==9)seed_s(2,"status","disabled");
 seed_s(3,"compatible",fault==12?"bad":"samsung,zuma-clock");
 seed_s(5,"compatible",fault==36?"bad":"google,zuma-pinctrl");
 seed_s(8,"compatible",fault==33?"bad":"arm,gic-v3");
 int ids[]={1,2,3,5,8};u32 bases[]={0x10cb0000,0x10c21000,0x26040000,0x10c40000,0x10400000};u32 sizes[]={0x1000,0x1000,0x8000,0x1000,0x10000};
 for(unsigned int i=0;i<5;i++){seed_u(ids[i],"reg",0);struct property *p=prop(n+ids[i],"reg");p->count=3;p->u[1]=bases[i];p->u[2]=sizes[i];}
 if(fault==8)prop(n+1,"reg")->u[2]=0xc0;if(fault==11)prop(n+2,"reg")->u[1]++;if(fault==13)prop(n+3,"reg")->u[1]++;if(fault==34)prop(n+8,"reg")->u[1]++;
 seed_u(1,"samsung,usi-offset",fault==15?8:12);seed_u(1,"clock-frequency",fault==16?100000:400000);
 seed_u(1,"interrupts",0);struct property *p=prop(n+1,"interrupts");p->count=fault==17?3:4;p->u[1]=fault==18?658:659;p->u[2]=4;p->u[3]=0;
 seed_u(1,"pinctrl-0",4);if(fault==19)prop(n+1,"pinctrl-0")->count=2;
 seed_s(4,"samsung,pins",fault==21?"gpp22-0":"gpp21-0");p=prop(n+4,"samsung,pins");p->count=fault==20?1:2;strcpy(p->s+8,"gpp21-1");
 seed_u(4,"samsung,pin-function",fault==22?3:2);seed_u(4,"samsung,pin-pud",fault==35?2:3);seed_u(4,"samsung,pin-drv",fault==37?1:0);seed_u(4,"samsung,pin-con-pdn",fault==38?0:3);seed_u(4,"samsung,pin-pud-pdn",0);if(fault==39)seed_u(4,"samsung,pin-val",1);
 seed_s(1,"clock-names","ipclk_hsi2c");p=prop(n+1,"clock-names");p->count=fault==23?1:2;strcpy(p->s+12,"gate_hsi2c_clk");
 seed_s(6,"status",fault==27?"okay":"disabled");seed_s(7,"status","disabled");
 u32 clients[]={0x25,0x57,0x69,0x36,0x66,0x3e};
 for(int i=0;i<6;i++){n[9+i].parent=n+1;seed_u(9+i,"reg",clients[i]);if(i%2)seed_s(9+i,"status","okay");}
 if(fault==28)prop(n+9,"reg")->u[0]=0x12;if(fault==29)prop(n+10,"reg")->u[0]=0x25;if(fault==30)n[14].parent=NULL;
}
static void check_clock_gate(void){
 assert(shiba_consumer_gate(n+16,n+3)==0);
 shiba_adapter_ready=false;assert(shiba_consumer_gate(n+16,n+3)<0);shiba_adapter_ready=true;
 seed_s(9,"status","okay");assert(shiba_consumer_gate(n+16,n+3)<0);seed_s(9,"status","disabled");
 seed_s(1,"status","okay");assert(shiba_consumer_gate(n+16,n+3)<0);seed_s(1,"status","disabled");
 prop(n+16,"reg")->u[2]=0x1000;assert(shiba_consumer_gate(n+16,n+3)<0);prop(n+16,"reg")->u[2]=0xc0;
 prop(n+15,"reg")->u[1]++;assert(shiba_consumer_gate(n+16,n+3)<0);prop(n+15,"reg")->u[1]--;
 n[14].parent=n+16;assert(shiba_consumer_gate(n+16,n+3)<0);n[14].parent=n+1;
 seed_s(16,"compatible","samsung,exynos5-hsi2c");assert(shiba_consumer_gate(n+16,n+3)<0);seed_s(16,"compatible","google,zuma-hsi2c");
 prop(n+16,"clocks")->u[1]++;assert(shiba_consumer_gate(n+16,n+3)<0);prop(n+16,"clocks")->u[1]--;
 assert(shiba_consumer_gate(n+16,n+3)==0);
}
static void run(void){
 seed();int ret=-1;
 if(fault==0&&!fail_op){adapter_mode=false;assert(shiba_consumer_gate(n+1,n+3)==0);adapter_mode=true;}
 if(!setjmp(panic_env))ret=shiba_hsi2c11_adapter_init();
 if(fault==0&&!fail_op){
  assert(ret==0&&applied==1&&shiba_hsi2c11_adapter_ready());
  assert(!of_device_is_available(n+1));for(int i=9;i<15;i++)assert(!of_device_is_available(n+i));
  assert(n[15].parent==n&&n[16].parent==n+15);
  assert(prop(n+15,"reg")->u[1]==0x10cb00c0&&prop(n+15,"reg")->u[2]==0x20);
  assert(prop(n+16,"reg")->u[1]==0x10cb0000&&prop(n+16,"reg")->u[2]==0xc0);
  assert(prop(n+16,"interrupt-parent")->u[0]==8);
  assert(prop(n+15,"samsung,sysreg")->u[0]==2&&prop(n+15,"samsung,sysreg")->u[1]==12);
  if(CONFIG_SHIBA_RAM_USB_TCPM)assert(!prop(n+16,"pinctrl-0")&&!prop(n+16,"pinctrl-names"));
  else assert(prop(n+16,"pinctrl-0")->u[0]==4);
  assert(prop(n+16,"clocks")->u[0]==3&&prop(n+16,"clocks")->u[1]==0x585);
  assert(!prop(n+15,"samsung,clkreq-on")&&!n[15].phandle&&!n[16].phandle);
  check_clock_gate();
 }else {
  assert(!shiba_hsi2c11_adapter_ready());
  if(fault==40)assert(panicked&&applied==1);else {assert(!applied&&!panicked);assert(fault==1?ret==0:ret<0);}
 }
 assert(!destroyed);late=true;shiba_hsi2c11_adapter_cleanup();
 if(fail_op)assert(destroyed==1&&of_device_is_available(n+1));
 /* Applied changesets retain node refs for boot lifetime; test frees them now. */
 if(changes)of_changeset_destroy(&shiba_adapter_changes);
 if(!panicked)for(unsigned int i=0;i<ARRAY_SIZE(n);i++)assert(n[i].refs==0);
}
int main(void){
 fault=0;fail_op=0;run();unsigned int count=op_count;
 for(fault=1;fault<=40;fault++)run();
 fault=0;for(fail_op=1;fail_op<=count;fail_op++)run();
 printf("41 actual-C topology cases + %u construction failures passed; deferred cleanup, success latch and 11 CCF gates verified\n",count);
}
"""
with tempfile.TemporaryDirectory(prefix='shiba-topology-test-') as tmp:
 c=Path(tmp)/'test.c';exe=Path(tmp)/'test';c.write_text(prefix+'\n'+source+'\n'+clock_gate+'\n'+suffix)
 for tcpm in range(2 if 'CONFIG_SHIBA_RAM_USB_TCPM' in source else 1):
  subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-misleading-indentation','-Wno-sign-compare',
                  f'-DCONFIG_SHIBA_RAM_USB_TCPM={tcpm}',str(c),'-o',str(exe)],check=True)
  subprocess.run([str(exe)],check=True)
print('topology sha256:',hashlib.sha256(raw.encode()).hexdigest())

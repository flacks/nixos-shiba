/* Actual adapter execution; OF refcounts, pre-population and atomic queue model. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <setjmp.h>
typedef uint32_t u32;
#define IS_ENABLED(option) (option)
#define __init
#define __initdata
#define early_initcall(f)
#define arch_initcall(f)
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define IORESOURCE_MEM 1
#define OF_POPULATED 1
#define U32_MAX UINT32_MAX
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
struct property {char name[48];u32 u[8];char s[128];unsigned int count;int type;};
struct device_node {struct device_node *parent;u32 phandle;int refs;struct property props[32];unsigned int count;};
struct of_phandle_args {struct device_node *np;unsigned int args_count;u32 args[4];};
struct resource {unsigned long start,size,flags,end;};
struct of_changeset {int unused;};
/* root, CL0, CL1, CMU_TOP, PMU, GIC, optional conflicting region */
static struct device_node nodes[7],*of_root=nodes;
static unsigned int fault,construction,fail_construction,changes,applied,destroyed;
static bool late,panicked;
static jmp_buf panic_env;
static struct {struct device_node *node;struct property prop;bool remove;} pending[32];
static struct property *prop(struct device_node *n,const char *name){for(unsigned int i=0;i<n->count;i++)if(n->props[i].type&&!strcmp(n->props[i].name,name))return n->props+i;return NULL;}
static struct property makeprop(const char *s){struct property p={0};assert(strlen(s)<sizeof(p.name));strcpy(p.name,s);return p;}
static void setprop(struct device_node *n,struct property p){struct property *old=prop(n,p.name);if(old)*old=p;else{assert(n->count<32);n->props[n->count++]=p;}}
static void seed_u(unsigned int i,const char *s,u32 value){struct property p=makeprop(s);p.type=1;p.count=1;p.u[0]=value;setprop(nodes+i,p);}
static void seed_s(unsigned int i,const char *s,const char *value){struct property p=makeprop(s);p.type=2;p.count=1;strcpy(p.s,value);setprop(nodes+i,p);}
static struct device_node *get(struct device_node *n){if(n)n->refs++;return n;}
static void of_node_put(struct device_node *n){if(n){assert(n->refs>0);n->refs--;}}
static bool of_machine_is_compatible(const char *s){assert(!strcmp(s,"google,ZUMA SHIBA"));return fault!=1;}
static struct device_node *of_find_node_by_path(const char *s){
 int i=!strcmp(s,"/watchdog_cl0@10060000")?1:!strcmp(s,"/watchdog_cl1@10070000")?2:!strcmp(s,"/clock-controller@26040000")?3:!strcmp(s,"/system-controller@15460000")?4:-1;
 assert(i>0);return fault==2&&i==1?NULL:get(nodes+i);
}
static bool of_device_is_available(struct device_node *n){struct property *p=prop(n,"status");return !p||!strcmp(p->s,"okay");}
static bool of_device_is_compatible(struct device_node *n,const char *s){
 struct property *p=prop(n,"compatible");
 if(!p)return false;
 const char *v=p->s;
 for(unsigned int i=0;i<p->count;i++){if(!strcmp(v,s))return true;v+=strlen(v)+1;}
 return false;
}
static bool of_node_check_flag(struct device_node *n,unsigned int f){assert(f==OF_POPULATED);return fault==3&&n==nodes+1;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v){struct property *p=prop(n,s);if(!p||p->type!=1||p->count!=1)return -EINVAL;*v=p->u[0];return 0;}
static int of_property_count_u32_elems(struct device_node *n,const char *s){struct property *p=prop(n,s);return p&&p->type==1?p->count:-EINVAL;}
static int of_property_read_u32_array(struct device_node *n,const char *s,u32 *v,unsigned int count){struct property *p=prop(n,s);if(!p||p->type!=1||p->count<count)return -EINVAL;memcpy(v,p->u,count*sizeof(u32));return 0;}
static bool of_property_read_bool(struct device_node *n,const char *s){return !!prop(n,s);}
static int of_property_count_strings(struct device_node *n,const char *s){struct property *p=prop(n,s);return p&&p->type==2?p->count:-EINVAL;}
static int of_property_match_string(struct device_node *n,const char *name,const char *s){struct property *p=prop(n,name);if(!p||p->type!=2)return -EINVAL;const char *v=p->s;for(unsigned int i=0;i<p->count;i++){if(!strcmp(v,s))return i;v+=strlen(v)+1;}return -EINVAL;}
static struct property *of_find_property(struct device_node *n,const char *s,int *len){return prop(n,s);}
static int of_address_to_resource(struct device_node *n,int index,struct resource *r){
 if(index)return -EINVAL;struct property *p=prop(n,"reg");if(!p||p->count!=3)return -EINVAL;
 *r=(struct resource){.start=p->u[1],.size=p->u[2],.flags=IORESOURCE_MEM,.end=p->u[1]+p->u[2]-1};return 0;
}
static unsigned long resource_size(struct resource *r){return r->size;}
static unsigned long resource_type(struct resource *r){return r->flags;}
static int of_irq_parse_one(struct device_node *n,int i,struct of_phandle_args *a){
 assert(n==nodes+1&&i==0);if(fault==24)return -EINVAL;
 a->np=get(nodes+5);a->args_count=fault==25?3:4;
 a->args[0]=0;a->args[1]=fault==26?768:767;a->args[2]=4;a->args[3]=0;return 0;
}
static struct device_node *next_node(struct device_node *prev){int i=prev?(int)(prev-nodes)+1:0;of_node_put(prev);return i<7?get(nodes+i):NULL;}
#define for_each_of_allnodes(n) for(n=next_node(NULL);n;n=next_node(n))
static void of_changeset_init(struct of_changeset *c){assert(!changes);}
static int queue(struct device_node *n,struct property p,bool remove){
 if(++construction==fail_construction)return -ENOMEM;assert(changes<32);pending[changes].node=get(n);pending[changes].prop=p;pending[changes++].remove=remove;return 0;
}
static int of_changeset_remove_property(struct of_changeset *c,struct device_node *n,struct property *p){assert(p);return queue(n,*p,true);}
static int of_changeset_update_prop_string(struct of_changeset *c,struct device_node *n,const char *name,const char *s){assert(prop(n,name));struct property p=makeprop(name);p.type=2;p.count=1;strcpy(p.s,s);return queue(n,p,false);}
static int of_changeset_add_prop_string_array(struct of_changeset *c,struct device_node *n,const char *name,const char *const *strings,unsigned int count){struct property p=makeprop(name);p.type=2;p.count=count;char *s=p.s;for(unsigned int i=0;i<count;i++){strcpy(s,strings[i]);s+=strlen(s)+1;assert(s<p.s+sizeof(p.s));}return queue(n,p,false);}
static int of_changeset_add_prop_u32_array(struct of_changeset *c,struct device_node *n,const char *name,const u32 *v,unsigned int count){struct property p=makeprop(name);p.type=1;p.count=count;assert(count<=8);memcpy(p.u,v,count*sizeof(u32));return queue(n,p,false);}
static int of_changeset_add_prop_u32(struct of_changeset *c,struct device_node *n,const char *name,u32 value){return of_changeset_add_prop_u32_array(c,n,name,&value,1);}
static int of_changeset_apply(struct of_changeset *c){assert(!late);if(fault==27)return -EIO;applied++;for(unsigned int i=0;i<changes;i++){if(pending[i].remove){struct property *p=prop(pending[i].node,pending[i].prop.name);assert(p);p->type=0;}else setprop(pending[i].node,pending[i].prop);}return 0;}
static void of_changeset_destroy(struct of_changeset *c){assert(late);destroyed++;while(changes)of_node_put(pending[--changes].node);}
static void panic(const char *s,...){panicked=true;longjmp(panic_env,1);}

/* ACTUAL_SOURCE */

static void seed(void){
 memset(nodes,0,sizeof(nodes));memset(pending,0,sizeof(pending));changes=construction=applied=destroyed=0;late=panicked=false;
 for(unsigned int i=1;i<7;i++)nodes[i].parent=nodes;
 nodes[3].phandle=46;nodes[4].phandle=101;nodes[5].phandle=1;
 seed_u(0,"#address-cells",fault==4?1:2);seed_u(0,"#size-cells",1);
 seed_s(1,"compatible",fault==5?"wrong":"google,zuma-cl0-wdt");seed_s(2,"compatible","google,zuma-cl1-wdt");
 seed_s(3,"compatible","samsung,zuma-clock");seed_s(4,"compatible",fault==6?"syscon":"google,zuma-pmu");seed_s(5,"compatible","arm,gic-v3");
 bool stock_pmu = CONFIG_SHIBA_RAM_S2IDLE_TEST && !CONFIG_SHIBA_USB_HANDOFF;
 if((stock_pmu && fault!=6 && fault!=28) || (!stock_pmu && fault==28)){
  seed_s(4,"compatible","samsung,gs101-pmu");
  struct property *pmu=prop(nodes+4,"compatible");
  pmu->count=2;
  strcpy(pmu->s+strlen(pmu->s)+1,"syscon");
 }
 unsigned int addresses[]={0,0x10060000,0x10070000,0x26040000,0x15460000};
 for(unsigned int i=1;i<5;i++){struct property p=makeprop("reg");p.type=1;p.count=3;p.u[1]=addresses[i];p.u[2]=i<3?0x100:i==3?0x8000:0x10000;setprop(nodes+i,p);}
 seed_u(3,"#clock-cells",1);seed_u(5,"#interrupt-cells",4);
 seed_u(1,"index",fault==7?1:0);seed_u(2,"index",1);seed_u(1,"timeout-sec",30);seed_u(1,"samsung,syscon-phandle",101);
 if(fault!=8)seed_u(1,"enable-cl0-fiq",0);seed_u(2,"use_multistage_wdt",0);
 struct property names=makeprop("clock-names");names.type=2;names.count=2;strcpy(names.s,"rate_watchdog");strcpy(names.s+14,"gate_watchdog");setprop(nodes+1,names);
 struct property clocks=makeprop("clocks");clocks.type=1;clocks.count=4;clocks.u[0]=46;clocks.u[1]=fault==9?1253:1;clocks.u[2]=46;clocks.u[3]=fault==9?1:1253;setprop(nodes+1,clocks);
 if(fault==10)seed_s(1,"status","disabled");
 if(fault==11)seed_u(1,"use_multistage_wdt",0);
 if(fault==12)seed_u(1,"samsung,cluster-index",0);
 if(fault==13)nodes[1].parent=nodes+2;
 if(fault==14)nodes[3].phandle=0;
 if(fault==15)prop(nodes+1,"reg")->u[2]=0x80;
 if(fault==16)prop(nodes+1,"reg")->u[1]=0x10070000;
 if(fault==17)prop(nodes+1,"samsung,syscon-phandle")->u[0]=1;
 if(fault==18)prop(nodes+3,"#clock-cells")->u[0]=2;
 if(fault==19)prop(nodes+1,"clock-names")->count=3;
 if(fault==20)prop(nodes+1,"clocks")->count=3;
 if(fault==21)prop(nodes+3,"reg")->u[2]=0x100;
 if(fault==22)seed_s(2,"compatible","google,zuma-wdt");
 if(fault==23){struct property p=makeprop("reg");p.type=1;p.count=3;p.u[1]=0x10060080;p.u[2]=0x100;setprop(nodes+6,p);}
}
static void clean_refs(void){for(unsigned int i=0;i<7;i++)assert(nodes[i].refs==0);}
int main(void){
 (void)of_root;
 seed();struct device_node saved=nodes[2];
 assert(shiba_watchdog_core_init()==0&&applied==1);
 assert(of_device_is_compatible(nodes+1,"google,zuma-wdt"));
 assert(of_device_is_compatible(nodes+4,"google,zuma-pmu"));
 assert(!of_device_is_compatible(nodes+4,"syscon"));
 assert(!prop(nodes+1,"enable-cl0-fiq")&&!prop(nodes+1,"index"));
 u32 v;assert(of_property_read_u32(nodes+1,"samsung,cluster-index",&v)==0&&!v);
 assert(of_property_read_u32(nodes+1,"timeout-sec",&v)==0&&v==60);
 assert(prop(nodes+1,"clocks")->u[1]==1253&&prop(nodes+1,"clocks")->u[3]==1);
 assert(of_property_match_string(nodes+1,"clock-names","watchdog")==0&&of_property_match_string(nodes+1,"clock-names","watchdog_src")==1);
 assert(!memcmp(&saved,&nodes[2],sizeof(saved)));unsigned int total=construction;
 for(fault=1;fault<=28;fault++){
  if(fault==27)continue; /* apply failure below */
  seed();int ret=shiba_watchdog_core_init();assert(!applied&&!changes);assert(fault==1?ret==0:ret<0);clean_refs();
 }
 fault=0;
 for(fail_construction=1;fail_construction<=total;fail_construction++){
  seed();assert(shiba_watchdog_core_init()==-ENOMEM&&!applied&&!destroyed);
  late=true;assert(shiba_watchdog_core_cleanup()==0&&destroyed==1&&!changes);clean_refs();
 }
 fail_construction=0;fault=27;seed();
 if(!setjmp(panic_env)){shiba_watchdog_core_init();assert(!"failed DT apply must panic before population");}
 assert(panicked);
 printf("CL0 topology (RAM=%d USB=%d) passed 27 refused gates and %u construction failures\n",CONFIG_SHIBA_RAM_S2IDLE_TEST,CONFIG_SHIBA_USB_HANDOFF,total);
}

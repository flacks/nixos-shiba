/* Host OF/changeset boundary model; the adapter below is compiled unchanged. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <setjmp.h>
typedef uint32_t u32;
typedef uint32_t __be32;
#define cpu_to_be32(v) __builtin_bswap32(v)
#define be32_to_cpup(p) __builtin_bswap32(*(const u32 *)(p))
#define __init
#define __initdata
#define early_initcall(f)
#define core_initcall(f)
#define max(a,b) ((a)>(b)?(a):(b))
#define arch_initcall(f)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define IORESOURCE_MEM 1
#define OF_POPULATED 1
#define OF_OVERLAY 2
#define OF_DETACHED 4
#define GFP_KERNEL 0
#define U32_MAX UINT32_MAX
struct property {char *name;void *value;int length;struct property *next;};
struct device_node {struct device_node *parent,*child,*sibling;char *full_name;const char *name;u32 phandle;unsigned flags;int refs;bool attached;struct property *properties;};
struct resource {unsigned long start,end,flags;};
struct of_changeset {int unused;};
static struct device_node n[20], *of_root=n;
static unsigned nodes, calls, fail_call, queued, applied, destroyed, allocations, fail_alloc;
static bool late, panicked;static jmp_buf panic_env;
static struct {struct device_node *np;struct property *p;bool attach;} pending[100];
static void *kzalloc(size_t size,int flags){if(++allocations==fail_alloc)return NULL;return calloc(1,size);}
static char *kstrdup(const char *s,int flags){if(++allocations==fail_alloc)return NULL;return strdup(s);}
static void *kmemdup(const void *v,size_t size,int flags){if(++allocations==fail_alloc)return NULL;void *p=malloc(size);if(p)memcpy(p,v,size);return p;}
#define kfree free
#define kzalloc_obj(obj) kzalloc(sizeof(obj),GFP_KERNEL)
static struct property *prop(struct device_node *np,const char *name){if(!np)return NULL;for(struct property *p=np->properties;p;p=p->next)if(!strcmp(p->name,name))return p;return NULL;}
static const void *__of_get_property(struct device_node *np,const char *name,int *len){struct property *p=prop(np,name);if(p&&len)*len=p->length;return p?p->value:NULL;}
static int devtree_lock;
#define raw_spin_lock_irqsave(lock,flags) do{(void)(lock);(flags)=0;}while(0)
#define raw_spin_unlock_irqrestore(lock,flags) do{(void)(lock);(void)(flags);}while(0)
#define IS_ENABLED(option) 0
static void of_node_clear_flag(struct device_node *np,unsigned flag){np->flags&=~flag;}
static void __of_attach_node_sysfs(struct device_node *np){np->attached=true;}
static struct property *makeprop(const char *name,const void *v,size_t size){struct property *p=calloc(1,sizeof(*p));assert(p);p->name=strdup(name);p->value=malloc(size?size:1);assert(p->value);if(size)memcpy(p->value,v,size);p->length=size;return p;}
static void freeprop(struct property *p){free(p->name);free(p->value);free(p);}
static void setprop(struct device_node *np,struct property *p){struct property **q=&np->properties;while(*q&&strcmp((*q)->name,p->name))q=&(*q)->next;if(*q){struct property *old=*q;p->next=old->next;freeprop(old);}*q=p;}
static void seed_s(int id,const char *name,const char *v){setprop(n+id,makeprop(name,v,strlen(v)+1));}
static void seed_u(int id,const char *name,u32 v){v=cpu_to_be32(v);setprop(n+id,makeprop(name,&v,4));}
static void seed_a(int id,const char *name,const u32 *v,size_t count){u32 x[32];assert(count<=32);for(unsigned i=0;i<count;i++)x[i]=cpu_to_be32(v[i]);setprop(n+id,makeprop(name,x,count*4));}
static struct device_node *get(struct device_node *np){if(np)np->refs++;return np;}
static void of_node_put(struct device_node *np){if(np){assert(np->refs>0);np->refs--;}}
static struct device_node *of_find_node_by_path(const char *name){for(unsigned i=0;i<nodes;i++)if(n[i].attached&&!strcmp(n[i].full_name,name))return get(n+i);return NULL;}
static struct device_node *of_find_node_by_phandle(u32 handle){for(unsigned i=0;i<nodes;i++)if(n[i].attached&&n[i].phandle==handle)return get(n+i);return NULL;}
static struct device_node *next_node(struct device_node *prev){unsigned start=prev?prev-n+1:0;of_node_put(prev);for(unsigned i=start;i<nodes;i++)if(n[i].attached)return get(n+i);return NULL;}
#define for_each_of_allnodes(np) for(np=next_node(NULL);np;np=next_node(np))
static bool of_device_is_compatible(struct device_node *np,const char *s){struct property *p=prop(np,"compatible");if(!p)return false;for(char *v=p->value;v<(char *)p->value+p->length;v+=strlen(v)+1)if(!strcmp(v,s))return true;return false;}
static bool of_machine_is_compatible(const char *s){return of_device_is_compatible(of_root,s);}
static bool of_device_is_available(struct device_node *np){struct property *p=prop(np,"status");return np&&(!p||!strcmp(p->value,"okay")||!strcmp(p->value,"ok"));}
static bool of_node_check_flag(struct device_node *np,unsigned flag){return np->flags&flag;}
static struct property *of_find_property(struct device_node *np,const char *name,int *len){struct property *p=prop(np,name);if(p&&len)*len=p->length;return p;}
static int of_property_read_u32_array(struct device_node *np,const char *name,u32 *v,size_t count){struct property *p=prop(np,name);if(!p||p->length<count*4)return -EINVAL;for(unsigned i=0;i<count;i++)v[i]=be32_to_cpup((u32 *)p->value+i);return 0;}
static bool of_property_read_bool(struct device_node *np,const char *name){return prop(np,name)!=NULL;}
static int of_property_read_string(struct device_node *np,const char *name,const char **v){struct property *p=prop(np,name);if(!p||!p->length||((char *)p->value)[p->length-1])return -EINVAL;*v=p->value;return 0;}
static int of_property_read_u32(struct device_node *np,const char *name,u32 *v){return of_property_read_u32_array(np,name,v,1);}
static int of_property_count_u32_elems(struct device_node *np,const char *name){struct property *p=prop(np,name);return p&&!(p->length%4)?p->length/4:-EINVAL;}
static int of_address_to_resource(struct device_node *np,int index,struct resource *r){struct property *p=prop(np,"reg");if(!p||p->length<(index+1)*12)return -EINVAL;u32 *v=p->value+index*12;r->start=((uint64_t)be32_to_cpup(v)<<32)|be32_to_cpup(v+1);r->end=r->start+be32_to_cpup(v+2)-1;r->flags=IORESOURCE_MEM;return 0;}
static unsigned long resource_type(struct resource *r){return r->flags;}
static unsigned long resource_size(struct resource *r){return r->end-r->start+1;}
static void of_changeset_init(struct of_changeset *cs){assert(!queued);}
static int queue(struct device_node *np,struct property *p,bool attach){calls++;if(calls==fail_call){if(p)freeprop(p);return -ENOMEM;}assert(queued<100);pending[queued].np=get(np);pending[queued].p=p;pending[queued++].attach=attach;return 0;}
static struct device_node *of_changeset_create_node(struct of_changeset *cs,struct device_node *parent,const char *name){assert(nodes<20);struct device_node *np=n+nodes++;np->parent=parent;np->full_name=strdup(name);get(np);if(queue(np,NULL,true)){of_node_put(np);return NULL;}return np;}
static int of_add_property(struct device_node *np,struct property *p){assert(!np->attached);if(prop(np,p->name))return -EEXIST;setprop(np,p);return 0;}
static int of_changeset_add_prop_string(struct of_changeset *cs,struct device_node *np,const char *name,const char *s){return queue(np,makeprop(name,s,strlen(s)+1),false);}
static int of_changeset_update_prop_string(struct of_changeset *cs,struct device_node *np,const char *name,const char *s){assert(prop(np,name));return of_changeset_add_prop_string(cs,np,name,s);}
static int of_changeset_add_prop_u32_array(struct of_changeset *cs,struct device_node *np,const char *name,const u32 *v,size_t count){u32 x[32];assert(count<=32);for(unsigned i=0;i<count;i++)x[i]=cpu_to_be32(v[i]);return queue(np,makeprop(name,x,count*4),false);}
static int of_changeset_add_prop_u32(struct of_changeset *cs,struct device_node *np,const char *name,u32 v){return of_changeset_add_prop_u32_array(cs,np,name,&v,1);}
static int of_changeset_add_prop_bool(struct of_changeset *cs,struct device_node *np,const char *name){return queue(np,makeprop(name,NULL,0),false);}
static int of_changeset_add_prop_string_array(struct of_changeset *cs,struct device_node *np,const char *name,const char *const *v,size_t count){char b[128],*p=b;for(unsigned i=0;i<count;i++){assert(p+strlen(v[i])+1<b+sizeof(b));strcpy(p,v[i]);p+=strlen(p)+1;}return queue(np,makeprop(name,b,p-b),false);}
/* ACTUAL_ATTACH_NODE */
static int of_changeset_apply(struct of_changeset *cs){assert(!late);applied++;for(unsigned i=0;i<queued;i++){struct device_node *np=pending[i].np;if(pending[i].attach){__of_attach_node(np);}else{setprop(np,pending[i].p);pending[i].p=NULL;}}return fail_call==999?-EIO:0;}
static void of_changeset_destroy(struct of_changeset *cs){assert(late);destroyed++;while(queued){unsigned i=--queued;if(pending[i].p)freeprop(pending[i].p);of_node_put(pending[i].np);}}
static void panic(const char *s,...){panicked=true;longjmp(panic_env,1);}
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
/* ACTUAL_SOURCE */
/* Model CCF name uniqueness and provider publication, not clock hardware. */
struct clk_hw {const char *name;unsigned long rate;struct device_node *provider;};
static struct clk_hw registered_clocks[4];
static unsigned clock_count;
#define ERR_PTR(error) ((void *)(intptr_t)(error))
#define IS_ERR(ptr) ((uintptr_t)(ptr)>=(uintptr_t)-4095)
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
static struct clk_hw *clk_hw_register_fixed_rate_with_accuracy(void *dev,const char *name,const char *parent,unsigned long flags,unsigned long rate,unsigned long accuracy){
 assert(!dev&&!parent&&!flags&&!accuracy&&name);
 for(unsigned i=0;i<clock_count;i++)if(!strcmp(registered_clocks[i].name,name))return ERR_PTR(-EEXIST);
 assert(clock_count<ARRAY_SIZE(registered_clocks));
 struct clk_hw *hw=&registered_clocks[clock_count++];*hw=(struct clk_hw){.name=name,.rate=rate};return hw;
}
static void of_clk_hw_simple_get(void){}
static int of_clk_add_hw_provider(struct device_node *np,void (*get)(void),struct clk_hw *hw){assert(np->phandle&&get==of_clk_hw_simple_get);hw->provider=np;return 0;}
static void clk_hw_unregister_fixed_rate(struct clk_hw *hw){assert(clock_count&&hw==&registered_clocks[clock_count-1]);clock_count--;}
/* ACTUAL_FIXED_CLOCK_SETUP */
static void seed(void){
 memset(n,0,sizeof(n));nodes=11;calls=queued=applied=destroyed=allocations=0;late=panicked=false;
 clock_count=0;assert(!IS_ERR(clk_hw_register_fixed_rate_with_accuracy(NULL,"shiba-usb-nominal-ref",NULL,0,19200000,0)));
 const char *names[]={"/","/ufs@13200000","/system-controller@15460000","/interrupt-controller@10400000","/sysreg_ufs@13020000","/fixedregulator@0","/pinctrl@13060000","/pinctrl@10840000","/pinctrl@10840000/gpp0","/pinctrl@13060000/ufs-rst-n","/pinctrl@13060000/ufs-refclk-out"};
 for(unsigned i=0;i<nodes;i++){n[i].full_name=strdup(names[i]);n[i].attached=true;n[i].phandle=i+1;n[i].parent=i?n:NULL;}
 n[8].parent=n+7;n[9].parent=n[10].parent=n+6;
 seed_s(0,"compatible","google,ZUMA SHIBA");seed_u(0,"#address-cells",2);seed_u(0,"#size-cells",1);
 seed_s(1,"compatible","samsung,exynos-ufs");seed_s(2,"compatible","google,zuma-pmu");seed_s(3,"compatible","arm,gic-v3");seed_u(3,"#interrupt-cells",4);
 seed_s(4,"compatible","google,zuma-sysreg-ufs\0syscon");
 /* seed_s models one string, seed a real compatible string list here. */
 setprop(n+4,makeprop("compatible","google,zuma-sysreg-ufs\0syscon",sizeof("google,zuma-sysreg-ufs\0syscon")));
 seed_s(5,"compatible","regulator-fixed");seed_s(5,"regulator-name","ufs-vcc");setprop(n+5,makeprop("enable-active-high",NULL,0));
 seed_s(6,"compatible","google,zuma-pinctrl");seed_s(7,"compatible","google,zuma-pinctrl");
 seed_a(1,"reg",(u32[]){0,0x13200000,0x200,0,0x13201100,0x2000,0,0x13280000,0x8000,0,0x132a0000,0xa014,0,0x13204000,0x4000,0,0x13208000,0x804},18);
 seed_a(2,"reg",(u32[]){0,0x15460000,0x10000},3);seed_a(4,"reg",(u32[]){0,0x13020000,0x1000},3);
 seed_a(6,"reg",(u32[]){0,0x13060000,0x1000},3);seed_a(7,"reg",(u32[]){0,0x10840000,0x1000},3);
 seed_a(1,"interrupts",(u32[]){0,466,4,0},4);seed_a(1,"pinctrl-0",(u32[]){10,11},2);seed_u(1,"vcc-supply",6);setprop(n+1,makeprop("dma-coherent",NULL,0));
 seed_a(5,"gpio",(u32[]){9,1,0},3);seed_s(9,"samsung,pins","gph5-1");seed_s(10,"samsung,pins","gph5-0");seed_u(9,"samsung,pin-function",2);seed_u(10,"samsung,pin-function",2);
}
static void cleanup(void){for(unsigned i=0;i<nodes;i++){while(n[i].properties){struct property *p=n[i].properties;n[i].properties=p->next;freeprop(p);}free(n[i].full_name);}for(unsigned i=0;i<queued;i++)if(pending[i].p)freeprop(pending[i].p);}
static struct device_node *node(const char *path){struct device_node *np=of_find_node_by_path(path);assert(np);of_node_put(np);return np;}
static void verify(void){
 assert(applied==1&&!of_device_is_available(n+1));assert(of_device_is_compatible(n+2,"google,zuma-pmu"));
 const char *paths[]={"/shiba-ufs-handoff/clock-unipro","/shiba-ufs-handoff/clock-core","/shiba-ufs-handoff/clock-ref","/shiba-ufs-handoff/phy@13204000"};
 struct device_node *providers[4];for(unsigned i=0;i<4;i++){providers[i]=node(paths[i]);struct device_node *p=of_find_node_by_phandle(providers[i]->phandle);assert(p==providers[i]);of_node_put(p);}
 struct device_node *host=node("/shiba-ufs-handoff/ufs@13200000"),*phy=providers[3];u32 v[12];
 assert(of_device_is_compatible(host,"google,zumapro-ufs")&&of_device_is_compatible(phy,"google,zumapro-ufs-phy"));
 assert(!of_property_read_u32(providers[0],"clock-frequency",v)&&v[0]==178000000);assert(!of_property_read_u32(providers[1],"clock-frequency",v)&&v[0]==267000000);assert(!of_property_read_u32(providers[2],"clock-frequency",v)&&v[0]==38400000);
 for(unsigned i=0;i<3;i++){
  struct clk_hw *hw=_of_fixed_clk_setup(providers[i]);
  if(IS_ERR(hw)){fprintf(stderr,"fixed-clock provider %s (cached name %s) failed: %d\n",paths[i],providers[i]->name,PTR_ERR(hw));assert(!IS_ERR(hw));}
  assert(hw->provider==providers[i]);assert(!of_property_read_u32(providers[i],"clock-frequency",v)&&hw->rate==v[0]);
 }
 assert(clock_count==4);
 assert(!of_property_read_u32_array(host,"interrupts",v,4)&&v[0]==0&&v[1]==466&&v[2]==4&&v[3]==0);
 assert(!of_property_read_u32_array(host,"samsung,sysreg",v,2)&&v[0]==5&&v[1]==0x710);
 assert(!of_property_read_u32_array(host,"pinctrl-0",v,2)&&v[0]==10&&v[1]==11);
 assert(!of_property_read_u32(host,"vcc-supply",v)&&v[0]==6);
 assert(!of_property_read_u32(phy,"samsung,pmu-syscon",v)&&v[0]==3);
 assert(!of_property_read_u32(host,"phys",v)&&v[0]==phy->phandle);
 assert(!of_property_read_u32_array(host,"clocks",v,6));for(unsigned i=0;i<6;i++)assert(v[i]==providers[i==1?0:1]->phandle);
 assert(!prop(host,"iommus")&&!prop(host,"power-domains")&&prop(host,"dma-coherent"));
 for(unsigned i=0;i<11;i++)assert(n[i].refs==(i==1?1:0));
}
int main(void){
 seed();fail_call=fail_alloc=0;n[3].flags=OF_POPULATED;assert(!shiba_ufs_handoff_init());verify();unsigned total=calls,alloc_total=allocations;cleanup();
 for(unsigned i=1;i<=total;i++){seed();fail_call=i;assert(shiba_ufs_handoff_init()<0);assert(!applied);late=true;shiba_ufs_handoff_cleanup();assert(destroyed==1);cleanup();}
 fail_call=0;for(unsigned i=1;i<=alloc_total;i++){seed();fail_alloc=i;assert(shiba_ufs_handoff_init()<0);assert(!applied);late=true;shiba_ufs_handoff_cleanup();assert(destroyed==1);cleanup();}fail_alloc=0;
 for(unsigned fault=1;fault<=26;fault++){
  seed();
  switch(fault){
  case 1:seed_s(0,"compatible","google,other");break;
  case 2:seed_u(0,"#address-cells",1);break;
  case 3:seed_u(0,"#size-cells",2);break;
  case 4:seed_s(1,"compatible","google,gs101-ufs");break;
  case 5:seed_s(2,"compatible","syscon");break;
  case 6:seed_u(3,"#interrupt-cells",3);break;
  case 7:seed_a(1,"interrupts",(u32[]){0,465,4,0},4);break;
  case 8:seed_a(1,"interrupts",(u32[]){0,466,4},3);break;
  case 9:seed_s(4,"compatible","syscon");break;
  case 10:seed_a(5,"gpio",(u32[]){9,0,0},3);break;
  case 11:seed_a(5,"gpio",(u32[]){9,1,1},3);break;
  case 12:seed_u(1,"vcc-supply",7);break;
  case 13:seed_s(9,"samsung,pins","gph5-0");break;
  case 14:seed_u(10,"samsung,pin-function",1);break;
  case 15:n[8].parent=n;break;
  case 16:n[9].parent=n;break;
  case 17:n[6].flags=OF_POPULATED;break;
  case 18:n[1].phandle=0;break;
  case 19:seed_a(1,"reg",(u32[]){0,0x13200000,0x200},3);break;
  case 20:seed_a(6,"reg",(u32[]){0,0x13060000,0x2000},3);break;
  case 21:n[10].phandle=U32_MAX-2;seed_a(1,"pinctrl-0",(u32[]){10,U32_MAX-2},2);break;
  case 22:n[11].full_name=strdup("/conflict");n[11].attached=true;n[11].parent=n;nodes=12;seed_a(11,"reg",(u32[]){0,0x13204000,0x4000},3);break;
  case 23:n[11].full_name=strdup("/shiba-ufs-handoff");n[11].attached=true;n[11].parent=n;nodes=12;break;
  case 24:n[11].full_name=strdup("/other-supply");n[11].attached=true;n[11].parent=n;nodes=12;seed_s(11,"compatible","regulator-fixed");seed_a(11,"gpio",(u32[]){9,2,0},3);break;
  case 25:seed_s(5,"status","disabled");break;
  case 26:n[10].attached=false;break;
  }
  bool must_panic=(fault>=2&&fault<=20)||fault>=22;
  if(!setjmp(panic_env)){int ret=shiba_ufs_handoff_init();assert(!must_panic);assert(fault==1?ret==0:ret<0);}
  else assert(must_panic&&panicked&&!late);
  assert(!applied&&!calls);cleanup();
 }
 seed();fail_call=999;if(!setjmp(panic_env)){shiba_ufs_handoff_init();assert(false);}assert(panicked&&applied==1);cleanup();
 printf("UFS topology: 3 distinct fixed-clock providers, %u construction + %u allocation failures, 26 gates and apply-panic pass; actual OF attach/clock setup, CCF boundary modeled\n",total,alloc_total);
}

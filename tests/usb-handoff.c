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
#define arch_initcall(f)
/* Model only the two opt-ins in the handoff. Unknown options must fail to compile. */
enum { CONFIG_SHIBA_USB_RECONNECT = 0, CONFIG_SHIBA_BOOTLOADER_REBOOT = 0 };
#define IS_ENABLED(option) (option)
#define __free(type) __attribute__((cleanup(cleanup_##type)))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define IORESOURCE_MEM 1
#define OF_POPULATED 1
#define GFP_KERNEL 0
#define U32_MAX UINT32_MAX
struct property {char *name;void *value;int length;struct property *next;};
struct device_node {struct device_node *parent;char *full_name;u32 phandle;unsigned flags;int refs;bool attached;struct property *properties;};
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
static struct property *makeprop(const char *name,const void *v,size_t size){struct property *p=calloc(1,sizeof(*p));assert(p);p->name=strdup(name);p->value=malloc(size?size:1);assert(p->value);if(size)memcpy(p->value,v,size);p->length=size;return p;}
static void freeprop(struct property *p){free(p->name);free(p->value);free(p);}
static void setprop(struct device_node *np,struct property *p){struct property **q=&np->properties;while(*q&&strcmp((*q)->name,p->name))q=&(*q)->next;if(*q){struct property *old=*q;p->next=old->next;freeprop(old);}*q=p;}
static void seed_s(int id,const char *name,const char *v){setprop(n+id,makeprop(name,v,strlen(v)+1));}
static void seed_u(int id,const char *name,u32 v){v=cpu_to_be32(v);setprop(n+id,makeprop(name,&v,4));}
static void seed_a(int id,const char *name,const u32 *v,size_t count){u32 x[32];assert(count<=32);for(unsigned i=0;i<count;i++)x[i]=cpu_to_be32(v[i]);setprop(n+id,makeprop(name,x,count*4));}
static struct device_node *get(struct device_node *np){if(np)np->refs++;return np;}
static void of_node_put(struct device_node *np){if(np){assert(np->refs>0);np->refs--;}}
static void cleanup_device_node(struct device_node **np){of_node_put(*np);}
static struct device_node *of_find_node_by_path(const char *name){for(unsigned i=0;i<nodes;i++)if(n[i].attached&&!strcmp(n[i].full_name,name))return get(n+i);return NULL;}
static struct device_node *of_find_node_by_phandle(u32 handle){for(unsigned i=0;i<nodes;i++)if(n[i].attached&&n[i].phandle==handle)return get(n+i);return NULL;}
static struct device_node *next_node(struct device_node *prev){unsigned start=prev?prev-n+1:0;of_node_put(prev);for(unsigned i=start;i<nodes;i++)if(n[i].attached)return get(n+i);return NULL;}
#define for_each_of_allnodes(np) for(np=next_node(NULL);np;np=next_node(np))
static bool of_device_is_compatible(struct device_node *np,const char *s){struct property *p=prop(np,"compatible");if(!p)return false;for(char *v=p->value;v<(char *)p->value+p->length;v+=strlen(v)+1)if(!strcmp(v,s))return true;return false;}
static bool of_machine_is_compatible(const char *s){return of_device_is_compatible(of_root,s);}
static struct device_node *of_find_compatible_node(struct device_node *from,const char *type,const char *s){
 assert(!type);
 for(struct device_node *np=next_node(from);np;np=next_node(np))
  if(of_device_is_compatible(np,s))return np;
 return NULL;
}
static unsigned of_get_child_count(const struct device_node *parent){
 unsigned count=0;
 for(unsigned i=0;i<nodes;i++)if(n[i].attached&&n[i].parent==parent)count++;
 return count;
}
static bool of_device_is_available(struct device_node *np){struct property *p=prop(np,"status");return np&&(!p||!strcmp(p->value,"okay")||!strcmp(p->value,"ok"));}
static bool of_node_check_flag(struct device_node *np,unsigned flag){return np->flags&flag;}
static struct property *of_find_property(struct device_node *np,const char *name,int *len){struct property *p=prop(np,name);if(p&&len)*len=p->length;return p;}
static int of_property_read_u32_array(struct device_node *np,const char *name,u32 *v,size_t count){struct property *p=prop(np,name);if(!p||p->length<count*4)return -EINVAL;for(unsigned i=0;i<count;i++)v[i]=be32_to_cpup((u32 *)p->value+i);return 0;}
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
static int of_changeset_apply(struct of_changeset *cs){assert(!late);applied++;for(unsigned i=0;i<queued;i++){struct device_node *np=pending[i].np;if(pending[i].attach){np->attached=true;struct property *p=prop(np,"phandle");np->phandle=p?be32_to_cpup(p->value):0;}else{setprop(np,pending[i].p);pending[i].p=NULL;}}return fail_call==999?-EIO:0;}
static void of_changeset_destroy(struct of_changeset *cs){assert(late);destroyed++;while(queued){unsigned i=--queued;if(pending[i].p)freeprop(pending[i].p);of_node_put(pending[i].np);}}
static void panic(const char *s,...){panicked=true;longjmp(panic_env,1);}
#define pr_info(...) ((void)0)
#define pr_err(...) ((void)0)
/* ACTUAL_SOURCE */
static void seed(void){
 memset(n,0,sizeof(n));nodes=6;calls=queued=applied=destroyed=allocations=0;late=panicked=false;
 const char *names[]={"/","/usb@11210000","/usb@11210000/dwc3","/phy@11100000","/system-controller@15460000","/interrupt-controller@10400000"};
 for(unsigned i=0;i<nodes;i++){n[i].full_name=strdup(names[i]);n[i].attached=true;n[i].phandle=i+1;n[i].parent=i?n:NULL;}
 n[2].parent=n+1;
 seed_s(0,"compatible","google,ZUMA SHIBA");seed_u(0,"#address-cells",2);seed_u(0,"#size-cells",1);
 seed_s(1,"compatible","samsung,exynos9-dwusb");seed_s(2,"compatible","synopsys,dwc3");seed_s(3,"compatible","samsung,exynos-usbdrd-phy");
 seed_s(4,"compatible","samsung,gs101-pmu");seed_s(5,"compatible","arm,gic-v3");seed_u(5,"#interrupt-cells",4);
 seed_a(1,"reg",(u32[]){0,0x11210000,0x10000},3);seed_a(2,"reg",(u32[]){0,0x11210000,0x10000},3);
 seed_a(3,"reg",(u32[]){0,0x11100000,0x200,0,0x11110000,0x200,0,0x11120000,0x200,0,0x11130000,0x800,0,0x11140000,0x800,0,0x11210000,0x10000},18);
 seed_a(4,"reg",(u32[]){0,0x15460000,0x10000},3);seed_a(5,"reg",(u32[]){0,0x10400000,0x10000,0,0x10440000,0x200000},6);
 seed_a(1,"interrupts",(u32[]){0,402,4,0},4);seed_a(2,"interrupts",(u32[]){0,402,4,0},4);seed_u(3,"phy_ref_clock",19200000);
}
static void cleanup(void){for(unsigned i=0;i<nodes;i++){while(n[i].properties){struct property *p=n[i].properties;n[i].properties=p->next;freeprop(p);}free(n[i].full_name);}for(unsigned i=0;i<queued;i++)if(pending[i].p)freeprop(pending[i].p);}
static struct device_node *node(const char *path){struct device_node *np=of_find_node_by_path(path);assert(np);of_node_put(np);return np;}
static void verify(void){
 assert(applied==1);assert(!of_device_is_available(n+1)&&!of_device_is_available(n+2)&&!of_device_is_available(n+3));
 assert(of_device_is_compatible(n+4,"google,zuma-pmu"));assert(!of_device_is_compatible(n+4,"samsung,gs101-pmu"));
 struct device_node *clk=node("/shiba-usb-handoff/clock"),*hs=node("/shiba-usb-handoff/phy@11110000"),*link=node("/shiba-usb-handoff/phy@11100000"),*usb=node("/shiba-usb-handoff/usb@11210000");
 assert(clk->phandle&&hs->phandle&&link->phandle);assert(clk->phandle!=hs->phandle&&hs->phandle!=link->phandle);
 struct device_node *providers[]={clk,hs,link};for(unsigned i=0;i<3;i++){struct device_node *p=of_find_node_by_phandle(providers[i]->phandle);assert(p==providers[i]);of_node_put(p);}
 u32 v[8];assert(!of_property_read_u32(clk,"clock-frequency",v)&&v[0]==19200000);
 assert(of_device_is_compatible(hs,"samsung,exynos2200-eusb2-phy")&&!of_device_is_compatible(hs,"google,zuma-eusb2-phy"));
 assert(of_device_is_compatible(link,"google,zuma-usb32drd-phy"));
 assert(!of_property_read_u32(link,"phys",v)&&v[0]==hs->phandle);
 assert(!of_property_read_u32(link,"samsung,pmu-syscon",v)&&v[0]==n[4].phandle);
 assert(!of_property_read_u32_array(usb,"phys",v,2)&&v[0]==link->phandle&&v[1]==0);
 assert(!of_property_read_u32_array(usb,"interrupts",v,4)&&v[0]==0&&v[1]==402&&v[2]==4&&v[3]==0);
 assert(!strcmp(prop(usb,"dr_mode")->value,"peripheral")&&!strcmp(prop(usb,"maximum-speed")->value,"high-speed"));
 assert(of_device_is_compatible(usb,"snps,dwc3")&&!of_device_is_compatible(usb,"google,shiba-dwc3-handoff"));
 assert(!prop(usb,"usb-role-switch")&&!of_get_child_count(usb)&&!of_get_child_count(n+4));
 assert(!prop(usb,"iommus")&&!prop(usb,"power-domains")&&!prop(hs,"vdd-supply"));
}
int main(void){
 seed();fail_call=fail_alloc=0;assert(!shiba_usb_handoff_init());verify();unsigned total=calls, alloc_total=allocations;assert(total>20&&alloc_total==9);cleanup();
 for(unsigned i=1;i<=total;i++){seed();fail_call=i;assert(shiba_usb_handoff_init()<0);assert(!applied);late=true;shiba_usb_handoff_cleanup();assert(destroyed==1);cleanup();}
 fail_call=0;for(unsigned i=1;i<=alloc_total;i++){seed();fail_alloc=i;assert(shiba_usb_handoff_init()<0);assert(!applied);late=true;shiba_usb_handoff_cleanup();assert(destroyed==1);cleanup();}fail_alloc=0;
 for(unsigned fault=1;fault<=22;fault++){
  seed();
  switch(fault){
  case 1:seed_s(0,"compatible","google,other");break;
  case 2:seed_u(0,"#address-cells",1);break;
  case 3:seed_u(0,"#size-cells",2);break;
  case 4:seed_s(1,"compatible","snps,dwc3");break;
  case 5:seed_s(2,"compatible","snps,dwc3");break;
  case 6:seed_s(3,"compatible","google,zuma-eusb2-phy");break;
  case 7:seed_s(4,"compatible","google,zuma-pmu");break;
  case 8:seed_s(5,"compatible","arm,gic-400");break;
  case 9:n[2].parent=n;break;
  case 10:n[3].flags=OF_POPULATED;break;
  case 11:n[4].flags=OF_POPULATED;break;
  case 12:n[4].phandle=0;break;
  case 13:n[5].phandle=0;break;
  case 14:seed_u(3,"phy_ref_clock",26000000);break;
  case 15:seed_a(1,"interrupts",(u32[]){0,401,4,0},4);break;
  case 16:seed_u(5,"#interrupt-cells",3);break;
  case 17:seed_s(1,"status","disabled");break;
  case 18:seed_a(3,"reg",(u32[]){0,0x11100000,0x200},3);break;
  case 19:seed_a(4,"reg",(u32[]){0,0x15460000,0x20000},3);break;
  case 20:n[5].phandle=U32_MAX-2;break;
  case 21:n[6].full_name=strdup("/unexpected-owner");n[6].attached=true;n[6].parent=n;nodes=7;seed_a(6,"reg",(u32[]){0,0x11110000,0x200},3);break;
  case 22:n[6].full_name=strdup("/shiba-usb-handoff");n[6].attached=true;n[6].parent=n;nodes=7;break;
  }
  int ret=shiba_usb_handoff_init();assert(fault==1?ret==0:ret<0);assert(!applied&&!calls);cleanup();
 }
 seed();fail_call=999;if(!setjmp(panic_env)){shiba_usb_handoff_init();assert(false);}assert(panicked&&applied==1);cleanup();
 printf("USB topology: success, %u construction + %u allocation failures, 22 gates and apply-panic pass; OF boundaries modeled\n",total,alloc_total);
}

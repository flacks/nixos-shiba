/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdbool.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define __iomem
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) ((UINT32_MAX>>(31-(h))) & (UINT32_MAX<<(l)))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p)||IS_ERR(p))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define GFP_KERNEL 0
#define IORESOURCE_MEM 0
#define EPROBE_DEFER 517
#define CLK_GET_RATE_NOCACHE BIT(6)
#define CLK_IGNORE_UNUSED BIT(3)
#define struct_size(p,m,n) (sizeof(*(p))+sizeof((p)->m[0])*(n))
#define dev_err log_error
static u64 div_u64(u64 n,u32 d){return n/d;}
struct device_node {int id;};
struct device {struct device_node *of_node;void *pm_domain,*data;};
struct platform_device {struct device dev;};
struct resource {unsigned long start,end;};
struct regmap {int unused;};
struct clk_hw;
struct clk_ops {
 int (*prepare)(struct clk_hw *);void (*unprepare)(struct clk_hw *);
 int (*enable)(struct clk_hw *);void (*disable)(struct clk_hw *);
 int (*is_enabled)(struct clk_hw *);
 unsigned long (*recalc_rate)(struct clk_hw *,unsigned long);
};
struct clk_init_data {const char *name;const struct clk_ops *ops;const struct clk_hw *const *parent_hws;unsigned int num_parents;unsigned long flags;};
struct clk_hw {const struct clk_init_data *init;};
struct clk {struct clk_hw hw;int index;};
struct clk_bulk_data {const char *id;struct clk *clk;};
struct clk_hw_onecell_data {unsigned int num;struct clk_hw *hws[];};
static struct device_node node={.id=1},pmu_node={.id=2};
static struct regmap pmu_map;
static struct resource mem,pmu_resource;
static struct clk inputs[2];
static unsigned long input_rates[2];
static u32 regs[0x8000/4],original[0x8000/4],power[2];
static const unsigned int gates[]={0x2000,0x204c,0x2080,0x20a4,0x20a0,0x20b8,0x20d8,0x2004,0x2090,0x20dc,0x20e4};
static const unsigned int qch_offsets[]={0x3000,0x30a8,0x30b8,0x30bc,0x30c0};
static unsigned int writes,reads,pmu_reads,corrupt_write,readback_due,mutate_read;
static int errors,pm_enabled,pm_usage,pm_suspend_attempts,bulk,exclusive[2],registered,provider,node_refs;
static unsigned int alloc_calls,action_calls,register_calls,name_count,mutate_on_register;
static int fail_alloc,fail_action,fail_pm_enable,fail_pm_get,fail_clock_get,fail_rate_index,fail_bulk,fail_register,fail_provider,fail_map,fail_syscon,fail_pmu_read,fail_name;
static bool missing_clock,extra_resource,pmu_syscon,bad_resource,missing_hw;
static const char *bad_property;
static int clock_count,name_count_prop,domain_count,clock_cells;
static bool atomic_context;
static void *allocated;
static struct platform_device pdev;
struct cleanup {void (*fn)(void *);void *data;};
static struct cleanup actions[64];static unsigned int action_count;
struct registration {struct clk_hw *hw;const struct clk_ops *ops;const struct clk_hw *parent;};
static struct registration clocks[4];
static char names[4][80];
static void action(void (*fn)(void *),void *data){assert(action_count<ARRAY_SIZE(actions));actions[action_count++]=(struct cleanup){fn,data};}
static void devres(void){while(action_count){struct cleanup a=actions[--action_count];a.fn(a.data);}allocated=NULL;}
static void log_error(struct device *d,const char *fmt,...){errors++;}
static void *devm_kzalloc(struct device *d,size_t n,int flags){alloc_calls++;if((int)alloc_calls==fail_alloc)return NULL;void *p=calloc(1,n);assert(p);action(free,p);if(!allocated)allocated=p;return p;}
static int devm_add_action_or_reset(struct device *d,void (*fn)(void *),void *data){action_calls++;if((int)action_calls==fail_action){fn(data);return -ENOMEM;}action(fn,data);return 0;}
static unsigned long resource_size(struct resource *r){return r->end-r->start+1;}
static struct resource *platform_get_resource(struct platform_device *p,int t,int i){if(!i)return &mem;return extra_resource?&mem:NULL;}
static void *devm_platform_ioremap_resource(struct platform_device *p,int i){assert(!i);return fail_map?ERR_PTR(fail_map):regs;}
static bool of_property_present(struct device_node *n,const char *s){if(n==&pmu_node)return bad_property&&!strcmp(s,bad_property);return !strcmp(s,"power-domains") || !strcmp(s,"samsung,pmu-syscon");}
static bool of_property_read_bool(struct device_node *n,const char *s){return of_property_present(n,s);}
static int of_count_phandle_with_args(struct device_node *n,const char *s,const char *cells){return !strcmp(s,"clocks")?clock_count:!strcmp(s,"power-domains")?domain_count:1;}
static int of_property_count_strings(struct device_node *n,const char *s){return name_count_prop;}
static int of_property_match_string(struct device_node *n,const char *s,const char *v){return !strcmp(v,"oscclk")?0:1;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v){assert(!strcmp(s,"#clock-cells"));*v=clock_cells;return 0;}
static struct device_node *of_parse_phandle(struct device_node *n,const char *s,int i){assert(!strcmp(s,"samsung,pmu-syscon"));node_refs++;return &pmu_node;}
static void of_node_put(struct device_node *n){assert(n==&pmu_node && node_refs==1);node_refs--;}
static bool of_device_is_compatible(struct device_node *n,const char *s){return n==&pmu_node && pmu_syscon && !strcmp(s,"syscon");}
static int of_address_to_resource(struct device_node *n,int i,struct resource *r){assert(n==&pmu_node);if(i)return -ENOENT;*r=pmu_resource;return 0;}
static struct regmap *syscon_node_to_regmap(struct device_node *n){assert(node_refs==1);return fail_syscon?ERR_PTR(fail_syscon):&pmu_map;}
static int regmap_read(struct regmap *m,unsigned int off,u32 *v){assert(!atomic_context && m==&pmu_map);pmu_reads++;if((int)pmu_reads==fail_pmu_read)return -EIO;assert(off==0x2a80||off==0x2a84);*v=power[(off-0x2a80)/4];return 0;}
static int devm_clk_bulk_get(struct device *d,unsigned int n,struct clk_bulk_data *clks){assert(n==2 && !strcmp(clks[0].id,"oscclk") && !strcmp(clks[1].id,"alt"));for(unsigned int i=0;i<n;i++)clks[i].clk=missing_clock?NULL:&inputs[i];return fail_clock_get;}
static int clk_rate_exclusive_get(struct clk *c){assert(!atomic_context);if(c->index==fail_rate_index)return -EIO;exclusive[c->index]++;return 0;}
static void clk_rate_exclusive_put(struct clk *c){assert(exclusive[c->index]==1);exclusive[c->index]--;}
static int clk_bulk_prepare_enable(unsigned int n,struct clk_bulk_data *clks){assert(!atomic_context && pm_usage==1 && exclusive[0]==1 && exclusive[1]==1);if(fail_bulk)return fail_bulk;bulk++;return 0;}
static void clk_bulk_disable_unprepare(unsigned int n,struct clk_bulk_data *clks){assert(!registered && !provider && bulk==1);bulk--;}
static unsigned long clk_get_rate(struct clk *c){assert(!atomic_context && bulk==1);return input_rates[c->index];}
static struct clk_hw *__clk_get_hw(struct clk *c){return missing_hw?NULL:&c->hw;}
static void disable_pm(void *d){assert(!pm_usage);pm_enabled--;}
static int devm_pm_runtime_enable(struct device *d){if(fail_pm_enable)return fail_pm_enable;pm_enabled++;action(disable_pm,d);return 0;}
static int pm_runtime_resume_and_get(struct device *d){if(fail_pm_get)return fail_pm_get;assert(pm_enabled==1);pm_usage++;return 0;}
static int pm_runtime_put_sync(struct device *d){pm_suspend_attempts++;assert(!registered && !provider && !bulk && !exclusive[0] && !exclusive[1]);pm_usage--;return 0;}
static void pm_runtime_put_noidle(struct device *d){assert(!registered && !provider && !bulk && !exclusive[0] && !exclusive[1] && pm_usage==1);pm_usage--;}
static const char *dev_name(struct device *d){return "hsi0";}
static char *devm_kasprintf(struct device *d,int gfp,const char *fmt,...){assert(name_count<4);if((int)name_count+1==fail_name)return NULL;va_list ap;va_start(ap,fmt);vsnprintf(names[name_count],sizeof(names[0]),fmt,ap);va_end(ap);return names[name_count++];}
static void unregister_clock(void *data){assert(!provider && registered>0 && pm_usage==1 && bulk==1);registered--;}
static int devm_clk_hw_register(struct device *d,struct clk_hw *hw){register_calls++;if((int)register_calls==fail_register)return -EIO;unsigned int i=registered;assert(i<4);const struct clk_init_data *init=hw->init;assert(init->num_parents==1 && (init->flags&CLK_GET_RATE_NOCACHE) && (init->flags&CLK_IGNORE_UNUSED));const struct clk_hw *parent=*init->parent_hws;int index=parent==&inputs[0].hw?0:1;assert(parent==&inputs[index].hw && index==(i!=0));clocks[i]=(struct registration){hw,init->ops,parent};if(register_calls==mutate_on_register)regs[0x1804/4]^=1;unsigned long rate=init->ops->recalc_rate(hw,input_rates[index]);if(!mutate_on_register)assert(rate>0);registered++;action(unregister_clock,hw);return 0;}
static void unregister_provider(void *data){assert(provider==1 && registered==4);provider--;}
static struct clk_hw *of_clk_hw_onecell_get(void *args,void *data){return NULL;}
static int devm_of_clk_add_hw_provider(struct device *d,struct clk_hw *(*fn)(void *,void *),void *data){assert(registered==4);if(fail_provider)return fail_provider;struct clk_hw_onecell_data *one=data;assert(one->num==4);for(unsigned int i=0;i<4;i++)assert(one->hws[i]==clocks[i].hw);provider++;action(unregister_provider,data);return 0;}
static unsigned int offset(const void *p){assert((const char *)p>=(char *)regs && (const char *)p<(char *)regs+sizeof(regs));return ((const char *)p-(char *)regs)/4;}
static u32 readl(const void *p){assert(pm_usage==1 && bulk==1);reads++;if(reads==mutate_read)regs[0x1804/4]^=1;u32 v=regs[offset(p)];if(readback_due){readback_due=0;return ~v;}return v;}
static void writel(u32 value,void *p){assert(!atomic_context && !registered && !provider && pm_usage==1 && bulk==1 && exclusive[0]==1 && exclusive[1]==1);unsigned int off=offset(p)*4;bool known=false;for(unsigned int i=0;i<ARRAY_SIZE(gates);i++)known|=off==gates[i];assert(known);writes++;regs[off/4]=value;if(writes==corrupt_write)readback_due=1;}
/* ACTUAL */
static void setup(void){
 assert(!action_count);memset(regs,0,sizeof(regs));memset(clocks,0,sizeof(clocks));
 mem=(struct resource){0x11000000,0x11007fff};pmu_resource=(struct resource){0x15460000,0x1546ffff};
 pdev=(struct platform_device){.dev={.of_node=&node,.pm_domain=&node}};
 inputs[0].index=0;inputs[1].index=1;input_rates[0]=24576000;input_rates[1]=217000000;
 regs[0x10c/4]=0xa0c80401;regs[0x600/4]=0x10;regs[0x1000/4]=1;regs[0x1804/4]=31;regs[0x180c/4]=1;
 for(unsigned int i=0;i<ARRAY_SIZE(gates);i++)regs[gates[i]/4]=0x00200000|BIT(9);
 for(unsigned int i=0;i<ARRAY_SIZE(qch_offsets);i++)regs[qch_offsets[i]/4]=2;
 memcpy(original,regs,sizeof(regs));power[0]=power[1]=1;
 writes=reads=pmu_reads=corrupt_write=readback_due=mutate_read=0;
 errors=pm_enabled=pm_usage=pm_suspend_attempts=bulk=registered=provider=node_refs=0;exclusive[0]=exclusive[1]=0;
 alloc_calls=action_calls=register_calls=name_count=mutate_on_register=0;fail_alloc=fail_action=fail_pm_enable=fail_pm_get=fail_clock_get=fail_bulk=fail_register=fail_provider=fail_map=fail_syscon=fail_pmu_read=fail_name=0;
 fail_rate_index=-1;missing_clock=extra_resource=bad_resource=missing_hw=false;pmu_syscon=true;bad_property=NULL;clock_count=2;name_count_prop=2;domain_count=clock_cells=1;atomic_context=false;allocated=NULL;
}
static void finished(void){devres();if(pm_suspend_attempts)fputs("Teardown attempted unsupported runtime suspend\n",stderr);assert(!pm_suspend_attempts);assert(!pm_enabled&&!pm_usage&&!bulk&&!registered&&!provider&&!exclusive[0]&&!exclusive[1]&&!node_refs);}
int main(void){
 unsigned int cases=0;setup();assert(!shiba_hsi0_probe(&pdev));assert(provider==1 && registered==4);
 for(unsigned int i=0;i<ARRAY_SIZE(gates);i++){assert((regs[gates[i]/4]&SHIBA_HSI0_GATE_MASK)==SHIBA_HSI0_GATE_HELD);assert((regs[gates[i]/4]&~SHIBA_HSI0_GATE_MASK)==(original[gates[i]/4]&~SHIBA_HSI0_GATE_MASK));}
 for(unsigned int i=0;i<4;i++){assert(!clocks[i].ops->prepare(clocks[i].hw));unsigned int before=pmu_reads;atomic_context=true;assert(!clocks[i].ops->enable(clocks[i].hw));assert(clocks[i].ops->is_enabled(clocks[i].hw));assert(clocks[i].ops->recalc_rate(clocks[i].hw,input_rates[i!=0])>0);atomic_context=false;assert(pmu_reads==before);}
 assert(writes==11);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;
 setup();power[1]=0;assert(shiba_hsi0_probe(&pdev)==-EHOSTDOWN);assert(!reads&&!writes);finished();cases++;
 setup();corrupt_write=5;assert(shiba_hsi0_probe(&pdev)==-EIO);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;
 setup();mutate_on_register=2;int publication=shiba_hsi0_probe(&pdev);if(!publication)fputs("Clock supplier published after registration observed a changed route\n",stderr);assert(publication==-EUCLEAN);assert(!provider);finished();cases++;

 /* Every owned write can reach hardware while readback reports failure. */
 for(unsigned int i=1;i<=11;i++){setup();corrupt_write=i;assert(shiba_hsi0_probe(&pdev)==-EIO);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;}
 /* Dependency/registration failure owns a complete LIFO unwind. */
 for(unsigned int phase=0;phase<23;phase++){
  setup();int expected=-EIO;
  switch(phase){
  case 0:fail_alloc=1;expected=-ENOMEM;break;
  case 1:fail_alloc=2;expected=-ENOMEM;break;
  case 2:fail_map=-ENOMEM;expected=-ENOMEM;break;
  case 3:fail_syscon=-EPROBE_DEFER;expected=-EPROBE_DEFER;break;
  case 4:fail_clock_get=-EPROBE_DEFER;expected=-EPROBE_DEFER;break;
  case 5:missing_clock=true;expected=-ENODEV;break;
  case 6:missing_hw=true;expected=-ENODEV;break;
  case 7:fail_pm_enable=-EIO;break;case 8:fail_pm_get=-EIO;break;
  case 9:fail_action=1;expected=-ENOMEM;break;
  case 10:fail_rate_index=0;break;case 11:fail_rate_index=1;break;
  case 12:fail_bulk=-EIO;break;
  case 13:case 14:case 15:case 16:fail_register=phase-12;break;
  case 17:fail_provider=-ENOSPC;expected=-ENOSPC;break;
  case 18:case 19:case 20:case 21:fail_name=phase-17;expected=-ENOMEM;break;
  case 22:input_rates[0]=0;expected=-EINVAL;break;
  }
  assert(shiba_hsi0_probe(&pdev)==expected);if(phase==22){if(reads)fputs("CMU read before real input rate was known\n",stderr);assert(!reads);}finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;
 }
 for(unsigned int n=1;n<=8;n++){setup();fail_pmu_read=n;assert(shiba_hsi0_probe(&pdev)==-EIO);if(n<=2)assert(!reads&&!writes);if(n<=4)assert(!writes);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;}
 /* No supplier exposure for unstable inherited snapshots. */
 setup();mutate_read=24;assert(shiba_hsi0_probe(&pdev)==-EAGAIN);assert(!writes&&!provider);finished();cases++;
 for(unsigned int phase=0;phase<13;phase++){
  setup();int expected=-EINVAL;
  switch(phase){
  case 0:pdev.dev.of_node=NULL;break;case 1:pdev.dev.pm_domain=NULL;expected=-EPROBE_DEFER;break;
  case 2:clock_cells=2;break;case 3:clock_count=1;break;case 4:domain_count=2;break;
  case 5:name_count_prop=1;break;case 6:mem.start++;break;case 7:mem.end--;break;
  case 8:extra_resource=true;break;case 9:pmu_syscon=false;break;case 10:pmu_resource.start++;break;
  case 11:pmu_resource.end--;break;case 12:input_rates[1]=0;break;
  }
  assert(shiba_hsi0_probe(&pdev)==expected);assert(!writes);if(phase==12)assert(!reads);finished();cases++;
 }
 const char *bad[]={"clocks","resets","hwlocks","reg-io-width","big-endian","little-endian","native-endian"};
 for(unsigned int i=0;i<ARRAY_SIZE(bad);i++){setup();bad_property=bad[i];assert(shiba_hsi0_probe(&pdev)==-EINVAL);assert(!reads&&!writes);finished();cases++;}
 /* Every tracked route/QCH/gate word is a frozen handoff prerequisite. */
 const unsigned int route[]={0x10c,0x120,0x600,0x1000,0x1004,0x1804,0x180c,0x3000,0x30a8,0x30b8,0x30bc,0x30c0};
 for(unsigned int i=0;i<ARRAY_SIZE(route)+ARRAY_SIZE(gates);i++){
  setup();assert(!shiba_hsi0_probe(&pdev));unsigned int off=i<ARRAY_SIZE(route)?route[i]:gates[i-ARRAY_SIZE(route)];
  u32 old=regs[off/4];regs[off/4]^=1;unsigned int before=pmu_reads;
  atomic_context=true;assert(clocks[0].ops->recalc_rate(clocks[0].hw,input_rates[0])==0);atomic_context=false;
  assert(pmu_reads==before);regs[off/4]=old;
  assert(clocks[1].ops->prepare(clocks[1].hw)==-EUCLEAN);
  atomic_context=true;assert(clocks[1].ops->enable(clocks[1].hw)==-EUCLEAN);atomic_context=false;
  assert(bulk==1 && pm_usage==1 && exclusive[0]==1 && exclusive[1]==1);finished();cases++;
 }
 setup();assert(!shiba_hsi0_probe(&pdev));atomic_context=true;
 assert(!clocks[0].ops->recalc_rate(clocks[0].hw,input_rates[0]+1));atomic_context=false;
 assert(clocks[0].ops->prepare(clocks[0].hw)==-EUCLEAN);finished();cases++;
 /* Unknown/off power rejects before MMIO, then a fault prevents atomic reads. */
 setup();assert(!shiba_hsi0_probe(&pdev));power[1]=0;unsigned int before=reads;
 assert(clocks[0].ops->prepare(clocks[0].hw)==-EHOSTDOWN);assert(reads==before);
 atomic_context=true;assert(clocks[0].ops->enable(clocks[0].hw)==-EUCLEAN);atomic_context=false;
 assert(reads==before);finished();assert(writes==11 && errors==1);cases++;
 setup();assert(!shiba_hsi0_probe(&pdev));fail_pmu_read=pmu_reads+1;before=reads;
 assert(clocks[0].ops->prepare(clocks[0].hw)==-EIO && reads==before);finished();cases++;
 /* Preserve the publication errno even if final field restoration also fails. */
 setup();fail_provider=-ENOSPC;corrupt_write=12;
 assert(shiba_hsi0_probe(&pdev)==-ENOSPC);finished();assert(errors==1 && writes==22);
 assert(!memcmp(regs,original,sizeof(regs)));cases++;
 printf("HSI0 actual-C provider cases: %u passed (UBSan)\n",cases);
}

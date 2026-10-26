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
#define __iomem
#define BIT(n) (1U<<(n))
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
#define dev_err error_log
struct device_node { int id; };
struct device { struct device_node *of_node; void *pm_domain; };
struct platform_device { struct device dev; };
struct resource { unsigned long start,end; };
struct clk_hw;
struct clk_ops {
 int (*prepare)(struct clk_hw *);
 int (*enable)(struct clk_hw *);
 int (*is_enabled)(struct clk_hw *);
 unsigned long (*recalc_rate)(struct clk_hw *,unsigned long);
};
struct clk_init_data { const char *name; const struct clk_ops *ops; const struct clk_hw *const *parent_hws; unsigned int num_parents; unsigned long flags; };
struct clk_hw { const struct clk_init_data *init; };
struct clk { struct clk_hw hw; };
static struct device_node node;
static struct platform_device pdev;
static struct resource mem;
static struct clk input;
static u32 regs[0x8000/4],original[0x8000/4];
static const unsigned int offsets[]={0x800,0x1000,0x1004,0x1808,0x20d4,0x211c,0x30c8};
static unsigned int reads,writes,corrupt_write,corrupt_read_due,mutate_read;
static int pm_enabled,pm_usage,exclusive,input_on,registered,provider,errors,pm_suspend,fail_pm,fail_resume,fail_clock_get,fail_exclusive,fail_enable,fail_alloc,fail_map,fail_register,fail_provider,fail_name,fail_action;
static unsigned int alloc_calls,action_calls;
static bool atomic_context,missing_hw,extra_mem,missing_clock,registration_mutation;
static unsigned long rate;
static int cells,clock_count,domain_count,name_count;
static const char *bad_property;
struct cleanup { void (*fn)(void *); void *data; };
static struct cleanup actions[32];static unsigned int action_count;
static struct clk_hw *output;
static const struct clk_ops *ops;
static const struct clk_hw *parent;
static char name[80];
static void action(void (*fn)(void *),void *data) { assert(action_count<ARRAY_SIZE(actions)); actions[action_count++]=(struct cleanup){fn,data}; }
static void devres(void) { while(action_count){struct cleanup a=actions[--action_count];a.fn(a.data);} }
static void error_log(struct device *d,const char *fmt,...) { errors++; }
static void *devm_kzalloc(struct device *d,size_t bytes,int flags) { alloc_calls++;if((int)alloc_calls==fail_alloc)return NULL;void *p=calloc(1,bytes);assert(p);action(free,p);return p; }
static int devm_add_action_or_reset(struct device *d,void (*fn)(void *),void *data) { action_calls++;if((int)action_calls==fail_action){fn(data);return -ENOMEM;}action(fn,data);return 0; }
static unsigned long resource_size(struct resource *r) { return r->end-r->start+1; }
static struct resource *platform_get_resource(struct platform_device *p,int type,int i) { return i?(extra_mem?&mem:NULL):&mem; }
static void *devm_platform_ioremap_resource(struct platform_device *p,int i) { return fail_map?ERR_PTR(fail_map):regs; }
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v) { assert(!strcmp(s,"#clock-cells"));*v=cells;return 0; }
static int of_count_phandle_with_args(struct device_node *n,const char *s,const char *arg) { return !strcmp(s,"clocks")?clock_count:domain_count; }
static int of_property_count_strings(struct device_node *n,const char *s) { return name_count; }
static int of_property_match_string(struct device_node *n,const char *s,const char *value) { return !strcmp(value,"pll-alv-div2")?0:-EINVAL; }
static bool of_property_present(struct device_node *n,const char *s) { return bad_property&&!strcmp(bad_property,s); }
static struct clk *devm_clk_get(struct device *d,const char *id) { assert(!strcmp(id,"pll-alv-div2"));return fail_clock_get?ERR_PTR(fail_clock_get):missing_clock?NULL:&input; }
static struct clk_hw *__clk_get_hw(struct clk *c) { return missing_hw?NULL:&c->hw; }
static int clk_rate_exclusive_get(struct clk *c) { assert(!atomic_context);if(fail_exclusive)return fail_exclusive;exclusive++;return 0; }
static void clk_rate_exclusive_put(struct clk *c) { assert(!registered&&!provider&&exclusive==1);exclusive--; }
static int clk_prepare_enable(struct clk *c) { assert(!atomic_context&&pm_usage==1&&exclusive==1);if(fail_enable)return fail_enable;input_on++;return 0; }
static void clk_disable_unprepare(struct clk *c) { assert(!registered&&!provider&&input_on==1&&pm_usage==1);input_on--; }
static unsigned long clk_get_rate(struct clk *c) { assert(!atomic_context&&input_on==1);return rate; }
static void disable_pm(void *d) { assert(!pm_usage&&pm_enabled==1);pm_enabled--; }
static int devm_pm_runtime_enable(struct device *d) { if(fail_pm)return fail_pm;pm_enabled++;action(disable_pm,d);return 0; }
static int pm_runtime_resume_and_get(struct device *d) { if(fail_resume)return fail_resume;assert(pm_enabled==1);pm_usage++;return 0; }
static void pm_runtime_put_noidle(struct device *d) { assert(!registered&&!provider&&!input_on&&!exclusive&&pm_usage==1);pm_usage--; }
static int pm_runtime_put_sync(struct device *d) { pm_suspend++;pm_usage--;return 0; }
static const char *dev_name(struct device *d) { return "apm"; }
static char *devm_kasprintf(struct device *d,int flags,const char *fmt,...) { if(fail_name)return NULL;va_list args;va_start(args,fmt);vsnprintf(name,sizeof(name),fmt,args);va_end(args);return name; }
static void unregister_clock(void *data) { assert(!provider&&registered==1&&pm_usage==1&&input_on==1);registered--; }
static int devm_clk_hw_register(struct device *d,struct clk_hw *hw) {
 if(fail_register){return fail_register;}
 assert(!registered);output=hw;ops=hw->init->ops;parent=*hw->init->parent_hws;
 assert(hw->init->num_parents==1&&parent==&input.hw&&(hw->init->flags&CLK_GET_RATE_NOCACHE)&&(hw->init->flags&CLK_IGNORE_UNUSED));
 if(registration_mutation)regs[0x1000/4]^=1;
 if(!registration_mutation)assert(ops->recalc_rate(hw,rate)==rate);
 else assert(ops->recalc_rate(hw,rate)==0);
 registered++;action(unregister_clock,hw);return 0;
}
static struct clk_hw *of_clk_hw_simple_get(void *s,void *d) { return d; }
static void unregister_provider(void *d) { assert(provider==1&&registered==1);provider--; }
static int devm_of_clk_add_hw_provider(struct device *d,struct clk_hw *(*fn)(void *,void *),void *data) { assert(registered==1&&data==output);if(fail_provider)return fail_provider;provider++;action(unregister_provider,data);return 0; }
static unsigned int offset(const void *p) { assert((const char *)p>=(char *)regs&&(const char *)p<(char *)regs+sizeof(regs));return ((const char *)p-(char *)regs)/4; }
static u32 readl(const void *p) { assert(pm_usage==1&&input_on==1&&exclusive==1);reads++;if(reads==mutate_read)regs[0x1000/4]^=1;u32 value=regs[offset(p)];if(corrupt_read_due){corrupt_read_due=0;return ~value;}return value; }
static void writel(u32 value,void *p) { assert(!atomic_context&&!registered&&!provider&&pm_usage==1&&input_on==1&&exclusive==1);unsigned int i=offset(p);assert(i==0x20d4/4||i==0x211c/4);writes++;regs[i]=value;if(writes==corrupt_write)corrupt_read_due=1; }
/* ACTUAL */
static void setup(void) {
 assert(!action_count);memset(regs,0,sizeof(regs));memset(&input,0,sizeof(input));
 pdev=(struct platform_device){.dev={.of_node=&node,.pm_domain=&node}};mem=(struct resource){0x15400000,0x15407fff};
 regs[0x800/4]=0xf11ff03f;regs[0x1000/4]=1;regs[0x20d4/4]=regs[0x211c/4]=0x200000;regs[0x30c8/4]=2;
 memcpy(original,regs,sizeof(regs));reads=writes=corrupt_write=corrupt_read_due=mutate_read=0;
 pm_enabled=pm_usage=exclusive=input_on=registered=provider=errors=pm_suspend=fail_pm=fail_resume=fail_clock_get=fail_exclusive=fail_enable=fail_alloc=fail_map=fail_register=fail_provider=fail_name=fail_action=0;
 alloc_calls=action_calls=0;atomic_context=missing_hw=extra_mem=missing_clock=registration_mutation=false;
 rate=400000000;cells=0;clock_count=domain_count=name_count=1;bad_property=NULL;output=NULL;ops=NULL;parent=NULL;
}
static void finished(void) { devres();assert(!pm_suspend&&!pm_enabled&&!pm_usage&&!exclusive&&!input_on&&!registered&&!provider); }
int main(void) {
 setup();int result=shiba_apm_probe(&pdev);
 if(result)fprintf(stderr,"Valid inherited APM PCLK must publish a held clock, got %d\n",result);
 assert(result==0);
 assert(provider==1&&registered==1&&exclusive==1&&input_on==1&&pm_usage==1);
 assert(writes==2&&regs[0x20d4/4]==0x300000&&regs[0x211c/4]==0x300000);
 assert(!ops->prepare(output));atomic_context=true;assert(!ops->enable(output)&&ops->is_enabled(output));assert(ops->recalc_rate(output,rate)==rate);atomic_context=false;
 assert(shiba_apm_runtime_suspend(&pdev.dev)==-EBUSY);finished();assert(!memcmp(regs,original,sizeof(regs)));

 unsigned int cases=1;
 /* The conditional vendor nominal is never a clock implementation. */
 const unsigned long rates[]={1,26000000,393216000,400000000,800000000};
 for(unsigned int i=0;i<ARRAY_SIZE(rates);i++){
  setup();rate=rates[i];assert(!shiba_apm_probe(&pdev));atomic_context=true;
  assert(ops->recalc_rate(output,rate)==rate);atomic_context=false;finished();cases++;
 }
 /* Missing real parent/domain/rate must never reach a CMU access or write. */
 for(unsigned int phase=0;phase<17;phase++){
  setup();int expected=-EINVAL;
  switch(phase){
  case 0:pdev.dev.of_node=NULL;break;
  case 1:pdev.dev.pm_domain=NULL;expected=-EPROBE_DEFER;break;
  case 2:cells=1;break;case 3:clock_count=0;break;case 4:domain_count=0;break;
  case 5:name_count=2;break;case 6:extra_mem=true;break;case 7:mem.start++;break;case 8:mem.end--;break;
  case 9:fail_clock_get=-EPROBE_DEFER;expected=-EPROBE_DEFER;break;
  case 10:missing_clock=true;expected=-ENODEV;break;case 11:missing_hw=true;expected=-ENODEV;break;
  case 12:fail_pm=-EIO;expected=-EIO;break;case 13:fail_resume=-EIO;expected=-EIO;break;
  case 14:fail_exclusive=-EBUSY;expected=-EBUSY;break;case 15:fail_enable=-EIO;expected=-EIO;break;case 16:rate=0;break;
  }
  assert(shiba_apm_probe(&pdev)==expected);assert(!reads&&!writes);finished();cases++;
 }
 const char *rejected[]={"assigned-clocks","assigned-clock-parents","assigned-clock-rates","resets"};
 for(unsigned int i=0;i<ARRAY_SIZE(rejected);i++){setup();bad_property=rejected[i];assert(shiba_apm_probe(&pdev)==-EINVAL);assert(!reads&&!writes);finished();cases++;}
 /* Domain lifetime and gate restoration survive every publication failure. */
 for(unsigned int phase=0;phase<6;phase++){
  setup();int expected=-ENOMEM;
  switch(phase){
  case 0:fail_alloc=1;break;case 1:fail_map=-ENOMEM;break;case 2:fail_action=1;break;
  case 3:fail_name=1;break;case 4:fail_register=-EIO;expected=-EIO;break;case 5:fail_provider=-ENOSPC;expected=-ENOSPC;break;
  }
  assert(shiba_apm_probe(&pdev)==expected);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;
 }
 for(unsigned int i=1;i<=2;i++){setup();corrupt_write=i;assert(shiba_apm_probe(&pdev)==-EIO);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;}
 setup();fail_provider=-ENOSPC;corrupt_write=3;assert(shiba_apm_probe(&pdev)==-ENOSPC);finished();assert(errors==1&&!memcmp(regs,original,sizeof(regs)));cases++;
 /* Exact inherited route, stable two-pass sample and gate policy are prerequisites. */
 for(unsigned int i=0;i<ARRAY_SIZE(offsets);i++){
  setup();regs[offsets[i]/4]^=i==0?BIT(29):i==4||i==5?BIT(21):1;
  assert(shiba_apm_probe(&pdev)==-EINVAL);assert(!writes);finished();cases++;
 }
 setup();mutate_read=8;assert(shiba_apm_probe(&pdev)==-EAGAIN);assert(!writes);finished();cases++;
 setup();registration_mutation=true;assert(shiba_apm_probe(&pdev)==-EUCLEAN);assert(!provider);finished();cases++;
 /* Every frozen word can invalidate the provider; restoring the word does not revive it. */
 for(unsigned int i=0;i<ARRAY_SIZE(offsets);i++){
  setup();assert(!shiba_apm_probe(&pdev));u32 old=regs[offsets[i]/4];regs[offsets[i]/4]^=1;
  atomic_context=true;assert(ops->recalc_rate(output,rate)==0);atomic_context=false;
  regs[offsets[i]/4]=old;unsigned int before=reads;
  assert(ops->prepare(output)==-EUCLEAN);atomic_context=true;
  assert(ops->enable(output)==-EUCLEAN&&!ops->is_enabled(output)&&ops->recalc_rate(output,rate)==0);atomic_context=false;
  assert(reads==before&&exclusive==1&&input_on==1&&pm_usage==1);finished();cases++;
 }
 setup();assert(!shiba_apm_probe(&pdev));unsigned int before=reads;rate++;
 assert(ops->prepare(output)==-EUCLEAN&&reads==before);finished();cases++;
 setup();assert(!shiba_apm_probe(&pdev));before=reads;atomic_context=true;
 assert(!ops->recalc_rate(output,rate+1)&&reads==before);atomic_context=false;finished();cases++;
 /* Writes/restoration preserve unrelated gate bits; no broad CMU initialization. */
 setup();regs[0x20d4/4]|=BIT(9);regs[0x211c/4]|=BIT(8);memcpy(original,regs,sizeof(regs));
 assert(!shiba_apm_probe(&pdev));regs[0x20d4/4]|=BIT(10);finished();
 original[0x20d4/4]|=BIT(10);assert(!memcmp(regs,original,sizeof(regs)));cases++;
 printf("APM actual-C PCLK lifecycle/failure cases: %u passed (UBSan)\n",cases);

}

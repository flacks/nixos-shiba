/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define NSEC_PER_SEC 1000000000ULL
#define NSEC_PER_MSEC 1000000ULL
#ifndef CONFIG_SHIBA_APM_BOOT_CLOCK_WINDOW_MS
#define CONFIG_SHIBA_APM_BOOT_CLOCK_WINDOW_MS 30000
#endif
#define TEST_WINDOW_NS ((u64)CONFIG_SHIBA_APM_BOOT_CLOCK_WINDOW_MS*NSEC_PER_MSEC)
#define EPROBE_DEFER 517
#define CONFIG_DEBUG_FS 1
static u64 watchdog_deadline;
static u64 shiba_boot_wdt_deadline_ns(void){return watchdog_deadline;}
static u64 now_ns,model_deadline;
static bool irq_enabled,interrupt_after_time_sample,pending_interrupt;
static unsigned int late_reads;
static u64 ktime_get_boottime_ns(void){u64 sampled=now_ns;if(interrupt_after_time_sample){interrupt_after_time_sample=false;if(irq_enabled)now_ns+=31*NSEC_PER_SEC;else pending_interrupt=true;}return sampled;}
#define local_irq_save(flags) do {(flags)=irq_enabled;irq_enabled=false;} while(0)
static void local_irq_restore(unsigned long flags){irq_enabled=flags;if(irq_enabled&&pending_interrupt){pending_interrupt=false;now_ns+=31*NSEC_PER_SEC;}}

#define __iomem
#define BIT(n) (1U<<(n))
#define min(a,b) ((a)<(b)?(a):(b))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define GFP_KERNEL 0
#define IORESOURCE_MEM 0
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define CLK_GET_RATE_NOCACHE BIT(6)
#define CLK_IGNORE_UNUSED BIT(3)
struct device_node {int id;};
struct device {struct device_node *of_node;void *pm_domain;};
struct platform_device {struct device dev;};
struct resource {unsigned long start,end;};
struct dentry {int unused;};
struct clk_hw;
struct clk_ops {void (*debug_init)(struct clk_hw *,struct dentry *);int (*prepare)(struct clk_hw *);int (*enable)(struct clk_hw *);int (*is_enabled)(struct clk_hw *);unsigned long (*recalc_rate)(struct clk_hw *,unsigned long);};
struct clk_init_data {const char *name;const struct clk_ops *ops;const struct clk_hw *const *parent_hws;unsigned int num_parents;unsigned long flags;};
struct clk_hw {const struct clk_init_data *init;};
static struct device_node node;
static struct platform_device pdev;
static struct resource resource;
static struct clk_hw root_hw,*output;
static const struct clk_ops *ops;
static int leaf_registered;
struct clk {struct clk_hw *hw;};
static struct clk consumer;
static unsigned int consumer_refs,consumer_enables,ccf_tests;
static int fail_consumer,fail_prepare,fail_enable;
static u32 *cached_fault;
static u64 *cached_expiry;
static void debugfs_create_u32(const char *name,int mode,struct dentry *d,u32 *v){assert(!strcmp(name,"boot_fault")&&mode==0400);cached_fault=v;}
static void debugfs_create_u64(const char *name,int mode,struct dentry *d,u64 *v){assert(!strcmp(name,"boot_expiry_ns")&&mode==0400);cached_expiry=v;}
static struct clk *clk_hw_get_clk(struct clk_hw *hw,const char *id){assert(leaf_registered);if(fail_consumer)return ERR_PTR(fail_consumer);consumer.hw=hw;consumer_refs++;return &consumer;}
static int clk_prepare_enable(struct clk *clk){int ret=fail_prepare?fail_prepare:ops->prepare(clk->hw);if(!ret)ret=fail_enable?fail_enable:ops->enable(clk->hw);if(!ret){consumer_enables++;ccf_tests++;}return ret;}
static unsigned long clk_get_rate(struct clk *clk){return ops->recalc_rate(clk->hw,400000000);}
static void clk_disable_unprepare(struct clk *clk){assert(consumer_enables);consumer_enables--;}
static void clk_put(struct clk *clk){assert(consumer_refs&&!consumer_enables);consumer_refs--;}
static void dev_info(struct device *dev,const char *fmt,...){(void)dev;(void)fmt;}

static u32 regs[0x8000/4],original[0x8000/4];
static const unsigned int offsets[]={0x800,0x1000,0x1004,0x1808,0x20d4,0x211c,0x30c8};
static unsigned int reads,mutate_read,allocs,names,expire_read,cases;
static int mapped,root_registered,leaf_registered,provider,fail_alloc,fail_map,fail_root,fail_leaf,fail_provider,fail_name,cells,retune_at_registration,expire_registration,expire_after_registration,missing_resource,cells_error;
static bool machine,extra_mem;
static const char *bad_property;
static char clock_names[2][80];
struct cleanup {void (*fn)(void *);void *data;};
static struct cleanup actions[16];static unsigned int action_count;
static void action(void (*fn)(void *),void *data){assert(action_count<ARRAY_SIZE(actions));actions[action_count++]=(struct cleanup){fn,data};}
static void devres(void){while(action_count){struct cleanup a=actions[--action_count];a.fn(a.data);}}
static void *devm_kzalloc(struct device *d,size_t n,int flags){allocs++;if((int)allocs==fail_alloc)return NULL;void *v=calloc(1,n);assert(v);action(free,v);return v;}
static unsigned long resource_size(struct resource *r){return r->end-r->start+1;}
static struct resource *platform_get_resource(struct platform_device *p,int type,int i){return i?(extra_mem?&resource:NULL):(missing_resource?NULL:&resource);}
static void unmap(void *data){assert(!provider&&!root_registered&&!leaf_registered);mapped--;}
static void *devm_platform_ioremap_resource(struct platform_device *p,int i){assert(i==0);if(fail_map)return ERR_PTR(fail_map);mapped++;action(unmap,NULL);return regs;}
static bool of_machine_is_compatible(const char *s){assert(!strcmp(s,"google,ZUMA SHIBA"));return machine;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v){assert(!strcmp(s,"#clock-cells"));*v=cells;return cells_error;}
static bool of_property_present(struct device_node *n,const char *s){return bad_property&&!strcmp(s,bad_property);}
static const char *dev_name(struct device *d){return "apm-boot";}
static char *devm_kasprintf(struct device *d,int flags,const char *fmt,...){names++;if((int)names==fail_name)return NULL;assert(names<=2);va_list args;va_start(args,fmt);vsnprintf(clock_names[names-1],80,fmt,args);va_end(args);return clock_names[names-1];}
static void unregister_root(void *data){assert(!provider&&!leaf_registered&&root_registered==1&&mapped==1);root_registered--;}
static struct clk_hw *devm_clk_hw_register_fixed_rate(struct device *d,const char *name,const char *parent,unsigned long flags,unsigned long rate){assert(!parent&&rate==400000000);if(fail_root)return ERR_PTR(fail_root);root_registered++;action(unregister_root,NULL);return &root_hw;}
static void unregister_leaf(void *data){assert(!provider&&leaf_registered==1&&root_registered==1&&!consumer_refs&&!consumer_enables);leaf_registered--;}
static int devm_clk_hw_register(struct device *d,struct clk_hw *hw){
 if(fail_leaf){return fail_leaf;}
 assert(root_registered==1&&!leaf_registered&&hw->init->num_parents==1&&*hw->init->parent_hws==&root_hw);
 assert(hw->init->flags&CLK_GET_RATE_NOCACHE);assert(hw->init->flags&CLK_IGNORE_UNUSED);
 output=hw;ops=hw->init->ops;if(ops->debug_init)ops->debug_init(hw,NULL);if(expire_registration)now_ns+=TEST_WINDOW_NS;if(retune_at_registration)regs[0x1000/4]^=1;
 assert(ops->recalc_rate(hw,400000000)==((retune_at_registration||expire_registration)?0:400000000));
 leaf_registered++;action(unregister_leaf,NULL);if(expire_after_registration)now_ns+=TEST_WINDOW_NS;return 0;
}
static struct clk_hw *of_clk_hw_simple_get(void *args,void *data){return data;}
static void unregister_provider(void *data){assert(provider==1&&leaf_registered==1);provider--;}
static int devm_of_clk_add_hw_provider(struct device *d,struct clk_hw *(*get)(void *,void *),void *data){assert(data==output&&leaf_registered==1);if(fail_provider)return fail_provider;provider++;action(unregister_provider,NULL);return 0;}
static u32 readl(const void *addr){
 assert(mapped==1);unsigned long off=(const char *)addr-(char *)regs;bool allowed=false;
 for(unsigned int i=0;i<ARRAY_SIZE(offsets);i++){allowed|=off==offsets[i];}
 assert(allowed);
 if(!reads){model_deadline=now_ns+TEST_WINDOW_NS;}
 if(now_ns>=model_deadline){late_reads++;}
 reads++;if(reads==mutate_read)regs[0x1000/4]^=1;if(reads==expire_read)now_ns+=TEST_WINDOW_NS;return regs[off/4];
}
static void writel(u32 v,void *addr){fputs("Boot clock must never write MMIO\n",stderr);abort();}
#define ktime_get_ns ktime_get_boottime_ns
/* ACTUAL */
static void setup(void){
 consumer_refs=consumer_enables=ccf_tests=0;fail_consumer=fail_prepare=fail_enable=0;cached_fault=NULL;cached_expiry=NULL;
 now_ns=model_deadline=0;watchdog_deadline=60*NSEC_PER_SEC;irq_enabled=true;interrupt_after_time_sample=pending_interrupt=false;late_reads=0;assert(!action_count);memset(regs,0,sizeof(regs));memset(clock_names,0,sizeof(clock_names));machine=true;extra_mem=false;
 pdev=(struct platform_device){.dev={.of_node=&node,.pm_domain=NULL}};resource=(struct resource){0x15400000,0x15407fff};
 regs[0x800/4]=0xf11ff03f;regs[0x1000/4]=1;regs[0x20d4/4]=regs[0x211c/4]=0x200000;regs[0x30c8/4]=2;
 memcpy(original,regs,sizeof(regs));reads=mutate_read=allocs=names=expire_read=0;mapped=root_registered=leaf_registered=provider=fail_alloc=fail_map=fail_root=fail_leaf=fail_provider=fail_name=cells=retune_at_registration=expire_registration=expire_after_registration=missing_resource=cells_error=0;bad_property=NULL;output=NULL;ops=NULL;
}
static void finished(void){devres();assert(!mapped&&!root_registered&&!leaf_registered&&!provider);}
static void expect_failure(int expected,bool no_reads){
 int ret=shiba_apm_boot_probe(&pdev);if(ret!=expected)fprintf(stderr,"case%u expected%d got%d\n",cases+1,expected,ret);assert(ret==expected);assert(!provider);if(no_reads)assert(!reads);finished();cases++;
}
static void healthy(void){assert(!shiba_apm_boot_probe(&pdev));assert(provider==1&&root_registered==1&&leaf_registered==1);}
static void latched(void){
 unsigned int n=reads;assert(ops->prepare(output)==-EUCLEAN);assert(ops->enable(output)==-EUCLEAN);assert(!ops->is_enabled(output));assert(!ops->recalc_rate(output,400000000));assert(reads==n);
}
int main(void){
 setup();int ret=shiba_apm_boot_probe(&pdev);if(ret)fprintf(stderr,"Read-only boot clock must publish observed nominal PCLK, got%d\n",ret);assert(ret==0);
 assert(ccf_tests==1&&!consumer_refs&&!consumer_enables&&cached_fault&&cached_expiry&&!*cached_fault);
 assert(provider==1&&root_registered==1&&leaf_registered==1);assert(!ops->prepare(output)&&!ops->enable(output)&&ops->is_enabled(output));
 assert(ops->recalc_rate(output,400000000)==400000000);finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;
 setup();now_ns=123*NSEC_PER_SEC;watchdog_deadline=now_ns+60*NSEC_PER_SEC;healthy();assert(ops->recalc_rate(output,400000000)==400000000);finished();cases++;
 setup();machine=false;expect_failure(-ENODEV,true);
 setup();pdev.dev.of_node=NULL;expect_failure(-EINVAL,true);
 setup();pdev.dev.pm_domain=&node;expect_failure(-EINVAL,true);
 setup();cells=1;expect_failure(-EINVAL,true);
 setup();cells_error=-EINVAL;expect_failure(-EINVAL,true);
 setup();resource.start++;expect_failure(-EINVAL,true);
 setup();resource.end--;expect_failure(-EINVAL,true);
 setup();missing_resource=1;expect_failure(-EINVAL,true);
 setup();extra_mem=true;expect_failure(-EINVAL,true);
 const char *bad[]={"clocks","clock-names","power-domains","power-domain-names","assigned-clocks","assigned-clock-parents","assigned-clock-rates","resets","reset-names"};
 for(unsigned int i=0;i<ARRAY_SIZE(bad);i++){setup();bad_property=bad[i];expect_failure(-EINVAL,true);}
 setup();fail_alloc=1;expect_failure(-ENOMEM,true);
 setup();fail_map=-EBUSY;expect_failure(-EBUSY,true);
 for(unsigned int i=1;i<=2;i++){setup();fail_name=i;expect_failure(-ENOMEM,false);}
 setup();fail_root=-ENOMEM;expect_failure(-ENOMEM,false);
 setup();fail_leaf=-EINVAL;expect_failure(-EINVAL,false);
 setup();fail_provider=-EINVAL;expect_failure(-EINVAL,false);
 for(unsigned int i=0;i<ARRAY_SIZE(offsets);i++){
  setup();regs[offsets[i]/4]^=(i==0?BIT(28):(i==4||i==5?BIT(21):1));expect_failure(-EINVAL,false);
 }
 for(unsigned int i=4;i<=5;i++)for(unsigned int bit=20;bit<=28;bit++){
  if(bit!=20&&bit!=21&&bit!=28)continue;
  setup();regs[offsets[i]/4]^=BIT(bit);expect_failure(-EINVAL,false);
 }
 setup();mutate_read=8;expect_failure(-EAGAIN,false);
 setup();retune_at_registration=1;expect_failure(-EUCLEAN,false);
 setup();expire_registration=1;expect_failure(-EUCLEAN,false);assert(reads==14);
 setup();expire_after_registration=1;expect_failure(-ETIME,false);assert(reads==28);
 for(unsigned int i=1;i<=14;i++){
  setup();expire_read=i;expect_failure(-ETIME,false);assert(reads==i);
 }
 for(unsigned int i=0;i<ARRAY_SIZE(offsets);i++){
  setup();healthy();regs[offsets[i]/4]^=BIT(7);assert(ops->prepare(output)==-EUCLEAN);
  regs[offsets[i]/4]^=BIT(7);latched();finished();cases++;
 }
 setup();healthy();mutate_read=reads+8;assert(ops->enable(output)==-EAGAIN);regs[0x1000/4]^=1;latched();finished();cases++;
 setup();healthy();assert(!ops->recalc_rate(output,0));latched();finished();cases++;
 setup();healthy();assert(!ops->recalc_rate(output,200000000));latched();finished();cases++;
 setup();healthy();unsigned int n=reads;now_ns=TEST_WINDOW_NS-1;assert(!ops->prepare(output));now_ns++;
 n=reads;assert(ops->prepare(output)==-ETIME);assert(reads==n);now_ns=0;latched();finished();cases++;
 setup();healthy();expire_read=reads+3;n=expire_read;assert(ops->enable(output)==-ETIME);assert(reads==n);latched();finished();cases++;
 setup();healthy();struct shiba_apm_boot *cmu=container_of(output,struct shiba_apm_boot,hw);cmu->ready=false;n=reads;
 assert(ops->prepare(output)==-ENODEV);assert(!ops->recalc_rate(output,400000000));assert(reads==n);finished();cases++;
 /* Unrelated initial bits are preserved, then included in the frozen state. */
 setup();regs[0x20d4/4]|=BIT(7);memcpy(original,regs,sizeof(regs));healthy();finished();assert(!memcmp(regs,original,sizeof(regs)));cases++;
 setup();healthy();now_ns=TEST_WINDOW_NS-1;interrupt_after_time_sample=true;n=reads;
 assert(ops->prepare(output)==-ETIME);assert(!late_reads&&reads==n+1&&irq_enabled&&!pending_interrupt);latched();finished();cases++;
 setup();healthy();irq_enabled=false;assert(!ops->enable(output));assert(!irq_enabled);now_ns=TEST_WINDOW_NS;
 assert(ops->enable(output)==-ETIME);assert(!irq_enabled);finished();cases++;
 setup();watchdog_deadline=0;expect_failure(-EPROBE_DEFER,true);
 setup();healthy();watchdog_deadline=0;n=reads;assert(ops->prepare(output)==-EHOSTDOWN);assert(reads==n);watchdog_deadline=60*NSEC_PER_SEC;latched();finished();cases++;
 setup();watchdog_deadline=5*NSEC_PER_SEC;expect_failure(-EPROBE_DEFER,true);assert(!allocs);
 setup();watchdog_deadline=10*NSEC_PER_SEC;healthy();now_ns=5*NSEC_PER_SEC;n=reads;assert(ops->enable(output)==-ETIME);assert(reads==n);finished();cases++;
 setup();watchdog_deadline=0;expect_failure(-EPROBE_DEFER,true);assert(!allocs);watchdog_deadline=60*NSEC_PER_SEC;healthy();finished();cases++;
 setup();fail_consumer=-ENOMEM;expect_failure(-ENOMEM,false);assert(!consumer_refs);
 setup();fail_prepare=-EIO;expect_failure(-EIO,false);assert(!consumer_refs&&!consumer_enables);
 setup();fail_enable=-EIO;expect_failure(-EIO,false);assert(!consumer_refs&&!consumer_enables);
 setup();healthy();now_ns=TEST_WINDOW_NS;assert(!ops->recalc_rate(output,400000000));assert(*cached_fault==ETIME);assert(*cached_expiry==TEST_WINDOW_NS);finished();cases++;
 setup();healthy();regs[0x1000/4]^=1;assert(ops->prepare(output)==-EUCLEAN);assert(*cached_fault==EUCLEAN);finished();cases++;
 printf("APM actual-C read-only nominal PCLK: %u lifecycle/fault/deadline cases passed (UBSan)\n",cases);
}

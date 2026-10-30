/* Driver flow rather than a duplicated probe state machine. */
#include <assert.h>
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_WDT_DIAGNOSTICS 0
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1UL<<(n))
#define GFP_KERNEL 0
#define IORESOURCE_MEM 1
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define S3C2410_WTCON 0
#define S3C2410_WTDAT 4
#define S3C2410_WTCNT 8
#define S3C2410_WTMINCNT 0x10
#define S3C2410_WTCNT_MAXCNT_16 0xffff
#define S3C2410_WTCNT_MAXCNT_32 0xffffffff
#define S3C2410_WTCON_ENABLE BIT(5)
#define S3C2410_WTCON_RSTEN BIT(0)
#define S3C2410_WTCON_INTEN BIT(2)
#define S3C2410_WATCHDOG_DEFAULT_TIME 15
#define QUIRK_HAS_32BIT_CNT BIT(6)
#define QUIRK_ZUMA_BOOT_HANDOFF BIT(7)
#define QUIRKS_HAVE_PMUREG BIT(4)
#define WDOG_HW_RUNNING 0
#define WDOG_NO_WAY_OUT 1
#define dev_info(d,...) do{if(0)printf(__VA_ARGS__);}while(0)
#define dev_warn(d,...) do{if(0)printf(__VA_ARGS__);}while(0)
#define dev_err_probe(d,e,...) (e)
#define div_u64(n,d) ((n)/(d))
#define DIV_ROUND_UP(n,d) (((n)+(d)-1)/(d))
struct device_node {int unused;};
struct device {struct device_node *of_node;};
struct platform_device {struct device dev;void *data;const char *name;};
struct resource {unsigned long start,end;};
struct clk {int kind;};
struct regmap {int unused;};
struct s3c2410_wdt;
struct watchdog_ops {int unused;};
static const struct watchdog_ops s3c2410wdt_zuma_ops={0};
struct watchdog_device {struct s3c2410_wdt *data;struct device *parent;const struct watchdog_ops *ops;unsigned int timeout,min_timeout,max_timeout,max_hw_heartbeat_ms,bootstatus;unsigned long status;};
struct s3c2410_wdt_variant {int cnt_en_reg,cnt_en_bit,mask_reset_reg,mask_bit;u32 quirks;};
struct s3c2410_wdt {struct device *dev;struct clk *src_clk,*bus_clk;void *reg_base;struct regmap *pmureg;const struct s3c2410_wdt_variant *drv_data;unsigned int count,max_cnt;int lock;struct watchdog_device wdt_device;};
static const struct s3c2410_wdt_variant variant={.cnt_en_reg=0x1220,.cnt_en_bit=4,.mask_reset_reg=0x1244,.mask_bit=2,.quirks=QUIRK_ZUMA_BOOT_HANDOFF|QUIRKS_HAVE_PMUREG};
static struct s3c2410_wdt allocation;
static const struct watchdog_device s3c2410_wdd={.timeout=15};
static struct clk source_clock={0},bus_clock={1};
static struct regmap secure_pmu;
static struct resource cl0={0x10060000,0x100600ff};
static u32 regs[5];
static unsigned int calls,fail_call,phase,locked,writes,pmu_reads,registrations;
static int tmr_margin,tmr_atboot,soft_noboot;
static bool nowayout;
static bool failed(void){return ++calls==fail_call;}
static void spin_lock_init(int *p){*p=0;}
#define spin_lock_irqsave(l,f) do{assert(!locked);locked=1;(f)=0;}while(0)
#define spin_unlock_irqrestore(l,f) do{assert(locked);locked=0;(void)(f);}while(0)
static void set_bit(unsigned int b,unsigned long *s){*s|=BIT(b);}
static void watchdog_set_nowayout(struct watchdog_device *d,bool value){assert(value);d->status|=BIT(WDOG_NO_WAY_OUT);}
static void watchdog_set_drvdata(struct watchdog_device *d,void *p){d->data=p;}
static void *watchdog_get_drvdata(struct watchdog_device *d){return d->data;}
static void watchdog_set_restart_priority(struct watchdog_device *d,int n){assert(n==128);}
static void platform_set_drvdata(struct platform_device *d,void *p){d->data=p;}
static unsigned long resource_size(struct resource *r){return r->end-r->start+1;}
static void *devm_kzalloc(struct device *d,size_t s,int flags){assert(s==sizeof(allocation));return failed()?NULL:&allocation;}
static int s3c2410_get_wdt_drv_data(struct platform_device *p,struct s3c2410_wdt *d){d->drv_data=&variant;return failed()?-EINVAL:0;}
static struct regmap *exynos_get_pmu_regmap_by_phandle(struct device_node *n,const char *name){assert(!strcmp(name,"samsung,syscon-phandle"));return failed()?ERR_PTR(-EAGAIN):&secure_pmu;}
static struct regmap *syscon_regmap_lookup_by_phandle(struct device_node *n,const char *name){assert(!"Zuma must use the secure PMU provider");return NULL;}
static struct resource *platform_get_resource(struct platform_device *p,int type,unsigned int i){assert(type==IORESOURCE_MEM&&i<=1);return i==0?(failed()?NULL:&cl0):(failed()?&cl0:NULL);}
static int platform_get_irq(struct platform_device *p,int i){assert(!"no IRQ route is activated in this reset-only path");return -EINVAL;}
static void *devm_platform_ioremap_resource(struct platform_device *p,int i){assert(!i);return failed()?ERR_PTR(-ENOMEM):regs;}
static struct clk *devm_clk_get_enabled(struct device *d,const char *name){assert(!strcmp(name,"watchdog"));return failed()?ERR_PTR(-EINVAL):&bus_clock;}
static struct clk *devm_clk_get_optional_enabled(struct device *d,const char *name){assert(!strcmp(name,"watchdog_src"));return failed()?ERR_PTR(-EINVAL):&source_clock;}
static unsigned long clk_get_rate(struct clk *c){return failed()?0:c==&source_clock?24576000:6144000;}
static unsigned int s3c2410wdt_max_timeout(struct s3c2410_wdt *d){assert(!"no second unvalidated rate/division");return 0;}
static int regmap_read(struct regmap *m,u32 offset,u32 *value){assert(m==&secure_pmu);if(failed())return -EIO;assert(offset==0x1220||offset==0x1244);*value=offset==0x1220?BIT(4):BIT(2);pmu_reads++;return 0;}
static u32 readl(void *p){unsigned int off=(uintptr_t)p-(uintptr_t)regs;assert(off==0||off==4||off==8||off==0x10);return off==8?(writes?0xffaf:phase?59978:60000):regs[off/4];}
static void writel(u32 value,void *p){assert(locked&&phase&&pmu_reads==4&&value==0xffaf&&(uintptr_t)p-(uintptr_t)regs==8);writes++;}
static void msleep(unsigned int ms){assert(ms==20&&!phase);phase=1;}
static unsigned int s3c2410wdt_get_bootstatus(struct s3c2410_wdt *d){return 0;}
static int s3c2410wdt_set_heartbeat(struct watchdog_device *d,unsigned int t){assert(!"generic heartbeat would alter inherited control during probe");return -EINVAL;}
static void watchdog_init_timeout(struct watchdog_device *d,int t,struct device *p){assert(!"initial timeout is adopted, not reprogrammed");}
static int devm_request_irq(struct device *d,int irq,void *handler,int flags,const char *name,void *data){assert(!"reset-only probe must not request IRQ");return -EINVAL;}
static void *s3c2410wdt_irq;
static void s3c2410wdt_mask_dbgack(struct s3c2410_wdt *d){assert(!"no WTCON write during adoption");}
static int s3c2410wdt_start(struct watchdog_device *d){assert(!"do not start/stop inherited hardware in probe");return -EINVAL;}
static int s3c2410wdt_stop(struct watchdog_device *d){assert(!"do not stop inherited hardware in probe");return -EINVAL;}
static int s3c2410wdt_enable(struct s3c2410_wdt *d,bool v){assert(!"no PMU control writes during adoption");return -EINVAL;}
static void *s3c2410wdt_wdt_disable_action;
static int devm_add_action_or_reset(struct device *d,void *callback,void *data){assert(!"no teardown action may disable inherited reset coverage");return -EINVAL;}
static int s3c2410wdt_keepalive(struct watchdog_device *d);
static int devm_watchdog_register_device(struct device *dev,struct watchdog_device *d){
 assert(d==&allocation.wdt_device&&d->data==&allocation&&d->parent==dev);
 assert(d->ops==&s3c2410wdt_zuma_ops);
 assert(d->status==(BIT(WDOG_HW_RUNNING)|BIT(WDOG_NO_WAY_OUT)));
 assert(d->timeout==60&&d->max_timeout==87&&d->max_hw_heartbeat_ms==60000&&writes==1);
 if(failed())return -ENOMEM;
 registrations++;assert(s3c2410wdt_keepalive(d)==0);return 0;
}

/* ACTUAL_SOURCE */

static void setup(unsigned int fail){
 memset(&allocation,0,sizeof(allocation));memset(regs,0,sizeof(regs));
 regs[0]=0x1af39;regs[1]=0xffaf;regs[4]=0x8000;
 calls=phase=locked=writes=pmu_reads=registrations=0;fail_call=fail;
}
int main(void){
 struct platform_device p={0};setup(0);assert(s3c2410wdt_probe(&p)==0);
 assert(p.data==&allocation&&registrations==1&&writes==2&&!locked);
 unsigned int total=calls;
 for(unsigned int i=1;i<=total;i++){
  setup(i);p.data=NULL;assert(s3c2410wdt_probe(&p)<0);assert(!p.data&&!registrations&&!locked);
  assert(writes==(i==total?1:0));assert(regs[0]==0x1af39&&regs[1]==0xffaf);
 }
 printf("Zuma actual probe: ready before immediate core ping; %u acquisition/clock/PMU/publication failures preserve controls\n",total);
}

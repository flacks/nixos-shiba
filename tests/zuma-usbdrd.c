/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
typedef uint32_t u32;
#define __iomem
#define BIT(n) (1UL<<(n))
#define GENMASK(h,l) ((~0UL>>(63-(h)))&(~0UL<<(l)))
#define FIELD_PREP(m,v) (((unsigned long)(v)<<__builtin_ctzl(m))&(m))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define container_of(p,t,m) ((t*)((char*)(p)-offsetof(t,m)))
#define THIS_MODULE NULL
#define WARN_ON(x) (!!(x))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define ENOTSUPP 524
#define dev_err(...) ((void)0)
#define dev_warn(...) ((void)0)
struct device {void *data,*of_node;};
struct platform_device {struct device dev;};
struct of_phandle_args {int args_count;unsigned args[2];};
static void *dev_get_drvdata(struct device *d){return d->data;}struct clk_bulk_data {int unused;};struct regulator_bulk_data {int unused;};struct regmap {int unused;};
struct mutex {int held;};
static void mutex_lock(struct mutex *m){assert(!m->held);m->held=1;}
static void mutex_unlock(struct mutex *m){assert(m->held);m->held=0;}
enum typec_orientation { TYPEC_ORIENTATION_NONE };
struct phy;struct phy_ops {int (*init)(struct phy*);int (*exit)(struct phy*);int (*power_on)(struct phy*);int (*power_off)(struct phy*);void *owner;};
struct phy {struct device dev;struct mutex mutex;const struct phy_ops *ops;void *data,*pwr;unsigned init_count,power_count;};
struct of_device_id {const char *compatible;const void *data;};
static void *phy_get_drvdata(struct phy *p){return p->data;}
static int phy_pm_runtime_get_sync(struct phy *p){return -ENOTSUPP;}
static void phy_pm_runtime_put(struct phy *p){}
static int phy_pm_runtime_put_sync(struct phy *p){return -ENOTSUPP;}
static int regulator_enable(void *p){assert(!p);return 0;}
static void regulator_disable(void *p){assert(!p);}
/* ACTUAL CONSTANTS */
/* ACTUAL TYPES */
/* ACTUAL CORE */
static u32 regs[0x200/4];static unsigned mmio,child_inits,child_exits,clocks,regulators;
static unsigned clk_gets,clk_puts,reg_gets,reg_puts,isolates,delays;
static int clk_error,reg_error,child_init_error,child_exit_error,isolation_error;
static unsigned isolation_fail_at;static bool isolated=true,apply_isolation_error;
static int regmap_update_bits(struct regmap *m,unsigned r,unsigned mask,unsigned v){
 assert(m&&mask==1&&(r==0x3eb0||r==EXYNOS2200_PHY_CTRL_USB20));isolates++;
 bool fail=isolates==isolation_fail_at;
 if(!fail||apply_isolation_error)isolated=!v;
 return fail?isolation_error:0;
}
static int clk_bulk_prepare_enable(int n,struct clk_bulk_data *c){clk_gets++;if(clk_error)return clk_error;clocks++;return 0;}
static void clk_bulk_disable_unprepare(int n,struct clk_bulk_data *c){assert(clocks);clocks--;clk_puts++;}
static int regulator_bulk_enable(int n,struct regulator_bulk_data *r){reg_gets++;if(reg_error)return reg_error;regulators++;return 0;}
static int regulator_bulk_disable(int n,struct regulator_bulk_data *r){assert(regulators);regulators--;reg_puts++;return 0;}
static u32 readl(void *p){assert(clocks&&!isolated);assert((u32*)p>=regs&&(u32*)p<regs+ARRAY_SIZE(regs));mmio++;return *(u32*)p;}
static void writel(u32 v,void *p){assert(clocks&&!isolated);assert((u32*)p>=regs&&(u32*)p<regs+ARRAY_SIZE(regs));mmio++;*(u32*)p=v;}
static __attribute__((unused)) void fsleep(unsigned us){assert(us==10);assert(regs[0xc/4]&1);delays++;}
static int child_init(struct phy *p){assert(!isolated&&clocks);child_inits++;return child_init_error;}
static int child_exit(struct phy *p){assert(!isolated&&clocks);child_exits++;return child_exit_error;}
static const struct phy_ops child_ops={.init=child_init,.exit=child_exit};
/* ACTUAL CALLBACKS */
/* ACTUAL CONFIG */
static struct device dev;static struct regmap pmu;static struct exynos5_usbdrd_phy wrapper;static struct phy parent,child;
/* Host resources/devres for the actual resource branch and creation loop. */
static unsigned resources,maps,created;static struct phy created_phys[2];
static bool of_property_present(void *node,const char *name){assert(!strcmp(name,"reg-names"));return !!node;}
static void *devm_platform_ioremap_resource_byname(struct platform_device *p,const char *name){unsigned i=!strcmp(name,"phy")?0:!strcmp(name,"pcs")?1:2;maps++;return i<resources?regs:ERR_PTR(-ENOENT);}
static void *devm_platform_ioremap_resource(struct platform_device *p,unsigned i){maps++;return i<resources?regs:ERR_PTR(-ENOENT);}
static struct phy *devm_phy_create(struct device *d,void *node,const struct phy_ops *ops){assert(created<2);created_phys[created]=(struct phy){.ops=ops};return &created_phys[created++];}
static int dev_err_probe(struct device *d,int e,const char *fmt,...){return e;}
static void phy_set_drvdata(struct phy *p,void *d){p->data=d;}
/* ACTUAL PROBE BOUNDARIES */
static const struct exynos5_usbdrd_phy_drvdata *profile(const char *name){for(unsigned i=0;exynos5_usbdrd_phy_of_match[i].compatible;i++)if(!strcmp(name,exynos5_usbdrd_phy_of_match[i].compatible))return exynos5_usbdrd_phy_of_match[i].data;return NULL;}
static void setup(const struct exynos5_usbdrd_phy_drvdata *d,bool with_child){
 memset(regs,0xa5,sizeof(regs));regs[0xc/4]&=~1U;
 mmio=child_inits=child_exits=clocks=regulators=clk_gets=clk_puts=reg_gets=reg_puts=isolates=delays=0;
 clk_error=reg_error=child_init_error=child_exit_error=isolation_error=isolation_fail_at=0;isolated=true;apply_isolation_error=false;
 child=(struct phy){.ops=&child_ops};wrapper=(struct exynos5_usbdrd_phy){.dev=&dev,.reg_phy=regs,.drv_data=d,.hs_phy=with_child?&child:NULL};
 wrapper.phys[0]=(struct phy_usb_instance){.index=0,.reg_pmu=&pmu,.pmu_offset=d->pmu_offset_usbdrd0_phy,.phy_cfg=d->phy_cfg};
 parent=(struct phy){.data=&wrapper.phys[0],.ops=d->phy_ops};
 dev.data=&wrapper;wrapper.phys[0].phy=&parent;wrapper.phys[1].phy=&child;
}
static void balanced(void){assert(!parent.init_count&&!parent.power_count&&!child.init_count&&!clocks&&!regulators);}
int main(int argc,char **argv){
 assert(argc==2);unsigned cases=0;const struct exynos5_usbdrd_phy_drvdata *d=profile("samsung,exynos2200-usb32drd-phy");assert(d);
 if(!strcmp(argv[1],"child")||!strcmp(argv[1],"child-exit")){
  if(!strcmp(argv[1],"child")){
  setup(d,true);child_init_error=-EIO;int ret=phy_init(&parent);if(ret!=-EIO||parent.init_count||child.init_count){fprintf(stderr,"child init error lost: ret=%d parent_refs=%u child_refs=%u\n",ret,parent.init_count,child.init_count);return 1;}balanced();}
  setup(d,true);assert(!phy_init(&parent));assert(!phy_exit(&parent));if(child.init_count||child_exits!=1){fprintf(stderr,"child exit missing: refs=%u exits=%u\n",child.init_count,child_exits);return 1;}balanced();puts("Child lifecycle RED/GREEN checks pass");return 0;
 }
 if(!strcmp(argv[1],"reset")){
  setup(d,true);assert(!phy_init(&parent));assert(!phy_exit(&parent));if(regs[0xc/4]&1){fputs("link reset left asserted at exit\n",stderr);return 1;}assert(delays==1);puts("Reset pulse RED/GREEN check passes");return 0;
 }
 if(!strcmp(argv[1],"isolation")){
  setup(d,true);isolation_error=-EPERM;isolation_fail_at=1;apply_isolation_error=true;int ret=phy_init(&parent);if(ret!=-EPERM||mmio||child_inits||parent.init_count){fprintf(stderr,"isolation error ignored: ret=%d MMIO=%u child_inits=%u parent_refs=%u\n",ret,mmio,child_inits,parent.init_count);return 1;}puts("Isolation RED/GREEN check passes");return 0;
 }
 if(!strcmp(argv[1],"exit-retry")||!strcmp(argv[1],"exit-applied")){
  setup(d,true);assert(!phy_init(&parent));isolation_fail_at=isolates+1;isolation_error=-EPERM;apply_isolation_error=!strcmp(argv[1],"exit-applied");assert(phy_exit(&parent)==-EPERM);assert(parent.init_count==1&&!child.init_count);isolation_fail_at=0;assert(!phy_exit(&parent));if(child.init_count){fprintf(stderr,"child refcount corrupted on exit retry: %u\n",child.init_count);return 1;}balanced();puts("Exit retry RED/GREEN check passes");return 0;
 }
 if(!strcmp(argv[1],"reuse")){
  setup(d,true);assert(!phy_init(&parent));child_exit_error=-EIO;assert(phy_exit(&parent)==-EIO);child_exit_error=0;assert(!phy_init(&parent));assert(parent.init_count==2&&child_inits==1);int ret=phy_power_on(&parent);if(ret!=-EUCLEAN||parent.power_count){fprintf(stderr,"failed-exit reuse accepted: power_ret=%d power_refs=%u\n",ret,parent.power_count);return 1;}puts("Failed-exit reuse RED/GREEN check passes");return 0;
 }
 if(!strcmp(argv[1],"xlate")){
  setup(d,true);struct of_phandle_args args={.args_count=1,.args={1}};struct phy *p=exynos5_usbdrd_phy_xlate(&dev,&args);if(!IS_ERR(p)||PTR_ERR(p)!=-ENODEV){fputs("single-PHY profile exposes unconfigured PIPE index1\n",stderr);return 1;}puts("UTMI-only translation RED/GREEN check passes");return 0;
 }
 if(!strcmp(argv[1],"probe")){
  struct platform_device pdev={.dev={.of_node=(void*)1}};setup(d,true);resources=1;maps=0;int ret=probe_resources(&pdev,&wrapper,d);if(ret){fprintf(stderr,"valid named single region rejected: ret=%d mappings=%u\n",ret,maps);return 1;}assert(maps==1);puts("Single-region mapping RED/GREEN check passes");return 0;
 }
 d=profile("google,zuma-usb32drd-phy");if(!d){fputs("missing Zuma USB DRD profile\n",stderr);return 1;}
 assert(d->pmu_offset_usbdrd0_phy==0x3eb0&&d->n_clks==1&&!strcmp(d->clk_names[0],"phy")&&!d->n_core_clks&&!d->n_regulators&&d->phy_cfg[0].id==EXYNOS5_DRDPHY_UTMI);cases++;
 const struct exynos5_usbdrd_phy_drvdata *profiles[]={d,profile("samsung,exynos2200-usb32drd-phy")};
 u32 seeds[]={0,UINT32_MAX,0xa5a5a5a5,0x5a5a5a5a};
 for(unsigned family=0;family<2;family++)for(unsigned seed=0;seed<ARRAY_SIZE(seeds);seed++)for(unsigned null_child=0;null_child<2;null_child++){
  setup(profiles[family],!null_child);for(unsigned i=0;i<ARRAY_SIZE(regs);i++)regs[i]=seeds[seed];regs[0xc/4]&=~1U;
  for(unsigned cycle=0;cycle<3;cycle++){
   u32 ctrl=regs[4/4],rst=regs[0xc/4],utmi=regs[0x10/4],misc=regs[0x114/4];
   assert(!phy_init(&parent));assert(!phy_init(&parent));assert(parent.init_count==2&&child.init_count==!null_child&&child_inits==(!null_child)*(cycle+1));
   assert(!phy_power_on(&parent));assert(!phy_power_off(&parent));
   assert((regs[4/4]&~(BIT(8)|BIT(16)|BIT(17)|BIT(18)))==(ctrl&~(BIT(8)|BIT(16)|BIT(17)|BIT(18))));
   assert((regs[0xc/4]&~3U)==(rst&~3U));assert((regs[0x10/4]&~3U)==(utmi&~3U));
   assert((regs[0x114/4]&~0x13U)==(misc&~0x13U));
   if((regs[0x114/4]&3)!=2){fputs("eUSB-only calibration mux retained stale bits\n",stderr);return 1;}
   assert(!phy_exit(&parent));assert(parent.init_count==1&&child_exits==(!null_child)*cycle);
   assert(!phy_exit(&parent));balanced();assert(child_exits==(!null_child)*(cycle+1));assert(isolated&&!(regs[0xc/4]&1)&&delays==cycle+1);cases++;
  }
 }
 setup(d,true);reg_error=-EAGAIN;assert(phy_init(&parent)==-EAGAIN&&!isolates&&!mmio&&!child_inits);balanced();cases++;
 setup(d,true);clk_error=-ETIMEDOUT;assert(phy_init(&parent)==-ETIMEDOUT&&!mmio&&!child_inits);balanced();assert(isolated&&isolates==2);cases++;
 setup(d,true);child_init_error=-EIO;assert(phy_init(&parent)==-EIO&&!child.init_count&&!parent.init_count);balanced();assert(child_inits==1&&!child_exits&&isolated);cases++;
 for(unsigned applied=0;applied<2;applied++){
  setup(d,true);isolation_fail_at=1;isolation_error=-EPERM;apply_isolation_error=applied;assert(phy_init(&parent)==-EPERM&&!mmio&&!child_inits&&!parent.init_count);balanced();cases++;
 }
 setup(d,true);assert(!phy_init(&parent));child_exit_error=-EIO;assert(phy_exit(&parent)==-EIO&&parent.init_count==1&&child.init_count==1&&regulators==1&&!isolated);assert(!clocks);child_exit_error=0;assert(!phy_exit(&parent));balanced();cases++;
 setup(d,true);assert(!phy_init(&parent));unsigned before=mmio;clk_error=-ETIMEDOUT;assert(phy_exit(&parent)==-ETIMEDOUT&&parent.init_count==1&&child.init_count==1&&mmio==before);clk_error=0;assert(!phy_exit(&parent));balanced();cases++;
 setup(d,true);assert(!phy_init(&parent));isolation_fail_at=isolates+1;isolation_error=-EPERM;assert(phy_exit(&parent)==-EPERM&&parent.init_count==1&&regulators==1&&!child.init_count);cases++;
 for(unsigned failure=0;failure<4;failure++){
  setup(d,true);assert(!phy_init(&parent));
  if(failure==0)clk_error=-ETIMEDOUT;
  if(failure==1)child_exit_error=-EIO;
  if(failure>=2){isolation_fail_at=isolates+1;isolation_error=-EPERM;apply_isolation_error=failure==3;}
  int want=failure==0?-ETIMEDOUT:failure==1?-EIO:-EPERM;assert(phy_exit(&parent)==want&&parent.init_count==1);
  unsigned old_inits=child_inits;assert(!phy_init(&parent)&&parent.init_count==2&&child_inits==old_inits);
  assert(phy_power_on(&parent)==-EUCLEAN&&!parent.power_count);
  clk_error=child_exit_error=isolation_fail_at=0;unsigned before_retry=mmio;assert(!phy_exit(&parent));assert(!phy_exit(&parent));balanced();assert(isolated);
  if(failure>=2)assert(mmio==before_retry);
  cases++;
 }
 setup(d,true);wrapper.phys[0].reg_pmu=NULL;assert(phy_init(&parent)==-ENODEV&&!mmio&&!isolates&&!child_inits);balanced();cases++;
 setup(d,true);assert(phy_power_on(&parent)==-EUCLEAN&&!parent.power_count&&!mmio);balanced();cases++;
 for(unsigned f=0;f<2;f++){
  setup(profiles[f],true);assert(profiles[f]->num_phys==1);
  for(unsigned n=0;n<3;n++)for(unsigned index=0;index<4;index++){
   struct of_phandle_args args={.args_count=n,.args={index}};struct phy *p=exynos5_usbdrd_phy_xlate(&dev,&args);
   if(n==1&&index==0)assert(p==&parent);else assert(IS_ERR(p)&&PTR_ERR(p)==(n==1?-ENODEV:-EINVAL));cases++;
  }
  struct of_phandle_args bad={.args_count=1,.args={UINT32_MAX}};assert(PTR_ERR(exynos5_usbdrd_phy_xlate(&dev,&bad))==-ENODEV);cases++;
 }
 struct exynos5_usbdrd_phy_drvdata legacy=*d;legacy.num_phys=0;setup(&legacy,true);struct of_phandle_args second={.args_count=1,.args={1}};assert(exynos5_usbdrd_phy_xlate(&dev,&second)==&child);cases++;
 for(unsigned f=0;f<2;f++)for(unsigned named=0;named<2;named++){
  setup(profiles[f],true);resources=1;maps=created=0;struct platform_device pdev={.dev={.of_node=named?(void*)1:NULL}};
  assert(!probe_resources(&pdev,&wrapper,profiles[f])&&maps==1&&wrapper.reg_phy==regs&&!wrapper.reg_pcs&&!wrapper.reg_pma);
  assert(!probe_create_phys(&pdev.dev,&wrapper,profiles[f])&&created==1&&wrapper.phys[0].phy==&created_phys[0]&&wrapper.phys[0].phy_cfg==profiles[f]->phy_cfg&&wrapper.phys[0].pmu_offset==profiles[f]->pmu_offset_usbdrd0_phy);cases++;
 }
 struct exynos5_usbdrd_phy_config legacy_cfg[2]={d->phy_cfg[0],d->phy_cfg[0]};legacy.phy_cfg=legacy_cfg;legacy.num_phys=0;setup(&legacy,true);resources=3;maps=created=0;struct platform_device old_pdev={.dev={.of_node=(void*)1}};
 assert(!probe_resources(&old_pdev,&wrapper,&legacy)&&maps==3);assert(!probe_create_phys(&old_pdev.dev,&wrapper,&legacy)&&created==2);cases++;
 printf("Zuma USB DRD: %u actual-C callback/core lifecycle cases pass (UBSan; MMIO/PMU/resources modeled)\n",cases);
}

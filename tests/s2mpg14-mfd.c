#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>
typedef uint8_t u8;
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define EPROBE_DEFER 517
#define GFP_KERNEL 0
#define ACPM_ADDR_BITS 8
#define REGCACHE_NONE 0
struct regmap_range {unsigned range_min,range_max;};
#define regmap_reg_range(a,b) {a,b}
struct regmap_access_table {const struct regmap_range *yes_ranges,*no_ranges;unsigned n_yes_ranges,n_no_ranges;};
struct regmap_config {const char *name;unsigned reg_bits,val_bits,max_register;const struct regmap_access_table *rd_table,*wr_table;unsigned cache_type;bool use_single_read,use_single_write;};
struct regmap {int bank;};
struct of_device_id {const char *compatible;const void *data;};
/* ACTUAL TYPES */
/* ACTUAL CONFIG */
struct device_node {int unused;struct device_node *parent;const char *compatible;};
struct device {struct device *parent;struct device_node *of_node;void *data;const struct sec_pmic_acpm_platform_data *match;unsigned props;uint64_t coherent_dma_mask,*dma_mask;};
struct platform_device {struct device dev;};
struct acpm_handle {int unused;};
struct sec_pmic_acpm_shared_bus_context {struct acpm_handle *acpm;unsigned acpm_chan_id;u8 speedy_channel;};
enum {SEC_PMIC_ACPM_ACCESSTYPE_COMMON=0,SEC_PMIC_ACPM_ACCESSTYPE_PMIC=1,SEC_PMIC_ACPM_ACCESSTYPE_RTC=2,SEC_PMIC_ACPM_ACCESSTYPE_METER=10};
struct sec_platform_data {int unused;};
struct sec_pmic_dev {struct device *dev;int device_type;void *i2c;int irq;struct regmap *regmap_pmic;struct sec_platform_data *pdata;};
struct i2c_client {int unused;};
struct regmap_irq_chip_data {int unused;};
struct mfd_cell {const char *name;};
#define MFD_CELL_NAME(n) {n}
#define MFD_CELL_RES(n,...) {n}
#define MFD_CELL_OF(n,...) {n}
static unsigned acpm_calls,irq_calls,maps,child_calls,wakeups,irq_init_calls,pm_calls,mask_seen;static int fail_bank=-1,acpm_error,irq_error,children_error,irq_init_error;
static unsigned irqs;static const struct mfd_cell *last_cells;static int last_count;static void *last_domain;
static struct regmap map[16];static struct acpm_handle handle;static struct regmap_irq_chip_data irq_data;static struct sec_platform_data pd;
static void *allocs[64];static unsigned nalloc;
static void reset(void){for(unsigned i=0;i<nalloc;i++)free(allocs[i]);nalloc=0;acpm_calls=irq_calls=maps=child_calls=wakeups=irq_init_calls=pm_calls=mask_seen=irqs=0;fail_bank=-1;acpm_error=irq_error=children_error=irq_init_error=0;last_cells=NULL;last_count=0;last_domain=(void*)1;}
static void *devm_kzalloc(struct device *d,size_t n,int flags){assert(nalloc<64);return allocs[nalloc++]=calloc(1,n);}
static void *device_get_match_data(struct device *d){return (void*)d->match;}
static bool device_property_present(struct device *d,const char *p){const char *names[]={"interrupts","interrupts-extended","wakeup-source","system-power-controller"};for(unsigned i=0;i<4;i++)if(!strcmp(p,names[i]))return d->props&(1U<<i);assert(0);return false;}
static bool device_property_read_bool(struct device *d,const char *p){return device_property_present(d,p);}
static int dev_err_probe(struct device *d,int e,const char *fmt,...){return e;}
__attribute__((unused)) static void *dev_get_drvdata(struct device *d){acpm_calls++;return d->data;}
__attribute__((unused)) static struct acpm_handle *devm_acpm_get_by_node(struct device *d,struct device_node *n){acpm_calls++;return acpm_error?ERR_PTR(acpm_error):&handle;}
__attribute__((unused)) static bool of_device_is_compatible(struct device_node *n,const char *c){return n && n->compatible && !strcmp(n->compatible,c);}
static const char *dev_name(struct device *d){(void)d;return "acpm_mfd_bus";}
static int platform_get_irq(struct platform_device *p,unsigned index){irq_calls++;return irq_error?irq_error:17;}
static struct regmap *sec_pmic_acpm_regmap_init(struct device *d,struct sec_pmic_acpm_shared_bus_context *shared,int bank,const struct regmap_config *cfg,bool attach){assert(shared->acpm==&handle && shared->acpm_chan_id==2);assert(cfg);if(d->match==&s2mpg14_data){assert(shared->speedy_channel==0);assert(bank==0 || bank==1);assert(attach==(bank==0));}maps++;mask_seen|=1U<<bank;return fail_bank==bank?ERR_PTR(-EIO):&map[bank];}
static int sec_pmic_probe(struct device *,int,unsigned,struct regmap *,struct i2c_client *);
static void devm_device_init_wakeup(struct device *d){wakeups++;}
/* ACTUAL PROBES */
static void dev_set_drvdata(struct device *d,void *p){d->data=p;}
static struct sec_platform_data *sec_pmic_parse_dt_pdata(struct device *d){return &pd;}
static struct regmap_irq_chip_data *sec_irq_init(struct sec_pmic_dev *s){irq_init_calls++;assert(s->device_type!=S2MPG14);return irq_init_error?ERR_PTR(irq_init_error):&irq_data;}
static void pm_runtime_set_active(struct device *d){pm_calls++;}
static void *regmap_irq_get_domain(struct regmap_irq_chip_data *d){assert(d==&irq_data);return d;}
static int devm_mfd_add_devices(struct device *d,int id,const struct mfd_cell *cells,int n,void *r,int base,void *domain){child_calls++;last_cells=cells;last_count=n;last_domain=domain;return children_error;}
static void sec_pmic_configure(struct sec_pmic_dev *s){}
static void sec_pmic_dump_rev(struct sec_pmic_dev *s){}
static bool device_may_wakeup(struct device *d){return d->props&4;}
static void enable_irq_wake(int irq){assert(irq==17);irqs++;}
static void disable_irq_wake(int irq){assert(irq==17);irqs++;}
static void disable_irq(int irq){assert(irq==17);irqs++;}
static void enable_irq(int irq){assert(irq==17);irqs++;}
/* ACTUAL CORE */
static bool allowed(const struct regmap_config *cfg,bool write,unsigned reg){const struct regmap_access_table *t=write?cfg->wr_table:cfg->rd_table;if(reg>cfg->max_register)return false;for(unsigned i=0;i<t->n_no_ranges;i++)if(reg>=t->no_ranges[i].range_min && reg<=t->no_ranges[i].range_max)return false;if(!t->n_yes_ranges)return true;for(unsigned i=0;i<t->n_yes_ranges;i++)if(reg>=t->yes_ranges[i].range_min && reg<=t->yes_ranges[i].range_max)return true;return false;}
int main(void){unsigned cases=0;assert(ARRAY_SIZE(sec_pmic_acpm_of_match)==5);
 assert(s2mpg14_data.regulators_only && !s2mpg10_data.regulators_only && !s2mpg11_data.regulators_only);
 for(unsigned reg=0;reg<256;reg++)for(unsigned wr=0;wr<2;wr++){
  assert(allowed(&s2mpg14_regmap_config_common,wr,reg)==(!wr && reg==0xb));
  assert(allowed(&s2mpg14_regmap_config_pmic,wr,reg)==(reg==0x2e||reg==0x32||reg==0x33||reg==0x3d||reg==0x43||reg==0x44));cases+=2;
 }
 assert(s2mpg14_regmap_config_common.cache_type==REGCACHE_NONE && s2mpg14_regmap_config_pmic.cache_type==REGCACHE_NONE);
 assert(s2mpg14_regmap_config_common.use_single_read && s2mpg14_regmap_config_common.use_single_write && s2mpg14_regmap_config_pmic.use_single_read && s2mpg14_regmap_config_pmic.use_single_write);
 struct device_node acpm_node={.compatible="google,gs-acpm-ipc"},bus_node={.parent=&acpm_node},node={.parent=&bus_node};struct device parent={.of_node=&node,.data=&handle};struct platform_device p={.dev={.parent=&parent,.match=&s2mpg14_data}};
 reset();assert(!sec_pmic_acpm_probe(&p));assert(acpm_calls==1 && !irq_calls && maps==2 && mask_seen==3 && !irq_init_calls && child_calls==1 && last_count==1 && !last_domain && !strcmp(last_cells[0].name,"s2mpg14-regulator") && !wakeups);assert(!sec_pmic_suspend(&p.dev) && !sec_pmic_resume(&p.dev) && !irqs);cases++;
 for(unsigned i=0;i<4;i++){reset();p.dev.props=1U<<i;assert(sec_pmic_acpm_probe(&p)==-EINVAL && !acpm_calls && !maps && !child_calls);cases++;}p.dev.props=0;
 for(int bank=0;bank<=1;bank++){reset();fail_bank=bank;assert(sec_pmic_acpm_probe(&p)==-EIO && !child_calls && maps==(unsigned)bank+1);cases++;}
 reset();parent.data=NULL;assert(sec_pmic_acpm_probe(&p)==-EPROBE_DEFER && !maps && !irq_calls && !child_calls);parent.data=&handle;cases++;
 reset();children_error=-EIO;assert(sec_pmic_acpm_probe(&p)==-EIO && child_calls==1 && !wakeups);cases++;
 for(unsigned i=0;i<2;i++){reset();p.dev.match=i?&s2mpg11_data:&s2mpg10_data;p.dev.props=4;assert(!sec_pmic_acpm_probe(&p));assert(irq_calls==1 && irq_init_calls==1 && maps==(i?3:4) && mask_seen==(i?1027:1031) && last_count==(i?3:5) && last_domain==&irq_data && wakeups==1);assert(!sec_pmic_suspend(&p.dev) && !sec_pmic_resume(&p.dev) && irqs==4);cases++;
 reset();irq_error=-EPROBE_DEFER;assert(sec_pmic_acpm_probe(&p)==-EPROBE_DEFER && !maps && !child_calls);cases++;
 reset();irq_init_error=-EIO;assert(sec_pmic_acpm_probe(&p)==-EIO && !child_calls);cases++;}
 reset();p.dev.match=NULL;assert(sec_pmic_acpm_probe(&p)==-ENODEV && !acpm_calls);cases++;
 reset();printf("S2MPG14 MFD: %u actual-C profile/probe/map/PM cases pass (UBSan; transport/devres modeled)\n",cases);
}

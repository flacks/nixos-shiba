/* SPDX-License-Identifier: GPL-2.0 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
typedef uint8_t u8; typedef uint32_t u32; typedef int raw_spinlock_t;
#define __iomem
#define NUM_SYS_POWERDOWN 3
enum sys_powerdown { SYS_AFTR, SYS_LPA, SYS_SLEEP };
#define BIT(n) (1UL<<(n))
#define GENMASK(h,l) ((~0UL>>(63-(h)))&(~0UL<<(l)))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define IS_ALIGNED(x,a) (!((x)&((a)-1)))
#define WARN_ON(x) (!!(x))
#define pr_warn(...) ((void)0)
#define GFP_KERNEL 0
#define REGCACHE_NONE 0
#define IORESOURCE_MEM 0
#define PLATFORM_DEVID_NONE -1
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
struct regmap_range {unsigned range_min,range_max;};
#define regmap_reg_range(a,b) {a,b}
struct regmap_access_table {const struct regmap_range *yes_ranges,*no_ranges;unsigned n_yes_ranges,n_no_ranges;};
struct regmap_config {const char *name;unsigned reg_bits,reg_stride,val_bits,max_register;const struct regmap_access_table *rd_table,*wr_table;bool fast_io,use_raw_spinlock,use_single_read,use_single_write;int (*reg_read)(void*,unsigned,unsigned*);int (*reg_write)(void*,unsigned,unsigned);int (*reg_update_bits)(void*,unsigned,unsigned,unsigned);};
struct regmap {bool max_register_is_set,cache_only,force_write_field;unsigned max_register;void *dev,*cache_ops,*bus_context;bool (*readable_reg)(void*,unsigned),(*writeable_reg)(void*,unsigned),(*volatile_reg)(void*,unsigned);int (*reg_read)(void*,unsigned,unsigned*);int (*reg_write)(void*,unsigned,unsigned);const struct regmap_access_table *rd_table,*wr_table,*volatile_table;struct {bool format_write;}format;int (*reg_update_bits)(void*,unsigned,unsigned,unsigned);};
struct device {void *of_node;const char *compatible;};
struct platform_device {struct device dev;void *data;};
struct resource {uintptr_t start;size_t size;};
struct of_device_id {const char *compatible;const void *data;};
struct mfd_cell {const char *name;};
struct arm_smccc_res {unsigned long a0;};
/* ACTUAL HEADER */
static u32 bank[0x10000/4];static unsigned reads;
static u32 readl_relaxed(const void *p){assert((const u32*)p>=bank && (const u32*)p<bank+ARRAY_SIZE(bank));reads++;return *(const u32*)p;}
/* ACTUAL CONTEXT */
static bool regmap_reg_in_range(unsigned r,const struct regmap_range *range){return r>=range->range_min&&r<=range->range_max;}
static unsigned regmap_reg_addr(struct regmap *m,unsigned reg){return reg;}
static int _regmap_read(struct regmap *,unsigned,unsigned *);
static int _regmap_write(struct regmap *,unsigned,unsigned);
/* ACTUAL RANGES */
/* EL3 model: records exact arguments; can fail before or after applying a call. */
static struct {unsigned long a[8];} calls[64];
static unsigned ncalls,fail_at;static bool apply_on_error;
static void arm_smccc_smc(unsigned long a0,unsigned long a1,unsigned long a2,unsigned long a3,unsigned long a4,unsigned long a5,unsigned long a6,unsigned long a7,struct arm_smccc_res *res){
 assert(ncalls<ARRAY_SIZE(calls));calls[ncalls++]=(typeof(calls[0])){{a0,a1,a2,a3,a4,a5,a6,a7}};
 assert(a0==0x82000504 && a1>=0x15460000 && a1<0x15470000 && !a5 && !a6 && !a7);
 bool failed=fail_at==ncalls;res->a0=failed?(unsigned long)-EINVAL:0;
 if(failed&&!apply_on_error)return;
 unsigned offset=a1-0x15460000;assert(!(offset%4));
 if(a2==2){assert(offset<0x4000);bank[offset/4]=(bank[offset/4]&~a3)|(a4&a3);}
 else {assert(a2==1 && !a4);unsigned alias=offset&0xc000;offset&=~0xc000;
  if(alias){assert((alias==0x8000||alias==0xc000)&&a3<32);if(alias==0xc000)bank[offset/4]|=BIT(a3);else bank[offset/4]&=~BIT(a3);}
  else bank[offset/4]=a3;
 }
}
/* ACTUAL SOC */
#define exynos_pmu_data_arm_ptr(x) NULL
/* ACTUAL CONFIG */
static struct regmap map;static struct regmap_config config;
static unsigned secure_inits,syscon_regs,fallbacks,cpu_setups,mfd_adds,children;
static void *allocation;
static void *devm_platform_ioremap_resource(struct platform_device *p,int n){assert(!n);return bank;}
static void *devm_kzalloc(struct device *d,size_t n,int f){assert(!allocation);return allocation=calloc(1,n);}
static struct resource *platform_get_resource(struct platform_device *p,int type,int n){static struct resource r={0x15460000,0x10000};assert(!n);return &r;}
static size_t resource_size(struct resource *r){return r->size;}
static const void *of_device_get_match_data(struct device *d){for(unsigned i=0;exynos_pmu_of_device_ids[i].compatible;i++)if(!strcmp(exynos_pmu_of_device_ids[i].compatible,d->compatible))return exynos_pmu_of_device_ids[i].data;return NULL;}
static struct regmap *devm_regmap_init(struct device *d,void *bus,void *ctx,const struct regmap_config *c){assert(!bus);secure_inits++;config=*c;map=(struct regmap){.max_register_is_set=true,.max_register=c->max_register,.rd_table=c->rd_table,.wr_table=c->wr_table,.bus_context=ctx,.reg_read=c->reg_read,.reg_write=c->reg_write,.reg_update_bits=c->reg_update_bits};return &map;}
static int of_syscon_register_regmap(void *np,struct regmap *m){syscon_regs++;return 0;}
static struct regmap *syscon_node_to_regmap(void *np){fallbacks++;return &map;}
static int dev_err_probe(struct device *d,int e,const char *fmt,...){return e;}
#define raw_spin_lock_init(x) (*(x)=1)
static int setup_cpuhp_and_cpuidle(struct device *d){cpu_setups++;return 0;}
/* Zuma never registers CPU hotplug, even on the MFD failure path. */
#define destroy_cpuhp_and_cpuidle() assert(0 && "unexpected CPU teardown")
static int mfd_error;
static void platform_set_drvdata(struct platform_device *p,void *d){p->data=d;}
static int devm_mfd_add_devices(struct device *d,int id,const struct mfd_cell *c,unsigned n,void *r,int irq,void *domain){assert(n==1&&!strcmp(c[0].name,"exynos-clkout"));mfd_adds++;return mfd_error;}
static int devm_of_platform_populate(struct device *d){children++;return 0;}
#define dev_err(...) ((void)0)
#define dev_dbg(...) ((void)0)
/* ACTUAL PROBE */
/* Read/write boundary models enforce the core tables and public stride. UPDATE
 * below is the actual regmap core dispatch, including its accelerated path. */
static int _regmap_read(struct regmap *m,unsigned r,unsigned *v){if(r%4||!regmap_readable(m,r))return -EIO;return m->reg_read(m->bus_context,r,v);}
static int _regmap_write(struct regmap *m,unsigned r,unsigned v){if(r%4||!regmap_writeable(m,r))return -EIO;return m->reg_write(m->bus_context,r,v);}
static bool allowed(unsigned r){switch(r){case 0x810:case 0x1220:case 0x1244:case 0x1520:case 0x1544:case 0x3b44:case 0x2a84:case 0x3eb0:case 0x3ec0:return true;default:return false;}}
static bool writable(unsigned r){return allowed(r)&&r!=0x3b44&&r!=0x2a84;}
static void reset(void){ncalls=reads=fail_at=0;apply_on_error=false;memset(calls,0,sizeof(calls));}
int main(int argc,char **argv){
 assert(argc==2);bool full=!strcmp(argv[1],"full"),access=full||!strcmp(argv[1],"access");unsigned cases=0;
 struct platform_device p={.dev={.compatible="google,zuma-pmu"}};
 if(!of_device_get_match_data(&p.dev)){fputs("missing google,zuma-pmu secure match\n",stderr);return 1;}
 assert(!exynos_pmu_probe(&p));assert(secure_inits==1&&syscon_regs==1&&!fallbacks&&!cpu_setups&&mfd_adds==1&&children==1);
 assert(p.data==pmu_context&&pmu_context->pmureg==&map&&pmu_context->cpupm_lock==1);
 assert(!pmu_context->sys_inreboot&&!pmu_context->sys_insuspend);
 assert(config.reg_bits==32&&config.val_bits==32&&config.reg_stride==4&&config.max_register==0xfffc&&config.fast_io&&config.use_raw_spinlock&&config.use_single_read&&config.use_single_write);
 assert(map.bus_context==(void*)0x15460000&&map.reg_read==tensor_sec_reg_read&&map.reg_write==tensor_sec_reg_write);
 assert(!pmu_context->pmu_data->pmu_init&&!pmu_context->pmu_data->powerdown_conf&&!pmu_context->pmu_data->pmu_config);cases++;
 if(access)for(unsigned r=0;r<0x10004;r++){
  unsigned v=0;reset();assert(_regmap_read(&map,r,&v)==(allowed(r)?0:-EIO));assert(reads==allowed(r)&&!ncalls);cases++;
  reset();assert(_regmap_write(&map,r,0x12345678)==(writable(r)?0:-EIO));assert(!reads&&ncalls==writable(r));if(ncalls)assert(calls[0].a[1]==0x15460000+r&&calls[0].a[2]==1&&calls[0].a[3]==0x12345678);cases++;
 }
 if(full){
  reset();bool changed=true;int ret=_regmap_update_bits(&map,0x2a84,1,1,&changed,false);
  if(ret!=-EACCES||ncalls||reads||changed){fprintf(stderr,"read-only HSI0 UPDATE escaped: ret=%d SMC=%u reads=%u changed=%d\n",ret,ncalls,reads,changed);return 1;}cases++;
  for(unsigned r=0;r<0x10004;r++){
   reset();int want=writable(r)?0:-EACCES;assert(map.reg_update_bits(map.bus_context,r,1,1)==want);assert(!reads&&ncalls==writable(r));cases++;
   reset();ret=_regmap_update_bits(&map,r,1,1,NULL,false);assert(ret==(allowed(r)?want:-EIO));assert(!reads&&ncalls==writable(r));cases++;
  }
  reset();assert(map.reg_update_bits(map.bus_context,UINT32_MAX,1,1)==-EACCES&&!ncalls&&!reads);cases++;
  for(unsigned mask=0;mask<256;mask++)for(unsigned value=0;value<256;value++){
   reset();bank[0x3eb0/4]=0xa5a55a5a;assert(!_regmap_update_bits(&map,0x3eb0,mask,value,NULL,false));assert(bank[0x3eb0/4]==((0xa5a55a5a&~mask)|(value&mask)));assert(ncalls==(unsigned)__builtin_popcount(mask));
   unsigned j=0;for(unsigned bit=0;bit<8;bit++)if(mask&BIT(bit)){assert(calls[j].a[1]==0x15460000+0x3eb0+((value&BIT(bit))?0xc000:0x8000));assert(calls[j].a[2]==1&&calls[j].a[3]==bit);j++;}cases++;
  }
  reset();bank[0x810/4]=0xffff0000;assert(!_regmap_update_bits(&map,0x810,0x00ff00ff,0x12345678,NULL,false));assert(ncalls==1&&calls[0].a[1]==0x15460810&&calls[0].a[2]==2&&calls[0].a[3]==0x00ff00ff&&calls[0].a[4]==0x12345678&&bank[0x810/4]==0xff340078);cases++;
  reset();assert(!_regmap_update_bits(&map,0x3eb0,BIT(31),BIT(31),NULL,false));assert(calls[0].a[3]==31);cases++;
  for(unsigned fail=1;fail<=3;fail++)for(unsigned applied=0;applied<2;applied++){
   reset();fail_at=fail;apply_on_error=applied;bank[0x3eb0/4]=0;changed=true;
   assert(_regmap_update_bits(&map,0x3eb0,7,7,&changed,false)==-EINVAL&&ncalls==fail&&!changed);assert(bank[0x3eb0/4]==(BIT(fail-1+applied)-1));cases++;
  }
  reset();fail_at=1;assert(_regmap_write(&map,0x3eb0,0)==-EINVAL&&ncalls==1);cases++;
  reset();fail_at=1;assert(_regmap_update_bits(&map,0x810,1,1,NULL,false)==-EINVAL&&ncalls==1);cases++;
  reset();map.cache_only=true;assert(_regmap_update_bits(&map,0x3eb0,1,1,NULL,false)==-EBUSY&&!ncalls&&!reads);map.cache_only=false;cases++;
 }
 free(allocation);allocation=NULL;p.dev.compatible="google,gs101-pmu";assert(!exynos_pmu_probe(&p));assert(cpu_setups==1&&map.reg_update_bits==tensor_sec_update_bits);reset();assert(!map.reg_update_bits(map.bus_context,GS101_SYSTEM_CONFIGURATION,1,1));assert(calls[0].a[2]==2);free(allocation);cases++;
 allocation=NULL;
 p.dev.compatible="google,zuma-pmu";
 mfd_error=-EIO;
 assert(exynos_pmu_probe(&p)==-EIO);
 assert(cpu_setups==1 && mfd_adds==3 && children==2);
 free(allocation);
 cases++;
 printf("Zuma PMU %s: %u actual-C probe/table/SMC/regmap cases pass (UBSan; devres/MMIO/EL3 modeled)\n",argv[1],cases);
}

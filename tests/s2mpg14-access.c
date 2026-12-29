#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
typedef uint8_t u8;
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define ACPM_ADDR_BITS 8
#define ACPM_MAX_BULK_DATA 8
#define BITS_TO_BYTES(n) (((n)+7)/8)
#define REGCACHE_NONE 0
#define GFP_KERNEL 0
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
/* ACTUAL INTERFACE */
struct regmap_range {unsigned range_min,range_max;};
#define regmap_reg_range(a,b) {a,b}
struct regmap_access_table {const struct regmap_range *yes_ranges,*no_ranges;unsigned n_yes_ranges,n_no_ranges;};
struct regmap_config {const char *name;unsigned reg_bits,val_bits,max_register;const struct regmap_access_table *rd_table,*wr_table;unsigned cache_type;bool use_single_read,use_single_write;};
struct regmap_bus {int (*write)(void *,const void *,size_t);int (*read)(void *,const void *,size_t,void *,size_t);int (*reg_update_bits)(void *,unsigned,unsigned,unsigned);size_t max_raw_read,max_raw_write;};
struct regmap {bool max_register_is_set,cache_only,force_write_field;unsigned max_register;void *dev,*cache_ops,*bus_context;bool (*readable_reg)(void*,unsigned),(*writeable_reg)(void*,unsigned),(*volatile_reg)(void*,unsigned);int (*reg_read)(void*,unsigned,unsigned*);const struct regmap_access_table *rd_table,*wr_table,*volatile_table;struct {bool format_write;}format;int (*reg_update_bits)(void*,unsigned,unsigned,unsigned);const struct regmap_bus *bus;};
struct device {int unused;};
static bool regmap_reg_in_range(unsigned r,const struct regmap_range *range){return r>=range->range_min&&r<=range->range_max;}
static unsigned regmap_reg_addr(struct regmap *m,unsigned reg){return reg;}
static int _regmap_read(struct regmap *,unsigned,unsigned *);
static int _regmap_write(struct regmap *,unsigned,unsigned);
/* ACTUAL CONFIG */
/* ACTUAL RANGE */
static int has_read(void *c,unsigned r,unsigned *v){*v=0xfc;return 0;}
static struct regmap maps[2];static unsigned nmap;static void *contexts[2];static unsigned nctx;
static void *devm_kzalloc(struct device *d,size_t n,int f){assert(nctx<2);return contexts[nctx++]=calloc(1,n);}
static struct regmap *devm_regmap_init(struct device *d,const struct regmap_bus *b,void *ctx,const struct regmap_config *c){assert(nmap<2);struct regmap *m=&maps[nmap++];*m=(struct regmap){.max_register_is_set=true,.max_register=c->max_register,.rd_table=c->rd_table,.wr_table=c->wr_table,.bus_context=ctx,.reg_update_bits=b->reg_update_bits,.bus=b,.reg_read=has_read};return m;}
static struct regmap *dev_err_cast_probe(struct device *d,struct regmap *e,const char *fmt,...){return e;}
static struct regmap *dev_err_ptr_probe(struct device *d,int e,const char *fmt,...){return ERR_PTR(e);}
static int regmap_attach_dev(struct device *d,struct regmap *m,const struct regmap_config *cfg){return 0;}
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
static unsigned blocked;
#define pr_err(msg) do { \
    assert(!strcmp(msg, "shiba-ram-acpm: blocked PMIC write\n")); \
    blocked++; \
} while (0)
#endif
/* ACTUAL BUS */
/* FIRMWARE MODEL */
static int _regmap_read(struct regmap *m,unsigned reg,unsigned *v){if(!regmap_readable(m,reg))return -EIO;u8 r=reg,val;int ret=m->bus->read(m->bus_context,&r,1,&val,1);if(!ret)*v=val;return ret;}
static int _regmap_write(struct regmap *m,unsigned reg,unsigned val){if(!regmap_writeable(m,reg))return -EIO;u8 data[]={reg,val};return m->bus->write(m->bus_context,data,2);}
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
static unsigned test_ram_bus(struct regmap *map, unsigned bank)
{
    struct sec_pmic_acpm_bus_context *ctx = map->bus_context;
    const struct regmap_config *cfg = ctx->access_config;
    unsigned cases = 0;

    assert(cfg && ctx->type == bank);
    /* The normal table rejects bulk transfers before consulting permissions.
     * Exercise the table-less fallback too, so it cannot bypass the RAM guard. */
    for (unsigned fallback = 0; fallback <= 1; fallback++) {
        ctx->access_config = fallback ? NULL : cfg;
        for (unsigned reg = 0; reg < 256; reg++) {
            u8 data[9] = { reg, 0xfc }, out[8] = {};
            bool allowed = fallback || (bank ?
                (reg == 0x2e || reg == 0x32 || reg == 0x33 ||
                 reg == 0x3d || reg == 0x43 || reg == 0x44) : reg == 0x0b);
            unsigned before = blocked;
            reset(0);
            for (unsigned n = 1; n <= ACPM_MAX_BULK_DATA; n++) {
                bool scalar_only = !fallback && n > 1;
                int ret = map->bus->write(ctx, data, n + 1);
                assert(ret == (scalar_only ? -EINVAL : -EACCES));
                assert(!seen.calls && blocked == before + !scalar_only);
                before = blocked;
                cases++;
            }
            for (unsigned alias = 0; alias <= 1; alias++) {
                assert(map->bus->reg_update_bits(ctx, reg + alias * 256, 0xc0, 0xc0) == -EACCES);
                assert(!seen.calls && blocked == before + 1);
                before = blocked;
                cases++;
            }
            int ret = map->bus->read(ctx, data, 1, out, 1);
            assert(ret == (allowed ? 0 : -EACCES));
            assert(seen.calls == allowed && blocked == before);
            if (allowed)
                assert(seen.op == READ && seen.channel == 2 && seen.type == bank &&
                       seen.reg == reg && !seen.speedy && out[0] == 0xfc);
            cases++;
        }
    }
    ctx->access_config = cfg;
    return cases;
}

static unsigned test_ram_update(struct regmap *pmic, unsigned reg)
{
    unsigned before = blocked;
    bool changed = true;

    /* Both the volatile firmware UPDATE and the software read/modify/write
     * fallback must reject enable and selector changes, even when forced. */
    reset(0);
    assert(_regmap_update_bits(pmic, reg, 0xc0, 0, &changed, false) == -EACCES);
    assert(!changed && !seen.calls && blocked == before + 1);
    pmic->reg_update_bits = NULL;
    assert(_regmap_update_bits(pmic, reg, 0x3f, 1, &changed, true) == -EACCES);
    assert(!changed && seen.calls == 1 && seen.op == READ && seen.reg == reg);
    assert(blocked == before + 2);
    pmic->reg_update_bits = pmic->bus->reg_update_bits;
    return 2;
}
#endif

int main(void){
 struct device dev={0};struct sec_pmic_acpm_shared_bus_context shared={.acpm=&handle,.acpm_chan_id=2,.speedy_channel=0};
 struct regmap *common=sec_pmic_acpm_regmap_init(&dev,&shared,SEC_PMIC_ACPM_ACCESSTYPE_COMMON,&s2mpg14_regmap_config_common,true);
 struct regmap *pmic=sec_pmic_acpm_regmap_init(&dev,&shared,SEC_PMIC_ACPM_ACCESSTYPE_PMIC,&s2mpg14_regmap_config_pmic,false);
 assert(!IS_ERR(common) && !IS_ERR(pmic));unsigned cases=0;
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
 cases += test_ram_bus(common, 0);
 cases += test_ram_bus(pmic, 1);
 cases += test_ram_update(pmic, S2MPG14_PMIC_L4CTRL);
 cases += test_ram_update(pmic, S2MPG14_PMIC_L25CTRL);
#else
 reset(0);assert(!regmap_writeable(common,0xb) && regmap_volatile(common,0xb));int ret=_regmap_update_bits(common,0xb,0xff,0,NULL,false);
 if(ret!=-EACCES || seen.calls){fprintf(stderr,"CHIPID UPDATE escaped read-only map: ret=%d firmware_calls=%u\n",ret,seen.calls);return 1;}cases++;
 for(unsigned bank=0;bank<2;bank++)for(unsigned reg=0;reg<512;reg++){
  struct regmap *m=bank?pmic:common;bool writable=bank&&(reg==0x2e||reg==0x32||reg==0x33||reg==0x3d||reg==0x43||reg==0x44);reset(0);
  assert(m->bus->reg_update_bits(m->bus_context,reg,0x3f,0x3c)==(writable?0:-EACCES));assert(seen.calls==writable);cases++;
  if(writable)assert(seen.op==UPDATE && seen.type==1 && seen.reg==reg && seen.mask==0x3f && seen.value==0x3c);
  if(reg<256){u8 data[]={reg,0xfc},out=0;reset(0);assert(m->bus->write(m->bus_context,data,2)==(writable?0:-EACCES));assert(seen.calls==writable);cases++;
   bool readable=writable||(!bank && reg==0xb);reset(0);assert(m->bus->read(m->bus_context,data,1,&out,1)==(readable?0:-EACCES));assert(seen.calls==readable);cases++;
  }
 }
 for(unsigned n=2;n<=8;n++){u8 data[9]={0x32},out[8];reset(0);assert(pmic->bus->write(pmic->bus_context,data,n+1)==-EINVAL && !seen.calls);assert(pmic->bus->read(pmic->bus_context,data,1,out,n)==-EINVAL && !seen.calls);cases++;}
 reset(-ETIMEDOUT);assert(_regmap_update_bits(pmic,0x3d,0x3f,0x3c,NULL,false)==-ETIMEDOUT && seen.calls==1);cases++;
 reset(0);assert(pmic->bus->reg_update_bits(pmic->bus_context,0x3d,0x100,0)==-EINVAL && !seen.calls);assert(pmic->bus->reg_update_bits(pmic->bus_context,0x3d,0xff,0x100)==-EINVAL && !seen.calls);cases++;
#endif
 for(unsigned i=0;i<nctx;i++)free(contexts[i]);
#ifdef CONFIG_SHIBA_RAM_TOUCH_PROVIDER
 printf("S2MPG14 RAM access: %u cases pass, %u logged denials, no firmware writes or updates (UBSan; devres/firmware modeled)\n",cases,blocked);
#else
 printf("S2MPG14 access: %u actual-C bus/init + regmap UPDATE cases pass (UBSan; devres/firmware modeled)\n",cases);
#endif
}

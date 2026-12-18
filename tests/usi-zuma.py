"""Exercise actual USI configure/probe/cleanup C with faulted kernel boundaries."""
from pathlib import Path
import hashlib, re, subprocess, sys, tempfile
raw=(Path(sys.argv[1])/'drivers/soc/samsung/exynos-usi.c').read_text()
source=raw[:raw.index('static int __maybe_unused exynos_usi_resume_noirq')]
source='\n'.join(l for l in source.splitlines() if not l.startswith('#include'))
prefix=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
#define BIT(n) (1U<<(n))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define __iomem
#define GFP_KERNEL 0
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_HSI2C11_ADAPTER 1
#define MODULE_DEVICE_TABLE(a,b)
#define USI_MODE_NONE 0
#define USI_MODE_UART 1
#define USI_MODE_SPI 2
#define USI_MODE_I2C 3
#define USI_MODE_I2C1 4
#define USI_MODE_I2C0_1 5
#define USI_MODE_UART_I2C1 6
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
struct device_node {int unused;};
struct device {struct device_node *of_node;};
struct platform_device {struct device dev;void *data;};
struct of_device_id {const char *compatible;const void *data;};
struct clk_bulk_data {const char *id;};
struct regmap {int unused;};
static struct device_node node;
static struct platform_device pdev={{&node},NULL};
static struct regmap map;
static u32 regs[8], swconf;
static bool enabled,mapped,child_live,spi20;
static int fault,actions,entries,writes,option_writes,con_writes,populated,depopulated,freed;
static const void *match;
static bool shiba_hsi2c11_adapter_ready(void) { assert(!spi20); return fault != 15; }
static bool shiba_spi20_adapter_ready(void) { assert(spi20); return fault != 15; }
static struct {int type;void (*fn)(void *);void *data;} stack[8];
static void *allocs[4];static unsigned int alloc_count;
static void push(int type,void (*fn)(void *),void *data){stack[entries].type=type;stack[entries].fn=fn;stack[entries++].data=data;}
static int clk_bulk_prepare_enable(size_t n,struct clk_bulk_data *c){assert(n==2&&c&&!enabled);if(fault==6)return -EIO;enabled=true;return 0;}
static void clk_bulk_disable_unprepare(size_t n,struct clk_bulk_data *c){assert(n==2&&c&&enabled);enabled=false;}
static u32 readl(void *p){assert(mapped&&enabled);unsigned long off=(char *)p-(char *)regs;assert(off==4||off==8);if(fault==7&&off==4)return 1;if(fault==14&&off==8&&con_writes)return 3;return regs[off/4];}
static void writel(u32 v,void *p){assert(mapped&&enabled);unsigned long off=(char *)p-(char *)regs;assert(off==4||off==8);writes++;if(off==8)option_writes++;else {con_writes++;if(v&1)assert(!child_live);}regs[off/4]=v;}
static void udelay(unsigned int n){assert(n==1);}
static int regmap_update_bits(struct regmap *r, unsigned int off, unsigned int mask,
                              unsigned int value)
{
    assert(r == &map && mask == 7);
    assert(off == (spi20 ? 0x101c : 0xc) && value == (spi20 ? 2 : 4));
    if (fault == 5)
        return -EIO;
    swconf = (swconf & ~mask) | value;
    return 0;
}
static int of_property_read_u32(struct device_node *n, const char *s, u32 *v)
{
    assert(n == &node && !strcmp(s, "samsung,mode"));
    *v = fault == 2 ? USI_MODE_UART : spi20 ? USI_MODE_SPI : USI_MODE_I2C;
    return 0;
}
static bool of_property_read_bool(struct device_node *n, const char *s)
{
    assert(n == &node);
    if (!strcmp(s, "samsung,usi2-hsi0"))
        return spi20;
    assert(!strcmp(s, "samsung,clkreq-on"));
    return fault == 3;
}
static struct regmap *syscon_regmap_lookup_by_phandle_args(struct device_node *n,
                                                          const char *s, int count,
                                                          unsigned int *v)
{
    assert(n == &node && !strcmp(s, "samsung,sysreg") && count == 1);
    *v = spi20 ? 0x101c : 0xc;
    return fault == 4 ? ERR_PTR(-EINVAL) : &map;
}
static bool of_machine_is_compatible(const char *s){assert(!strcmp(s,"google,ZUMA SHIBA"));return fault!=1;}
static void *devm_kzalloc(struct device *d,size_t size,int flags){assert(d==&pdev.dev&&flags==0);void *p=calloc(1,size);assert(p);allocs[alloc_count++]=p;return p;}
static void *devm_kcalloc(struct device *d,size_t n,size_t size,int flags){return devm_kzalloc(d,n*size,flags);}
static int devm_clk_bulk_get(struct device *d,size_t n,struct clk_bulk_data *c){assert(d==&pdev.dev&&n==2&&!strcmp(c[0].id,"pclk")&&!strcmp(c[1].id,"ipclk"));return fault==12?-ENOENT:0;}
static void *devm_platform_ioremap_resource(struct platform_device *p,int i){assert(p==&pdev&&i==0);if(fault==13)return ERR_PTR(-EBUSY);mapped=true;push(2,NULL,NULL);return regs;}
static const void *of_device_get_match_data(struct device *d){assert(d==&pdev.dev);return match;}
static void platform_set_drvdata(struct platform_device *p,void *data){assert(p==&pdev);p->data=data;}
static int devm_add_action_or_reset(struct device *d,void (*fn)(void *),void *data){assert(d==&pdev.dev);actions++;if(fault==7+actions){fn(data);return -ENOMEM;}push(1,fn,data);return 0;}
static int of_platform_populate(struct device_node *n,void *matches,void *lookup,struct device *d){assert(n==&node&&!matches&&!lookup&&d==&pdev.dev);assert(actions==2&&mapped&&!enabled&&regs[1]==0&&regs[2]==1);child_live=true;populated++;return fault==10?-ENOMEM:0;}
static void of_platform_depopulate(struct device *d){assert(d==&pdev.dev&&mapped);depopulated++;if(child_live){child_live=false;freed++;}}
static void log_message(const char *s,...) __attribute__((format(printf,1,2)));
static void log_message(const char *s,...){(void)s;}
#define dev_dbg(d,...) log_message(__VA_ARGS__)
#define dev_info(d,...) log_message(__VA_ARGS__)
static void cleanup(void){while(entries){entries--;if(stack[entries].type==1)stack[entries].fn(stack[entries].data);else {assert(!child_live&&!enabled);mapped=false;}}while(alloc_count)free(allocs[--alloc_count]);assert(!enabled&&!mapped&&!child_live);}
"""
suffix=r"""
static void exercise(bool use_spi20)
{
    spi20 = use_spi20;
    match = &zuma_usi_data;
    for (fault = 0; fault <= 15; fault++) {
        memset(regs, 0, sizeof(regs));
        regs[2] = 1;
        swconf = spi20 ? 0xa2 : 0xa4;
        enabled = mapped = child_live = false;
        actions = entries = writes = option_writes = con_writes = 0;
        populated = depopulated = freed = 0;
        int ret = exynos_usi_probe(&pdev);
        if (fault == 0 || fault == 11)
            assert(ret == 0 && child_live);
        else
            assert(ret < 0 && child_live == (populated != 0));
        cleanup();
        assert(!option_writes && regs[2] == 1);
        if (populated)
            assert(depopulated == 1 && freed == 1 && (regs[1] & 1));
        if ((fault >= 1 && fault <= 4) || fault == 15)
            assert(writes == 0);
        if (fault == 7 || fault == 14)
            assert(regs[1] & 1);
    }
}
int main(void)
{
    exercise(false);
    exercise(true);
    puts("32 USI cases passed for HSI2C11 and SPI20, with inherited OPTION preserved");
}
"""
with tempfile.TemporaryDirectory(prefix='shiba-usi-test-') as tmp:
 c=Path(tmp)/'test.c';exe=Path(tmp)/'test';c.write_text(prefix+'\n'+source+'\n'+suffix)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-const-variable',str(c),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)
print('exynos-usi.c sha256:',hashlib.sha256(raw.encode()).hexdigest())

"""Execute the actual adapter probe, reset, timing, IRQ and reject callbacks.
Instrument MMIO/clock/IRQ/devres boundaries; no phone access. Argument: kernel tree.
"""
from pathlib import Path
import hashlib
import re
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
repeater_integration = '--repeater-integration' in sys.argv[2:]
regmap_integration = '--regmap-integration' in sys.argv[2:] or repeater_integration
id_integration = '--id-read-integration' in sys.argv[2:] or regmap_integration
raw = (root/'drivers/i2c/busses/i2c-exynos5.c').read_text()

def function(name):
    m = re.search(r'^static [^;{]*\b' + name + r'\([^;]*?\)\n\{', raw, re.M)
    assert m, name
    end = m.end()
    depth = 1
    while depth:
        depth += (raw[end] == '{') - (raw[end] == '}')
        end += 1
    return raw[m.start():end]

# Compile the real register definitions and selected, unmodified functions.
defines = raw[raw.index('/* Register Map */'):raw.index('enum i2c_type_exynos')]
variant = raw[raw.index('enum i2c_type_exynos'):raw.index('struct exynos5_i2c')]
functions = ['exynos5_i2c_clr_pend_irq', 'zuma_hsi2c_set_timing',
             'exynos5_hsi2c_clock_setup', 'exynos5_i2c_init', 'exynos5_i2c_reset',
             'exynos5_i2c_irq', 'zuma_hsi2c_reject_xfer', 'zuma_hsi2c_xfer', 'zuma_hsi2c_functionality',
             'zuma_hsi2c_mask', 'zuma_hsi2c_disable_clocks', 'zuma_hsi2c_quiesce',
             'zuma_hsi2c_probe']
algorithm = re.search(r'static const struct i2c_algorithm zuma_hsi2c_adapter_only = \{.*?\n\};', raw, re.S)[0]
quirks = re.search(r'static const struct i2c_adapter_quirks zuma_hsi2c_quirks = \{.*?\n\};', raw, re.S)[0]
prefix = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef int irqreturn_t;
#define __iomem
#define BIT(x) (1U<<(x))
#define GENMASK(h,l) ((~0U << (l)) & (~0U >> (31-(h))))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_HSI2C11_ADAPTER 1
#define CONFIG_SHIBA_HSI2C11_TRANSFERS 0
#define CONFIG_SHIBA_HSI2C11_REGMAP_READ 0
#define CONFIG_PM_SLEEP 0
#define CONFIG_SHIBA_RAM_USB_TCPM 0
#define CONFIG_SHIBA_USB_RECONNECT 0
#define CONFIG_I2C_CHARDEV 0
#define I2C_MAX_FAST_MODE_FREQ 400000
#define I2C_MAX_FAST_MODE_PLUS_FREQ 1000000
#define I2C_MAX_STANDARD_MODE_FREQ 100000
#define I2C_M_RD 1
#define I2C_FUNC_I2C 1
#define I2C_AQ_COMB_WRITE_THEN_READ 15
#define I2C_AQ_NO_ZERO_LEN 96
struct i2c_adapter_quirks { unsigned long flags;int max_num_msgs;unsigned short max_write_len,max_read_len,max_comb_1st_msg_len,max_comb_2nd_msg_len; };
#define IRQ_HANDLED 1
#define THIS_MODULE NULL
#define GFP_KERNEL 0
#define fallthrough __attribute__((fallthrough))
#define min(a,b) ((a)<(b)?(a):(b))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
struct device_node { struct device_node *parent; };
struct device { struct device_node *of_node; struct device *parent; };
struct platform_device { struct device dev; void *data; };
struct resource { unsigned long start, size; };
struct clk { unsigned int index; bool enabled; };
struct i2c_msg { unsigned int flags, len; unsigned char *buf; };
struct i2c_algorithm;
struct i2c_adapter { char name[64]; void *owner; const struct i2c_algorithm *algo; struct device dev; void *algo_data; unsigned int class; int nr,retries; const struct i2c_adapter_quirks *quirks; };
struct i2c_algorithm {
 int (*xfer)(struct i2c_adapter *, struct i2c_msg *, int);
 int (*xfer_atomic)(struct i2c_adapter *, struct i2c_msg *, int);
 u32 (*functionality)(struct i2c_adapter *);
};
struct exynos_hsi2c_variant { unsigned int fifo_depth; int hw; };
struct zuma_hsi2c_xfer;
struct exynos5_i2c {
 struct zuma_hsi2c_xfer *zuma_xfer;
 struct i2c_adapter adap; struct device *dev; const struct exynos_hsi2c_variant *variant;
 struct clk *clk, *pclk; void *regs; unsigned int op_clock, irq, msg_ptr;
 int lock, msg_complete, state, trans_done; struct i2c_msg *msg;
};
static struct device_node parent, child={&parent};
static struct platform_device pdev={{&child,NULL},NULL};
static struct resource resource={0x10cb0000,0xc0};
static struct clk clocks[2]={{0,false},{1,false}};
static const struct i2c_adapter_quirks zuma_hsi2c_quirks;
static struct exynos5_i2c instance;
static u32 mmio[0xc0/4];
static unsigned int reads, writes, clock_calls, irq_calls, reset_seen, actions, entries;
static bool mapped, requested, synchronized, registered;
static int fault;
static bool shiba_hsi2c11_adapter_ready(void){return fault!=30;}
static struct {int type;void (*fn)(void *);void *arg;} resources[8];
static bool of_machine_is_compatible(const char *s){assert(!strcmp(s,"google,ZUMA SHIBA"));return fault!=1;}
static int of_get_child_count(struct device_node *n){assert(n==&child);return fault==2;}
static bool of_device_is_compatible(struct device_node *n,const char *s){assert(n==&parent&&!strcmp(s,"google,zuma-usi"));return fault!=3;}
static struct resource *platform_get_resource(struct platform_device *p,int t,int i){assert(p==&pdev&&t==0&&i==0);return fault==4?NULL:&resource;}
#define IORESOURCE_MEM 0
static unsigned long resource_size(struct resource *r){return r->size;}
static void *devm_kzalloc(struct device *d,size_t size,int flags){assert(d==&pdev.dev&&size==sizeof(instance));(void)flags;return fault==7?NULL:&instance;}
static void spin_lock_init(int *lock){*lock=1;}
static void init_completion(int *c){*c=1;}
static void spin_lock(int *lock){assert(*lock==1);*lock=2;}
static void spin_unlock(int *lock){assert(*lock==2);*lock=1;}
static void complete(int *c){assert(*c==1);*c=2;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v){assert(n==&child&&!strcmp(s,"clock-frequency"));*v=fault==9?100000:400000;return fault==8?-EINVAL:0;}
static struct clk *devm_clk_get(struct device *d,const char *s){assert(d==&pdev.dev);int i=!!strcmp(s,"hsi2c");if(i)assert(!strcmp(s,"hsi2c_pclk"));return fault==10+i?ERR_PTR(-ENOENT):clocks+i;}
static const char *__clk_get_name(struct clk *c){return fault==12+(int)c->index?"wrong":c->index?"shiba-usi11-pclk":"shiba-usi11-ipclk";}
static unsigned long clk_get_rate(struct clk *c){clock_calls++;if(fault==14+(int)c->index||(fault==22&&reset_seen))return 0;return c->index?66624000:399360000;}
static int clk_prepare_enable(struct clk *c){clock_calls++;assert(!c->enabled);if(fault==16+(int)c->index)return -EIO;if(!c->index)assert(clocks[1].enabled);c->enabled=true;return 0;}
static void clk_disable_unprepare(struct clk *c){clock_calls++;assert(c->enabled&&!requested&&!mapped);c->enabled=false;}
static void push(int type,void (*fn)(void *),void *arg){assert(entries<8);resources[entries].type=type;resources[entries].fn=fn;resources[entries++].arg=arg;}
static int devm_add_action_or_reset(struct device *d,void (*fn)(void *),void *arg){assert(d==&pdev.dev);actions++;if(fault==(actions==1?18:25)){fn(arg);return -ENOMEM;}push(1,fn,arg);return 0;}
static void *devm_platform_ioremap_resource(struct platform_device *p,int i){assert(p==&pdev&&i==0&&clocks[0].enabled&&clocks[1].enabled);if(fault==19)return ERR_PTR(-EBUSY);mapped=true;push(2,NULL,NULL);return mmio;}
static u32 readl(void *p){
 assert(mapped&&clocks[0].enabled&&clocks[1].enabled);unsigned long off=(unsigned char *)p-(unsigned char *)mmio;
 assert(off<0xc0&&!(off&3)&&off!=0x34&&off!=0x38);reads++;
 if(fault==20&&reset_seen&&off==0x20)return 0x80;
 if(fault==21&&reset_seen&&off==0x24)return 0x80;
 if(fault==27&&reset_seen&&off==0x44)return 1U<<31;
 if(fault==28&&reset_seen&&off==0x50)return 1U<<17;
 if(fault==29&&reset_seen&&off==0)return 9;
 return mmio[off/4];
}
static void writel(u32 v,void *p){
 assert(mapped&&clocks[0].enabled&&clocks[1].enabled);unsigned long off=(unsigned char *)p-(unsigned char *)mmio;
 assert(off==0||off==8||off==0x20||off==0x24||off==0x40||off==0x48||off==0x60||off==0x64||off==0x68);writes++;
 if(off==0x20)assert(v==0);
 if(off==0&&(v&(1U<<31))){assert(mmio[0x20/4]==0&&!requested);reset_seen++;}
 if(off==0x24)mmio[off/4]&=~v;else mmio[off/4]=v;
}
static int platform_get_irq(struct platform_device *p,int i){assert(p==&pdev&&i==0&&reset_seen);return fault==23?-EINVAL:42;}
static int devm_request_irq(struct device *d,unsigned int irq,irqreturn_t(*fn)(int,void *),unsigned long flags,const char *name,void *arg){
 assert(d==&pdev.dev&&irq==42&&flags==0&&name&&arg==&instance&&fn);irq_calls++;
 assert(instance.variant&&instance.lock==1&&instance.msg_complete==1&&!instance.msg);
 assert(mapped&&clocks[0].enabled&&clocks[1].enabled&&mmio[0x20/4]==0&&mmio[0x24/4]==0&&reset_seen);
 if(fault==24)return -EBUSY;requested=true;push(3,NULL,NULL);return 0;
}
static void synchronize_irq(unsigned int irq){assert(irq==42&&requested&&mapped&&clocks[0].enabled&&clocks[1].enabled&&mmio[0x20/4]==0);synchronized=true;irq_calls++;}
static const char *dev_name(struct device *d){assert(d==&pdev.dev);return "hsi2c";}
static int i2c_add_adapter(struct i2c_adapter *a){assert(a==&instance.adap&&a->class==0&&a->retries==0&&a->quirks==&zuma_hsi2c_quirks&&requested&&!instance.msg&&a->algo&&a->dev.of_node==&child);if(fault==26)return -EIO;registered=true;return 0;}
static void platform_set_drvdata(struct platform_device *p,void *data){assert(p==&pdev);p->data=data;}
static int dev_err_probe(struct device *d,int e,const char *s){assert(d==&pdev.dev&&s);return e;}
static void strscpy(char *d,const char *s,size_t len){assert(strlen(s)<len);strcpy(d,s);}
static void log_message(const char *s,...) __attribute__((format(printf,1,2)));
static void log_message(const char *s,...){(void)s;}
#define dev_info(d,...) log_message(__VA_ARGS__)
#define dev_dbg(d,...) log_message(__VA_ARGS__)
static int exynos5_i2c_set_timing(struct exynos5_i2c *i,bool hs){(void)i;(void)hs;assert(false);return -EINVAL;}
static void cleanup(void){
 while(entries){entries--;int t=resources[entries].type;
  if(t==1)resources[entries].fn(resources[entries].arg);
  else if(t==3){assert(synchronized&&requested&&mapped&&clocks[0].enabled&&clocks[1].enabled);requested=false;}
  else {assert(t==2&&mapped&&!requested);mapped=false;}
 }
 assert(!mapped&&!requested&&!clocks[0].enabled&&!clocks[1].enabled);
}
"""
suffix = r"""
int main(void){
 for(fault=0;fault<=30;fault++){
  memset(&instance,0,sizeof(instance));memset(mmio,0,sizeof(mmio));
  reads=writes=clock_calls=irq_calls=reset_seen=actions=entries=0;
  mapped=requested=synchronized=registered=false;
  resource.start=fault==5?0x10cb0004:0x10cb0000;resource.size=fault==6?0x1000:0xc0;
  mmio[0]=0x48;mmio[0x20/4]=0x80;mmio[0x24/4]=0x80;
  mmio[0x40/4]=0x980110ff;mmio[0x48/4]=0x800000ff;
  mmio[0x60/4]=0xa1b2c3d4;mmio[0x64/4]=0x11223344;mmio[0x68/4]=0x55667788;
  int ret=zuma_hsi2c_probe(&pdev);
  if(fault==0){
   assert(ret==0&&registered&&pdev.data==&instance);
   assert(mmio[0]==8&&mmio[0x48/4]==0xff);
   assert(mmio[0x60/4]==0xa1f0c3d4&&mmio[0x64/4]==0x112233e0&&mmio[0x68/4]==0x553e7788);
   unsigned int r=reads,w=writes,c=clock_calls,q=irq_calls;
   assert(instance.adap.algo->xfer(NULL,NULL,-1)==-EOPNOTSUPP);
   assert(instance.adap.algo->xfer_atomic(NULL,NULL,-1)==-EOPNOTSUPP);
   assert(instance.adap.algo->functionality(NULL)==0);
   assert(reads==r&&writes==w&&clock_calls==c&&irq_calls==q);
   mmio[0x24/4]=0xfff;assert(exynos5_i2c_irq(42,&instance)==IRQ_HANDLED);
   assert(!mmio[0x24/4]&&!mmio[0x20/4]&&instance.lock==1&&instance.msg_complete==1);
  }else assert(ret<0&&!registered);
  if(fault==22)assert(mmio[0]==0x48); /* reset error must not run init */
  cleanup();
 }
 puts("31 actual-C adapter/reset/IRQ/cleanup cases passed; callbacks perform no IO");
}
"""
if id_integration:
    prefix = prefix.replace('#define CONFIG_SHIBA_HSI2C11_ADAPTER 1',
                            '#define CONFIG_SHIBA_HSI2C11_ADAPTER 1\n#define CONFIG_SHIBA_HSI2C11_ID_READ 1')
    prefix = prefix.replace('static struct exynos5_i2c instance;', '''static struct exynos5_i2c instance;
struct zuma_hsi2c_xfer { struct exynos5_i2c *i2c; int complete; };
struct shiba_hsi2c_id { struct zuma_hsi2c_xfer *xfer; };
static struct zuma_hsi2c_xfer engine;
static unsigned int id_calls;
static irqreturn_t zuma_hsi2c_xfer_irq(int irq,void *data);
static int shiba_hsi2c_read_identity(struct shiba_hsi2c_id *id);''')
    old_allocator = 'assert(d==&pdev.dev&&size==sizeof(instance));(void)flags;return fault==7?NULL:&instance;'
    new_allocator = '''assert(d==&pdev.dev);(void)flags;
 if(size==sizeof(engine))return fault==31?NULL:&engine;
 assert(size==sizeof(instance));return fault==7?NULL:&instance;'''
    assert old_allocator in prefix
    prefix = prefix.replace(old_allocator, new_allocator)
    prefix = prefix.replace('name&&arg==&instance&&fn',
                            'name&&arg==&engine&&fn==zuma_hsi2c_xfer_irq')
    prefix += '''
static irqreturn_t zuma_hsi2c_xfer_irq(int irq,void *data){(void)irq;(void)data;assert(false);return IRQ_HANDLED;}
static int shiba_hsi2c_read_identity(struct shiba_hsi2c_id *id){
 assert(id->xfer==&engine&&id->xfer->i2c==&instance&&id->xfer->complete==1);
 assert(requested&&mapped&&actions==2&&!registered&&clocks[0].enabled&&clocks[1].enabled);
 id_calls++;return fault==32?-EIO:0;
}
'''
    suffix = suffix.replace('fault<=30', 'fault<=32')
    suffix = suffix.replace('memset(&instance,0,sizeof(instance));',
                            'memset(&engine,0,sizeof(engine));id_calls=0;memset(&instance,0,sizeof(instance));')
    suffix = suffix.replace('cleanup();', '''if(registered||fault==32)assert(id_calls==1);
  if(fault==31)assert(id_calls==0&&!requested&&!registered);
  cleanup();''')
    suffix = suffix.replace('31 actual-C adapter/reset/IRQ/cleanup cases',
                            '33 actual-C ID-enabled probe/reset/IRQ/cleanup cases (diagnostic boundary mocked)')

if regmap_integration:
    prefix = prefix.replace('#define CONFIG_SHIBA_HSI2C11_REGMAP_READ 0',
                            '#define CONFIG_SHIBA_HSI2C11_REGMAP_READ 1')
    prefix = prefix.replace('actions==2&&!registered', 'actions==2&&registered')
    prefix += '''
void i2c_del_adapter(struct i2c_adapter *a){assert(a==&instance.adap&&registered&&requested&&mapped);registered=false;}
'''
    suffix = suffix.replace('33 actual-C ID-enabled probe/reset/IRQ/cleanup cases',
                            '33 actual-C regmap-enabled probe/reset/IRQ/cleanup cases')

if repeater_integration:
    prefix = prefix.replace('#define CONFIG_SHIBA_HSI2C11_ID_READ 1',
                            '#define CONFIG_SHIBA_HSI2C11_ID_READ 0\n#define CONFIG_SHIBA_HSI2C11_REPEATER_READ 1')
    prefix = prefix.replace('#define CONFIG_SHIBA_HSI2C11_REGMAP_READ 1',
                            '#define CONFIG_SHIBA_HSI2C11_REGMAP_READ 0')
    prefix = prefix.replace('#define CONFIG_SHIBA_HSI2C11_TRANSFERS 0',
                            '#define CONFIG_SHIBA_HSI2C11_TRANSFERS 1')
    prefix = prefix.replace('struct shiba_hsi2c_id', 'struct shiba_hsi2c_repeater')
    prefix = prefix.replace('shiba_hsi2c_read_identity', 'shiba_hsi2c_read_repeater')
    prefix += '''
static int zuma_hsi2c_transfer(struct zuma_hsi2c_xfer *x,struct i2c_msg *m,int n){
 (void)x;(void)m;(void)n;assert(false);return -EIO;
}
'''
    # Normal callback and transport are tested in hsi2c11-i2c-core.py. This
    # fixture checks probe/diagnostic ordering and teardown, mocking the helper.
    start = suffix.index('   unsigned int r=reads,w=writes,c=clock_calls,q=irq_calls;')
    end = suffix.index('   mmio[0x24/4]=0xfff;', start)
    suffix = suffix[:start] + suffix[end:]
    suffix = suffix.replace('33 actual-C regmap-enabled probe/reset/IRQ/cleanup cases',
                            '33 actual-C repeater-enabled probe/reset/IRQ/cleanup cases')
    suffix = suffix.replace('passed; callbacks perform no IO',
                            'passed; diagnostic boundary mocked')

body = prefix + '\n' + defines + '\n' + variant + '\nstatic const struct exynos_hsi2c_variant zuma_hsi2c_data={64,I2C_TYPE_ZUMA};\n'
for name in functions:
    if name == 'zuma_hsi2c_mask':
        body += '\n' + quirks + '\n' + algorithm + '\n'
    body += '\n' + function(name) + '\n'
body += suffix
with tempfile.TemporaryDirectory(prefix='shiba-adapter-test-') as tmp:
    c = Path(tmp)/'test.c'
    c.write_text(body)
    exe = Path(tmp)/'test'
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                    '-Wno-sign-compare','-Wno-misleading-indentation',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print('i2c-exynos5.c sha256:',hashlib.sha256(raw.encode()).hexdigest())

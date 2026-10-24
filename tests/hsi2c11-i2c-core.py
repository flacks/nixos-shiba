"""Actual Zuma callback + I2C core/regmap transport against the IRQ fixture.

The generic regmap core and real wire timing are outside this host-test boundary.
"""
import ast
from pathlib import Path
import re
import subprocess
import sys
import tempfile

disabled = '--disabled' in sys.argv[2:]
root = Path(sys.argv[1]).resolve()
driver = (root / 'drivers/i2c/busses/i2c-exynos5.c').read_text()
engine = root / 'drivers/i2c/busses/i2c-exynos5-zuma-xfer.h'
fixture = ast.parse(Path(__file__).with_name('hsi2c11-transfer.py').read_text())
parts = {n.targets[0].id: ast.literal_eval(n.value) for n in fixture.body
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
         and n.targets[0].id in ('prefix', 'suffix')}
registers = driver[driver.index('/* Register Map */'):driver.index('enum i2c_type_exynos')]

def function(source, name):
    match = re.search(r'^(?:static )?(?:inline )?[^\n;]*\b' + re.escape(name) + r'\([^;]*?\)\n\{', source, re.M)
    assert match, 'missing actual function ' + name
    start = source.index('{', match.start())
    depth = 1
    end = start + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end] + '\n'

boundary = ''
for name in ('zuma_hsi2c_reject_xfer', 'zuma_hsi2c_xfer', 'zuma_hsi2c_functionality'):
    if re.search(r'^static .*\b' + name + r'\(', driver, re.M):
        boundary += function(driver, name)
for kind, name in [('i2c_adapter_quirks', 'zuma_hsi2c_quirks'),
                   ('i2c_algorithm', 'zuma_hsi2c_adapter_only')]:
    match = re.search(r'static const struct ' + kind + ' ' + name + r' = \{.*?^};', driver, re.S | re.M)
    if match:
        boundary += match.group() + '\n'
if 'static const struct i2c_adapter_quirks zuma_hsi2c_quirks' not in boundary:
    boundary += 'static const struct i2c_adapter_quirks zuma_hsi2c_quirks = {0};\n'
prefix = parts['prefix'].replace('struct exynos5_i2c {',
    'struct zuma_hsi2c_xfer;\nstruct exynos5_i2c { struct zuma_hsi2c_xfer *zuma_xfer;')
prefix = prefix.replace('bus={mmio,87,0}', 'bus={.regs=mmio,.irq=87}')
model = r'''
#define CONFIG_SHIBA_HSI2C11_TRANSFERS 1
#define IS_ENABLED(x) (x)
#define I2C_FUNC_I2C 1
struct i2c_adapter;
struct i2c_algorithm {
 union { int (*xfer)(struct i2c_adapter *,struct i2c_msg *,int); int (*master_xfer)(struct i2c_adapter *,struct i2c_msg *,int); };
 union { int (*xfer_atomic)(struct i2c_adapter *,struct i2c_msg *,int); int (*master_xfer_atomic)(struct i2c_adapter *,struct i2c_msg *,int); };
 u32 (*functionality)(struct i2c_adapter *);
};
struct i2c_adapter_quirks { unsigned long flags;int max_num_msgs;u16 max_write_len,max_read_len,max_comb_1st_msg_len,max_comb_2nd_msg_len; };
#define I2C_AQ_COMB BIT(0)
#define I2C_AQ_COMB_WRITE_FIRST BIT(1)
#define I2C_AQ_COMB_READ_SECOND BIT(2)
#define I2C_AQ_COMB_SAME_ADDR BIT(3)
#define I2C_AQ_NO_ZERO_LEN_READ BIT(5)
#define I2C_AQ_NO_ZERO_LEN_WRITE BIT(6)
#define I2C_AQ_COMB_WRITE_THEN_READ (I2C_AQ_COMB | I2C_AQ_COMB_WRITE_FIRST | I2C_AQ_COMB_READ_SECOND | I2C_AQ_COMB_SAME_ADDR)
#define I2C_AQ_NO_ZERO_LEN (I2C_AQ_NO_ZERO_LEN_READ | I2C_AQ_NO_ZERO_LEN_WRITE)
struct device { void *driver_data; };
struct i2c_adapter { struct device dev; void *algo_data;const struct i2c_algorithm *algo;const struct i2c_adapter_quirks *quirks;int retries;unsigned long timeout; };
static inline void *dev_get_drvdata(const struct device *d){return d->driver_data;}
'''
model += function((root / 'include/linux/i2c.h').read_text(), 'i2c_get_adapdata')
core = (root / 'drivers/i2c/i2c-core-base.c').read_text()
transport = (root / 'drivers/base/regmap/regmap-i2c.c').read_text()
model += r'''
#define I2C_M_TEN 0x10
#define I2C_M_NOSTART 0x4000
#define I2C_FUNC_NOSTART 0x10
#define I2C_LOCK_SEGMENT 2
#define ENOTSUPP 524
#define WARN_ON(x) (x)
#define static_branch_unlikely(p) false
#define dev_dbg(...) ((void)0)
#define trace_i2c_read(...) ((void)0)
#define trace_i2c_write(...) ((void)0)
#define trace_i2c_reply(...) ((void)0)
#define trace_i2c_result(...) ((void)0)
#define time_after(a,b) ((long)((a)-(b))>0)
static bool atomic_mode,locked;
static int suspended;
static inline int __i2c_check_suspended(struct i2c_adapter *a){(void)a;return suspended;}
static inline bool i2c_in_atomic_xfer_mode(void){return atomic_mode;}
static inline bool i2c_quirk_exceeded(u16 n,u16 limit){return limit&&n>limit;}
static inline int i2c_quirk_error(struct i2c_adapter *a,struct i2c_msg *m,char *e){(void)a;(void)m;(void)e;return -EOPNOTSUPP;}
static inline int __i2c_lock_bus_helper(struct i2c_adapter *a){(void)a;assert(!locked);locked=true;return 0;}
static inline void i2c_unlock_bus(struct i2c_adapter *a,int f){(void)a;assert(locked&&f==I2C_LOCK_SEGMENT);locked=false;}
struct i2c_client { struct device dev;struct i2c_adapter *adapter;u16 addr,flags; };
static inline struct i2c_client *to_i2c_client(struct device *d){return (void *)d;}
static inline bool i2c_check_functionality(struct i2c_adapter *a,u32 f){return (a->algo->functionality(a)&f)==f;}
'''
core_code = ''.join(function(core, name) for name in (
    'i2c_check_for_quirks', '__i2c_transfer', 'i2c_transfer', 'i2c_transfer_buffer_flags'))
core_code += r'''
static inline int i2c_master_send(const struct i2c_client *c,const char *b,int n){return i2c_transfer_buffer_flags(c,(char *)b,n,0);}
'''
core_code += ''.join(function(transport, name) for name in (
    'regmap_i2c_write', 'regmap_i2c_gather_write', 'regmap_i2c_read'))
helpers = parts['suffix'].split('int main(void)')[0]
helpers = helpers.replace('BIT(7)|BIT(9);zuma_hsi2c_xfer_irq',
                          'BIT(7)|(stream_status?stream_status:BIT(9));zuma_hsi2c_xfer_irq')
main = r'''
static int short_result,short_calls;
static int short_xfer(struct i2c_adapter *a,struct i2c_msg *m,int n){(void)a;(void)m;(void)n;short_calls++;return short_result;}

int main(void){
 struct zuma_hsi2c_xfer x;
 struct i2c_adapter adap={.algo_data=&bus,.algo=&zuma_hsi2c_adapter_only,.quirks=&zuma_hsi2c_quirks,.timeout=100};
 u8 reg=4,rx[2]={0};struct i2c_msg msgs[2]={{0x25,0,1,&reg},{0x25,I2C_M_RD,2,rx}};
 assert(adap.algo_data==&bus&&i2c_get_adapdata(&adap)==NULL);
 setup(&x,msgs,2);bus.zuma_xfer=&x;
 int ret=adap.algo->xfer(&adap,msgs,2);
 if(ret!=2)fprintf(stderr,"normal I2C callback returned %d; expected 2 completed messages\n",ret);
 assert(ret==2 && starts==2 && rx_count==2);retired(&x);
 assert(adap.algo->functionality(&adap)==I2C_FUNC_I2C);
 unsigned int before=io_calls;
 assert(adap.algo->xfer_atomic(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);
 puts("normal callback returns message count; atomic callback rejects without I/O");
 assert(adap.quirks->max_num_msgs==2&&adap.quirks->max_write_len==32&&adap.quirks->max_read_len==64);
 assert(adap.quirks->max_comb_1st_msg_len==32&&adap.quirks->max_comb_2nd_msg_len==64);
 assert(adap.quirks->flags==(I2C_AQ_COMB_WRITE_THEN_READ|I2C_AQ_NO_ZERO_LEN));
 setup(&x,msgs,2);assert(i2c_transfer(&adap,msgs,2)==2&&!locked);retired(&x);
 struct i2c_client client={.adapter=&adap,.addr=0x25};
 setup(&x,msgs,2);assert(regmap_i2c_read(&client.dev,&reg,1,rx,2)==0&&starts==2);retired(&x);
 /* Repeater diagnostic shape: fixed pointer b0 at 3e, exactly one RX byte. */
 u8 repeater_reg=0xb0,repeater_rx=0;
 struct i2c_msg repeater_msgs[2]={{0x3e,0,1,&repeater_reg},{0x3e,I2C_M_RD,1,&repeater_rx}};
 struct i2c_client repeater={.adapter=&adap,.addr=0x3e};
 setup(&x,repeater_msgs,2);
 assert(regmap_i2c_read(&repeater.dev,&repeater_reg,1,&repeater_rx,1)==0&&starts==2&&rx_count==1);
 retired(&x);
 puts("repeater b0/RX1 traverses actual regmap-I2C, I2C core and normal callback");
 unsigned int invalid=0;
 for(unsigned int i=0;i<2;i++){
  struct i2c_msg saved=msgs[i];
  msgs[i].len=0;before=io_calls;assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);msgs[i]=saved;invalid++;
  msgs[i].len=i?65:33;assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);msgs[i]=saved;invalid++;
  for(unsigned int bit=1;bit<16;bit++){
   msgs[i].flags|=BIT(bit);assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);msgs[i]=saved;invalid++;
  }
 }
 msgs[1].addr=0x26;before=io_calls;assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);msgs[1].addr=0x25;invalid++;
 msgs[0].flags=I2C_M_RD;assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);msgs[0].flags=0;invalid++;
 msgs[1].flags=0;assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);msgs[1].flags=I2C_M_RD;invalid++;
 assert(i2c_transfer(&adap,msgs,3)==-EOPNOTSUPP&&io_calls==before);invalid++;
 atomic_mode=true;assert(i2c_transfer(&adap,msgs,2)==-EOPNOTSUPP&&io_calls==before);atomic_mode=false;
 suspended=-ESHUTDOWN;assert(i2c_transfer(&adap,msgs,2)==-ESHUTDOWN&&io_calls==before);suspended=0;
 bus.zuma_xfer=NULL;assert(i2c_transfer(&adap,msgs,2)==-ENODEV&&io_calls==before);bus.zuma_xfer=&x;
 for(unsigned int arbitration=0;arbitration<2;arbitration++){
  setup(&x,msgs,2);fault=NACK;stream_status=arbitration?BIT(8):0;
  assert(regmap_i2c_read(&client.dev,&reg,1,rx,2)==(arbitration?-EAGAIN:-ENXIO));
  assert(starts==1&&resets==1&&!locked);retired(&x);
 }
 u8 tx[33];for(unsigned int i=0;i<sizeof(tx);i++)tx[i]=i;
 struct i2c_msg write={0x25,0,32,tx};setup(&x,&write,1);
 assert(regmap_i2c_write(&client.dev,tx,32)==0&&tx_count==32);retired(&x);
 before=io_calls;assert(regmap_i2c_write(&client.dev,tx,33)==-EOPNOTSUPP&&io_calls==before);
 assert(regmap_i2c_gather_write(&client.dev,tx,1,tx+1,31)==-ENOTSUPP&&io_calls==before);
 struct i2c_algorithm short_algo={.xfer=short_xfer,.functionality=zuma_hsi2c_functionality};adap.algo=&short_algo;
 for(short_result=0;short_result<2;short_result++)assert(regmap_i2c_read(&client.dev,&reg,1,rx,2)==-EIO);
 short_result=0;assert(regmap_i2c_write(&client.dev,tx,32)==-EIO);
 short_result=-ETIMEDOUT;assert(regmap_i2c_write(&client.dev,tx,32)==-ETIMEDOUT);
 assert(short_calls==4&&io_calls==before&&!locked);
 printf("actual I2C core/regmap I2C transport: %u invalid vectors, quirks, no retry, errno/short counts and linear TX32 passed\n",invalid);
}
'''
if disabled:
    model = model.replace('#define CONFIG_SHIBA_HSI2C11_TRANSFERS 1', '#define CONFIG_SHIBA_HSI2C11_TRANSFERS 0')
    main = r'''
int main(void){
 struct i2c_adapter adap={.algo=&zuma_hsi2c_adapter_only,.quirks=&zuma_hsi2c_quirks};
 unsigned int before=io_calls;
 assert(adap.algo->xfer(&adap,NULL,-1)==-EOPNOTSUPP);
 assert(adap.algo->xfer_atomic(&adap,NULL,-1)==-EOPNOTSUPP);
 assert(adap.algo->functionality(&adap)==0&&io_calls==before);
 puts("disabled transfer gate rejects normal/atomic calls with zero MMIO");
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-i2c-core-') as directory:
    tmp = Path(directory)
    (tmp / 'linux').mkdir()
    for name in ('cpumask.h', 'irq.h', 'jiffies.h'):
        (tmp / 'linux' / name).write_text('')
    code = prefix + registers + '\n#include "' + str(engine) + '"\n' + model + boundary + core_code + helpers + main
    (tmp / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-pointer-sign', '-Wno-sign-compare', '-I', str(tmp),
                    str(tmp / 'test.c'), '-o', str(tmp / 'test')], check=True)
    subprocess.run([str(tmp / 'test')], check=True, timeout=5)

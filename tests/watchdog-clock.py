"""Exercise the real partial CMU callbacks/lookup; no clock writes are allowed.

Synthetic register states test the downstream integer clock model. They are not
claims about the current phone's CMU_MISC state or measured clock rates.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
folder = kernel / 'drivers/clk/samsung'
source = (folder / 'clk-shiba-peric1.c').read_text()
assert 'struct shiba_wdt_clock_state' in source, 'watchdog clock callbacks are missing'
source = source[:source.index('static const char * const shiba_stock_clock_names[]')]
strip = lambda text: '\n'.join(line for line in text.splitlines() if not line.startswith('#include'))
headers = '\n'.join(strip((folder / name).read_text()) for name in
                    ['clk-shiba-peric1-state.h', 'clk-shiba-wdt-state.h'])
prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include <stddef.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define div_u64(n,d) ((n)/(d))
#define __iomem
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define IS_ENABLED(x) (x)
#ifndef CONFIG_SHIBA_WDT_CORE_HANDOFF
#define CONFIG_SHIBA_WDT_CORE_HANDOFF 1
#endif
#ifndef CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS
#define CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS 0
#endif
struct clk_hw { int unused; };
struct clk_ops {
 int (*prepare)(struct clk_hw *);
 int (*enable)(struct clk_hw *);
 int (*is_enabled)(struct clk_hw *);
 unsigned long (*recalc_rate)(struct clk_hw *,unsigned long);
 void (*disable)(struct clk_hw *);
 void (*unprepare)(struct clk_hw *);
 int (*set_rate)(struct clk_hw *,unsigned long,unsigned long);
};
struct of_phandle_args { int args_count; u32 args[4]; };
static u32 registers[3][0x2000];
static unsigned int expected[3][0x2000], reads[3][0x2000], read_count;
static unsigned int perturb;
static u32 readl(void *ptr) {
 for (unsigned int b=0;b<3;b++) {
  uintptr_t offset=(uintptr_t)ptr-(uintptr_t)registers[b];
  if(offset<0x8000 && !(offset&3)) {
   assert(expected[b][offset/4]);
   reads[b][offset/4]++; read_count++;
   return registers[b][offset/4] ^ (read_count==16+perturb && perturb ? 1:0);
  }
 }
 assert(!"MMIO outside the three modeled regions"); return 0;
}
'''
suffix = r'''
static void reset(unsigned int change) { memset(reads,0,sizeof(reads));read_count=0;perturb=change; }
static void checked(void) {
 assert(read_count==32);
 for(unsigned int b=0;b<3;b++)for(unsigned int r=0;r<0x2000;r++)assert(reads[b][r]==2*expected[b][r]);
}
int main(void) {
 struct shiba_peric1 cmu={.top=registers[0],.peric1=registers[1],.misc=registers[2],.oscillator=24576000};
 unsigned int offsets[]={0x14c,0x160,0x1cc,0x1e0,0x20c,0x220,0x24c,0x260,0x10d0,0x18c4,0x20f4};
 for(unsigned int i=0;i<ARRAY_SIZE(offsets);i++)expected[0][offsets[i]/4]=1;
 unsigned int misc[]={0x600,0x604,0x1808,0x2164,0x3110};
 for(unsigned int i=0;i<ARRAY_SIZE(misc);i++)expected[2][misc[i]/4]=1;
 registers[2][0x2164/4]=BIT(21); registers[2][0x3110/4]=2;
 registers[2][0x1808/4]=3;
 for(unsigned int i=0;i<2;i++){cmu.wdt_clocks[i].cmu=&cmu;cmu.wdt_clocks[i].path=i;}
 assert(!shiba_wdt_clock_ops.disable && !shiba_wdt_clock_ops.unprepare && !shiba_wdt_clock_ops.set_rate);
 struct of_phandle_args args={.args_count=1,.args={1}};
 if(CONFIG_SHIBA_WDT_CORE_HANDOFF) {
  assert(shiba_clock_get(&args,&cmu)==&cmu.wdt_clocks[SHIBA_WDT_SOURCE].hw);
  args.args[0]=1253;assert(shiba_clock_get(&args,&cmu)==&cmu.wdt_clocks[SHIBA_WDT_BUS].hw);
 } else {
  assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-ENOENT));
  args.args[0]=1253;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-ENOENT));
 }
 args.args[0]=1254;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-ENOENT));
 args.args[0]=0x585;assert(shiba_clock_get(&args,&cmu)==(CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS?&cmu.clocks[0].hw:ERR_PTR(-ENOENT)));
 args.args[0]=0x57c;assert(shiba_clock_get(&args,&cmu)==(CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS?&cmu.clocks[1].hw:ERR_PTR(-ENOENT)));
 args.args[0]=0;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-ENOENT));
 args.args_count=0;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-EINVAL));
 args.args_count=2;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-EINVAL));
 unsigned long rates[]={24576000,6144000};
 struct shiba_wdt_clock_state captured;
 unsigned long captured_rate;
 reset(0);assert(shiba_wdt_inherited_rate(&cmu.wdt_clocks[SHIBA_WDT_BUS],&captured_rate,&captured)==0);checked();
 assert(captured_rate==6144000&&captured.gate==BIT(21)&&captured.qch==2&&captured.div==3);
 reset(12);assert(shiba_wdt_inherited_rate(&cmu.wdt_clocks[SHIBA_WDT_BUS],&captured_rate,&captured)==-EAGAIN);checked();
 assert(captured.user[0]==1); /* final sample is retained even when incoherent */
 registers[2][0x2164/4]=0;
 reset(0);assert(shiba_wdt_inherited_rate(&cmu.wdt_clocks[SHIBA_WDT_BUS],&captured_rate,&captured)==-EOPNOTSUPP);checked();
 assert(captured.gate==0);registers[2][0x2164/4]=BIT(21);
 for(unsigned int path=0;path<2;path++) {
  struct clk_hw *hw=&cmu.wdt_clocks[path].hw;
  reset(0);assert(shiba_wdt_clock_ops.prepare(hw)==0);checked();
  reset(0);assert(shiba_wdt_clock_ops.enable(hw)==0);checked();
  reset(0);assert(shiba_wdt_clock_ops.is_enabled(hw)==1);checked();
  reset(0);assert(shiba_wdt_clock_ops.recalc_rate(hw,0)==rates[path]);checked();
  for(unsigned int i=1;i<=16;i++) {
   reset(i);assert(shiba_wdt_clock_ops.prepare(hw)==-EAGAIN);checked();
   reset(i);assert(shiba_wdt_clock_ops.recalc_rate(hw,0)==0);checked();
  }
 }
 struct shiba_wdt_clock_state s={.gate=BIT(21),.qch=2,.div=3};
 unsigned long rate=123;
 assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_SOURCE,24576000,&rate)==0 && rate==24576000);
 assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==0 && rate==6144000);
 assert(shiba_wdt_clock_rate(&s,2,24576000,&rate)==-EINVAL);
 assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_SOURCE,24000000,&rate)==-EINVAL);
 s.gate=0;assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EOPNOTSUPP);s.gate=BIT(21);
 for(unsigned int bit=20;bit<=28;bit+=8){s.gate|=BIT(bit);assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EOPNOTSUPP);s.gate=BIT(21);}
 s.qch=1;assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EOPNOTSUPP);s.qch=2;
 s.user[0]=BIT(16);assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EAGAIN);
 s.user[0]=0;s.div|=BIT(16);assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EAGAIN);s.div=3;
 /* Each selected integer PLL is decoded, not replaced with a guessed bus rate. */
 s.user[0]=BIT(4);s.top_gate=BIT(21);
 unsigned int factors[]={4,2,2,1};
 for(unsigned int p=0;p<4;p++) {
  s.top_mux=p;s.pll[p][0]=BIT(31)|BIT(29)|(325<<16)|(3<<8)|1;
  assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==0);
  assert(rate==(24576000ULL*325/3/2/factors[p]/4));
  for(unsigned int div=1;div<16;div++) {
   s.top_div=div;
   assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==0);
   assert(rate==(24576000ULL*325/3/2/factors[p]/(div+1)/4));
  }
  s.top_div=BIT(16);
  assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EAGAIN);
  s.top_div=0;
  s.pll[p][1]=1;assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EOPNOTSUPP);s.pll[p][1]=0;
  s.pll[p][0]&=~BIT(29);assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EOPNOTSUPP);
 }
 /* Reproduce the reviewed defect through the actual MMIO/CCF callback. */
 registers[0][0x14c/4]=BIT(31)|BIT(29)|(325<<16)|(3<<8)|1;
 registers[0][0x20f4/4]=BIT(21);registers[0][0x18c4/4]=1;
 registers[2][0x600/4]=BIT(4);
 reset(0);assert(shiba_wdt_clock_ops.recalc_rate(&cmu.wdt_clocks[SHIBA_WDT_BUS].hw,0)==41600000);checked();
 registers[0][0x18c4/4]|=BIT(16);
 reset(0);assert(shiba_wdt_clock_ops.prepare(&cmu.wdt_clocks[SHIBA_WDT_BUS].hw)==-EAGAIN);checked();
 s.top_gate=0;assert(shiba_wdt_clock_rate(&s,SHIBA_WDT_BUS,24576000,&rate)==-EOPNOTSUPP);
 puts("watchdog CMU actual callbacks/namespace and integer clock model passed; 16-register read allowlist, no writes");
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-watchdog-clock-') as directory:
    c = Path(directory) / 'test.c'; exe = Path(directory) / 'test'
    c.write_text(prefix + '\n' + headers + '\n' + strip(source) + '\n' + suffix)
    for core, peric in [(1, 0), (0, 1), (1, 1)]:
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-unused-const-variable',
                        '-fsanitize=undefined', '-fno-sanitize-recover=all',
                        f'-DCONFIG_SHIBA_WDT_CORE_HANDOFF={core}',
                        f'-DCONFIG_SHIBA_PERIC1_INHERITED_CLOCKS={peric}',
                        str(c), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)

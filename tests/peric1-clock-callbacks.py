"""Exercise the actual CCF callbacks and MMIO allowlist, without platform mocks.
Resource lifetime and DT probe gates are covered by native compilation/review.
"""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

source_path=Path(sys.argv[1])
text=source_path.read_text()
assert text.count("static int shiba_consumer_gate(")==1
text=text[:text.index("static const char * const shiba_stock_clock_names[]")]
text="\n".join(line for line in text.splitlines() if not line.startswith("#include"))
header="\n".join(line for line in source_path.with_name("clk-shiba-peric1-state.h").read_text().splitlines() if not line.startswith("#include"))
header += "\n" + "\n".join(line for line in source_path.with_name("clk-shiba-wdt-state.h").read_text().splitlines() if not line.startswith("#include"))
fixture=json.loads((Path(__file__).parent/"fixtures/peric1-inherited-state.json").read_text())
prefix=r"""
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
#define CONFIG_SHIBA_WDT_CORE_HANDOFF 0
#define CONFIG_SHIBA_PERIC1_INHERITED_CLOCKS 1
#define IS_ENABLED(x) (x)
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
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
static u32 registers[2][0x2000],expected[2][0x2000],reads[2][0x2000];
static unsigned int read_count;
static int perturb;
static u32 readl(void *ptr) {
 uintptr_t address=(uintptr_t)ptr;
 unsigned int block=address>=(uintptr_t)registers[1];
 uintptr_t offset=address-(uintptr_t)registers[block];
 assert(offset<0x8000 && !(offset&3) && expected[block][offset/4]);
 reads[block][offset/4]++;read_count++;
 u32 value=registers[block][offset/4];
 if(perturb>0 && read_count==23+(unsigned int)perturb)value^=1;
 return value;
}
"""
suffix=r"""
static void reset_reads(int change) {memset(reads,0,sizeof(reads));read_count=0;perturb=change;}
static void verify_reads(void) {
 assert(read_count==46);
 for(unsigned int b=0;b<2;b++)for(unsigned int r=0;r<0x2000;r++)assert(reads[b][r]==expected[b][r]*2);
}
int main(void) {
SEED
 (void)shiba_wdt_clock_ops;
 struct shiba_peric1 cmu={.top=registers[0],.peric1=registers[1],.oscillator=24576000};
 for(unsigned int i=0;i<2;i++){cmu.clocks[i].cmu=&cmu;cmu.clocks[i].path=i;}
 assert(!shiba_clock_ops.disable && !shiba_clock_ops.unprepare && !shiba_clock_ops.set_rate);
 struct of_phandle_args args={.args_count=1,.args={0x585}};
 assert(shiba_clock_get(&args,&cmu)==&cmu.clocks[0].hw);
 args.args[0]=0x57c;assert(shiba_clock_get(&args,&cmu)==&cmu.clocks[1].hw);
 /* USI2_HSI0 (SPI20) shares the same inherited sources. */
 args.args[0]=0x238;assert(shiba_clock_get(&args,&cmu)==&cmu.clocks[0].hw);
 args.args[0]=0x233;assert(shiba_clock_get(&args,&cmu)==&cmu.clocks[1].hw);
 args.args[0]=0x584;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-ENOENT));
 args.args_count=2;assert(shiba_clock_get(&args,&cmu)==ERR_PTR(-EINVAL));
 unsigned long expected_rates[]={399360000,66624000};
 for(unsigned int path=0;path<2;path++){
  struct clk_hw *hw=&cmu.clocks[path].hw;
  reset_reads(0);assert(shiba_clock_ops.recalc_rate(hw,0)==expected_rates[path]);verify_reads();
  reset_reads(0);assert(shiba_clock_ops.prepare(hw)==0);verify_reads();
  reset_reads(0);assert(shiba_clock_ops.enable(hw)==0);verify_reads();
  reset_reads(0);assert(shiba_clock_ops.is_enabled(hw)==1);verify_reads();
  for(unsigned int change=1;change<=23;change++){
   reset_reads(change);assert(shiba_clock_ops.recalc_rate(hw,0)==0);verify_reads();
   reset_reads(change);assert(shiba_clock_ops.enable(hw)==-EAGAIN);verify_reads();
  }
 }
 registers[1][0x3040/4]=0;reset_reads(0);
 assert(shiba_clock_ops.prepare(&cmu.clocks[0].hw)==-EOPNOTSUPP);verify_reads();
 puts("105 callback/MMIO cases passed; only23 allowlisted registers, twice per callback");
}
"""
seed=[]
for record in fixture['registers']:
    block=0 if record['block']=='CMU_TOP' else 1
    seed.append(f"registers[{block}][{record['offset']}/4]={record['probe08_value']}U;expected[{block}][{record['offset']}/4]=1;")
suffix=suffix.replace('SEED','\n'.join(seed))
with tempfile.TemporaryDirectory(prefix='shiba-callback-') as directory:
    c=Path(directory)/'test.c';exe=Path(directory)/'test'
    c.write_text(prefix+'\n'+header+'\n'+text+'\n'+suffix)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

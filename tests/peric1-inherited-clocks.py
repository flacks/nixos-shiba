"""Check the real read-only clock decoder against captured and adverse states."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

header = Path(sys.argv[1])
if not header.is_file():
    raise SystemExit("Missing clock decoder (initial RED)")
source = "\n".join(s for s in header.read_text().splitlines() if not s.startswith("#include"))
prefix = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define div_u64(n,d) ((n)/(d))
"""
suffix = r"""
static struct shiba_peric1_state captured = {
 .pll = {{0xa15b0400,0},{0xa0820400,0},{0xa06c0400,0},{0x81e80500,0}},
 .mux = {1,0}, .div = {0,7}, .gate = {0x200000,0x200000},
 .user = {{0x10,0},{0x10,0}}, .usi_div=0,
 .usi_gate = {0x200000,0x200000,0x200000}, .qch=2,
};
static unsigned int cases;
static void check(struct shiba_peric1_state s, unsigned int path,
                  unsigned long osc, unsigned long expected, bool success) {
 unsigned long result=123;
 int ret=shiba_peric1_rate(&s,path,osc,&result);
 assert((ret==0)==success);
 if(success) assert(result==expected);
 cases++;
}
int main(void) {
 struct shiba_peric1_state s;
 check(captured,0,24576000,399360000,true);
 check(captured,1,24576000,66624000,true);
 check(captured,2,24576000,0,false);
 check(captured,0,0,0,false);
 check(captured,0,26000000,0,false);
 s=captured;s.usi_div=3;check(s,0,24576000,99840000,true);
 s=captured;s.div[0]=15;check(s,0,24576000,24960000,true);
 s=captured;s.user[0][0]=0;check(s,0,24576000,24576000,true);
 s=captured;s.user[1][0]=0;check(s,1,24576000,24576000,true);
 s=captured;s.user[0][0]=0;s.usi_div=3;check(s,0,24576000,6144000,true);
 for(unsigned int bit=0;bit<3;bit++) {s=captured;s.qch^=BIT(bit);check(s,0,24576000,0,false);}
 for(unsigned int path=0;path<2;path++) {
  s=captured;s.mux[path]|=BIT(16);check(s,path,24576000,0,false);
  s=captured;s.div[path]|=BIT(16);check(s,path,24576000,0,false);
  s=captured;s.user[path][0]|=BIT(16);check(s,path,24576000,0,false);
  s=captured;s.gate[path]=0;check(s,path,24576000,0,false);
  s=captured;s.usi_gate[path]=0;check(s,path,24576000,0,false);
  s=captured;s.usi_gate[2]=0;check(s,path,24576000,0,false);
  s=captured;s.gate[path]|=BIT(20);check(s,path,24576000,0,false);
  s=captured;s.usi_gate[path]|=BIT(28);check(s,path,24576000,0,false);
 }
 s=captured;s.usi_div|=BIT(16);check(s,0,24576000,0,false);
 for(unsigned int parent=0;parent<4;parent++) {
  unsigned long expected[]={532992000,399360000,331776000,2398617600};
  s=captured;s.mux[0]=parent;s.pll[parent][0]|=BIT(29);check(s,0,24576000,expected[parent],true);
  s.pll[parent][0]&=~BIT(31);check(s,0,24576000,0,false);
  s=captured;s.mux[0]=parent;s.pll[parent][0]&=~BIT(29);check(s,0,24576000,0,false);
  s=captured;s.mux[0]=parent;s.pll[parent][0]|=BIT(29);s.pll[parent][0]&=~(63U<<8);check(s,0,24576000,0,false);
  s=captured;s.mux[0]=parent;s.pll[parent][0]|=BIT(29);s.pll[parent][1]=1;check(s,0,24576000,0,false);
 }
 s=captured;s.pll[1][0]=0xa06c0406;check(s,0,24576000,5184000,true);
 s=captured;s.pll[1][0]=0xa3000600;check(s,0,24576000,1572864000UL,true);
 s=captured;s.pll[1][0]=(s.pll[1][0]&~7U)|7;check(s,0,24576000,0,false);
 s=captured;s.pll[1][0]&=~(1023U<<16);check(s,0,24576000,0,false);
 printf("%u captured-state/rate/rejection cases passed\n",cases);
}
"""
with tempfile.TemporaryDirectory(prefix="shiba-clock-") as directory:
    c=Path(directory)/"test.c";exe=Path(directory)/"test"
    c.write_text(prefix+"\n"+source+"\n"+suffix)
    subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

"""Execute the actual readiness function across modeled child retirement times."""

from pathlib import Path
import re
import resource
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
source = (root / 'tools/shiba-ufs-gpt.c').read_text()
function = re.search(r'static int gpt_target_ready\([^;{}]*\)\s*\{.*?\n\}', source, re.S)
assert function
prefix = r'''
#define _GNU_SOURCE
#include <assert.h>
#include <linux/fs.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <time.h>
struct gpt_context { int fd; };
static unsigned clocks,children;
static time_t before,after;
static int child_ok,io_ok;
static int model_clock(clockid_t id,struct timespec *ts)
{ assert(id==CLOCK_BOOTTIME); ts->tv_sec=clocks++ ? after:before; ts->tv_nsec=0; return 0; }
static int model_stat(int fd,struct stat *s)
{ assert(fd==-99); s->st_mode=S_IFBLK; s->st_rdev=makedev(8,0); return 0; }
static int model_ioctl(int fd,unsigned long command,void *value)
{
    assert(fd==-99);
    if (!io_ok) return -1;
    switch(command) {
    case BLKROGET: *(int *)value=1; break;
    case BLKSSZGET: case BLKPBSZGET: *(int *)value=4096; break;
    case BLKGETSIZE64: *(unsigned long long *)value=499490816ULL*512; break;
    default: assert(0);
    }
    return 0;
}
static int gpt_preflight(void) { children++; return child_ok; }
#define clock_gettime model_clock
#define fstat model_stat
#define ioctl model_ioctl
'''
controls = r'''
int main(void)
{
    struct gpt_context c={.fd=-99};
    before=299; after=301; child_ok=1; io_ok=1;
    assert(!gpt_target_ready(&c) && clocks==2 && children==1);
    clocks=children=0; after=299;
    assert(gpt_target_ready(&c) && clocks==2 && children==1);
    clocks=children=0; before=300;
    assert(!gpt_target_ready(&c) && clocks==1 && children==0);
    clocks=children=0; before=299; child_ok=0;
    assert(!gpt_target_ready(&c) && clocks==1 && children==1);
    clocks=children=0; child_ok=1; io_ok=0;
    assert(!gpt_target_ready(&c) && clocks==1 && children==0);
    puts("Actual readiness: post-child deadline, initial deadline and failed child/device controls passed.");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-gpt-deadline-') as temporary:
    home = Path(temporary)
    path = home / 'deadline.c'
    path.write_text(prefix + function.group() + controls)
    output = home / 'deadline'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O1',
                    '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                    str(path), '-o', str(output)], check=True, timeout=30)
    subprocess.run([str(output)], check=True, timeout=5)

"""Run the actual GPT transaction and admission predicate on disposable RAM."""

import argparse
from pathlib import Path
import re
import resource
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--openssl-dev', type=Path, required=True)
parser.add_argument('--openssl-lib', type=Path, required=True)
parser.add_argument('--kernel', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
assert (root / 'tools/shiba-ufs-gpt-core.h').exists(), 'The synchronous original GPT transaction is missing'
header = (args.kernel / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
policy = re.search(r'/\* Bounded original GPT experiment\. \*/.*?/\* End original GPT experiment\. \*/', header, re.S)
assert policy
with tempfile.TemporaryDirectory(prefix='shiba-gpt-transaction-') as temporary:
    home = Path(temporary)
    adapter = home / 'policy.c'
    adapter.write_text('''#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <scsi/sg.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_GPT_TEST 1
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
''' + policy.group() + '''
static struct shiba_ufs_gpt_state state;
void policy_reset(void) { memset(&state,0,sizeof(state)); }
int policy_grant(int enabled) {
    if (!enabled) { shiba_ufs_gpt_close_state(&state); return 0; }
    return shiba_ufs_gpt_arm_state(&state) ? 0 : -1;
}
int policy_accept(const unsigned char *cdb,unsigned n,int direction,unsigned bytes) {
    return shiba_ufs_gpt_command_allowed(&state,cdb,n,
        direction==SG_DXFER_TO_DEV ? DMA_TO_DEVICE : DMA_NONE,
        0,4096,bytes,true,true);
}
''')
    output = home / 'transaction'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
                    '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                    '-I' + str(args.openssl_dev / 'include'),
                    str(root / 'tests/ufs-gpt-transaction.c'), str(adapter),
                    '-L' + str(args.openssl_lib / 'lib'),
                    '-Wl,-rpath,' + str(args.openssl_lib / 'lib'), '-lcrypto', '-o', str(output)],
                    check=True, timeout=30)
    subprocess.run([str(output)], check=True, timeout=30)

"""Compile the actual GPT transport binding with modeled kernel objects."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile

kernel = Path(sys.argv[1])
header = (kernel / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
core = (kernel / 'drivers/ufs/core/ufshcd.c').read_text()
policy = re.search(r'/\* Bounded original GPT experiment\. \*/.*?/\* End original GPT experiment\. \*/', header, re.S)
transport = re.search(r'/\* Original GPT transport state\. \*/.*?/\* End original GPT transport state\. \*/', core, re.S)
assert transport, 'The original GPT predicate has no pre-DMA transport binding'
queue = core[core.index('static enum scsi_qc_status ufshcd_queuecommand('):]
call = queue.index('!ufshcd_shiba_gpt_write_allowed(hba, cmd)')
for operation in ('switch (hba->ufshcd_state)', 'ufshcd_hold(hba)', 'ufshcd_map_sg('):
    assert call < queue.index(operation)
kconfig = (kernel / 'drivers/soc/samsung/Kconfig').read_text()
assert 'config SHIBA_UFS_GPT_TEST\n' in kconfig, 'A default-off mutually exclusive GPT profile is required'
option = kconfig.split('config SHIBA_UFS_GPT_TEST\n', 1)[1].split('\nconfig ', 1)[0]
for required in ('SHIBA_UFS_READ_ONLY', 'SCSI_UFSHCD=y', '!SHIBA_UFS_PREFIX_WRITE_TEST',
                 '!SHIBA_UFS_IMAGE_RESTORE_TEST', 'default n'):
    assert required in option
prefix = r'''
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_GPT_TEST 1
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
struct fake_lock { int depth; };
#define DEFINE_SPINLOCK(name) struct fake_lock name
#define spin_lock_irqsave(lock, flags) do { (flags)=0; (lock)->depth++; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(flags); (lock)->depth--; } while (0)
static void record_log(const char *format, ...) { (void)format; }
#define pr_info(...) record_log(__VA_ARGS__)
struct device { bool matches; };
struct ufs_hba { struct device *dev; };
struct request { bool passthrough; };
struct scsi_device { u64 lun; unsigned sector_size; };
struct scsi_cmnd { const unsigned char *cmnd; unsigned cmd_len; int sc_data_direction;
    struct scsi_device *device; unsigned bytes; struct request request; };
static bool shiba_ufs_controller_matches(const struct device *dev) { return dev->matches; }
static bool blk_rq_is_passthrough(struct request *r) { return r->passthrough; }
#define scsi_cmd_to_rq(c) (&(c)->request)
#define scsi_bufflen(c) ((c)->bytes)
'''
controls = r'''
static int route(bool controller, bool passthrough, unsigned lun, unsigned lbs, unsigned payload)
{
    unsigned char cdb[16] = {0x8a,0,0,0,0,0,0,0,0,0,0,0,0,1,0,0};
    const uint64_t lba = 62436348;
    for (unsigned i=0;i<8;i++) cdb[9-i]=(unsigned char)(lba>>(i*8));
    struct device dev = { .matches=controller };
    struct ufs_hba hba = { .dev=&dev };
    struct scsi_device sdev = { .lun=lun, .sector_size=lbs };
    struct scsi_cmnd cmd = { .cmnd=cdb,.cmd_len=16,.sc_data_direction=1,
        .device=&sdev,.bytes=payload,.request={.passthrough=passthrough} };
    return ufshcd_shiba_gpt_write_allowed(&hba,&cmd);
}
int main(void)
{
    if (route(true,true,0,4096,4096) || shiba_ufs_gpt_write_enabled()) return 1;
    if (shiba_ufs_gpt_set_write(true) || !shiba_ufs_gpt_write_enabled()) return 2;
    if (shiba_ufs_gpt_set_write(true)!=-EALREADY) return 3;
    if (route(false,true,0,4096,4096) || route(true,false,0,4096,4096) ||
        route(true,true,1,4096,4096) || route(true,true,0,512,4096) ||
        route(true,true,0,4096,8192)) return 4;
    for (unsigned i=0;i<4;i++) if (!route(true,true,0,4096,4096)) return 5;
    if (route(true,true,0,4096,4096)) return 6;
    /* A replacement host object cannot refill the translation-unit state. */
    if (shiba_gpt_state.writes[0]!=4 || shiba_gpt_lock.depth) return 7;
    if (shiba_ufs_gpt_set_write(false) || shiba_ufs_gpt_write_enabled() ||
        route(true,true,0,4096,4096) || shiba_ufs_gpt_set_write(true)!=-EALREADY) return 8;
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='shiba-gpt-routing-') as temporary:
    path = Path(temporary)
    source = path / 'routing.c'
    source.write_text(prefix + policy.group() + transport.group() + controls)
    output = path / 'routing'
    subprocess.run(['rtk', 'proxy', 'cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                    str(source), '-o', str(output)], check=True, timeout=30)
    subprocess.run(['rtk', 'proxy', str(output)], check=True, timeout=10)
print('Actual pre-DMA routing and persistent grant/budgets passed; kernel objects are modeled.')

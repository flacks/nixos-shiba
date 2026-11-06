"""Execute the actual sd GPT grant with modeled kernel adapters only."""

import ctypes
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

KERNEL = Path(sys.argv.pop(1))


class Result(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int) for name in ('result', 'armed', 'used', 'ro', 'opens', 'locks')]


class GptGrantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        header = (KERNEL / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
        sd = (KERNEL / 'drivers/scsi/sd.c').read_text()
        def extract(text, pattern):
            found = re.search(pattern + r'\([^;{}]*\)\s*\{.*?\n\}', text, re.S)
            if found is None:
                raise AssertionError('Missing actual GPT grant boundary: ' + pattern)
            return found.group()
        store = extract(sd, r'static ssize_t\s+shiba_gpt_write_store')
        userdata = extract(sd, r'static bool\s+sd_shiba_gpt_userdata_valid')
        policy = re.search(r'/\* Bounded original GPT experiment\. \*/.*?/\* End original GPT experiment\. \*/',
                           header, re.S).group()
        helpers = '\n'.join(extract(header, r'static inline bool\s+' + name)
                            for name in ('shiba_ufs_data_guard_active', 'shiba_ufs_controller_matches'))
        prefix = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <sys/types.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_GPT_TEST 1
#define CONFIG_SHIBA_UFS_HANDOFF 1
#define DMA_TO_DEVICE 1
#define DMA_NONE 3
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35
#define CAP_SYS_ADMIN 21
#define BLK_OPEN_READ 1
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((long)(p))
struct mutex { int depth; };
static void mutex_lock(struct mutex *m) { m->depth++; }
static void mutex_unlock(struct mutex *m) { m->depth--; }
struct device_node { const char *path, *compatible; };
struct device { struct device_node *of_node; void *disk; };
struct Scsi_Host { struct device *dma_dev; };
struct scsi_device { struct Scsi_Host *host; u64 lun; unsigned sector_size; };
struct gendisk { int ro; u64 capacity; bool live; struct mutex open_mutex; };
struct scsi_disk { struct scsi_device *device; struct gendisk *disk; };
struct partition_meta_info { char uuid[37]; unsigned char volname[64]; };
struct block_device { struct gendisk *bd_disk; struct partition_meta_info *bd_meta_info;
    u64 start,size; unsigned partno; };
struct file { struct block_device *bdev; };
struct device_attribute { int unused; };
static const char *machine;
static int privileged, opens, data_exists, root_exists, open_error;
static struct file data_file;
static bool capable(int cap) { return cap==CAP_SYS_ADMIN && privileged; }
static bool of_machine_is_compatible(const char *value) { return !strcmp(machine,value); }
static bool of_device_is_compatible(const struct device_node *n,const char *value)
{ return n && !strcmp(n->compatible,value); }
static const char *of_node_full_name(const struct device_node *n) { return n->path; }
static struct scsi_disk *to_scsi_disk(struct device *d) { return d->disk; }
static int get_disk_ro(struct gendisk *d) { return d->ro; }
static u64 get_capacity(struct gendisk *d) { return d->capacity; }
static bool disk_live(struct gendisk *d) { return d->live; }
static unsigned bdev_partno(struct block_device *b) { return b->partno; }
static u64 get_start_sect(struct block_device *b) { return b->start; }
static u64 bdev_nr_sectors(struct block_device *b) { return b->size; }
static bool uuid_is_valid(const char *s)
{
    if (strlen(s)!=36) return false;
    for (unsigned i=0;i<36;i++)
        if ((i==8||i==13||i==18||i==23) ? s[i]!='-' : !isxdigit((unsigned char)s[i])) return false;
    return true;
}
static unsigned part_devt(struct gendisk *d,unsigned part)
{ (void)d; return part==35 ? (root_exists ? 35:0) : (data_exists ? 34:0); }
static struct file *bdev_file_open_by_dev(unsigned dev,unsigned mode,void *holder,void *ops)
{
    if (dev!=34 || mode!=BLK_OPEN_READ || holder || ops) return (void *)(intptr_t)-EINVAL;
    if (open_error) return (void *)(intptr_t)-EIO;
    opens++; return &data_file;
}
static struct block_device *file_bdev(struct file *f) { return f->bdev; }
static void fput(struct file *f) { (void)f; opens--; }
'''
        middle = r'''
static struct shiba_ufs_gpt_state grant;
static int shiba_ufs_gpt_set_write(bool enable)
{
    if (!enable) { shiba_ufs_gpt_close_state(&grant); return 0; }
    return shiba_ufs_gpt_arm_state(&grant) ? 0 : -EALREADY;
}
'''
        export = r'''
struct result { int result,armed,used,ro,opens,locks; };
void run_case(int scenario,struct result *r)
{
    struct device_node node={"/shiba-ufs-handoff/ufs@13200000","google,zumapro-ufs"};
    struct device controller={.of_node=&node};
    struct Scsi_Host host={.dma_dev=&controller};
    struct scsi_device sdev={.host=&host,.sector_size=4096};
    struct gendisk disk={.ro=1,.capacity=499490816,.live=true},other=disk;
    struct scsi_disk sdkp={.device=&sdev,.disk=&disk};
    struct device device={.disk=&sdkp};
    struct partition_meta_info meta={.uuid="11111111-2222-3333-4444-555555555555",.volname="userdata"};
    struct block_device data={.bd_disk=&disk,.bd_meta_info=&meta,
        .start=19599152,.size=479891624,.partno=34};
    const char *request="1\n";
    size_t count=2;
    memset(&grant,0,sizeof(grant));
    privileged=1; opens=0; data_exists=1; root_exists=0; open_error=0;
    machine="google,ZUMA SHIBA"; data_file.bdev=&data;
    switch(scenario) {
    case 1: privileged=0; break;
    case 2: request="2\n"; break;
    case 3: machine="other"; break;
    case 4: node.compatible="other"; break;
    case 5: node.path="/other/ufs@13200000"; break;
    case 6: sdev.lun=1; break;
    case 7: sdev.sector_size=512; break;
    case 8: disk.ro=0; break;
    case 9: data_exists=0; break;
    case 10: root_exists=1; break;
    case 11: open_error=1; break;
    case 12: disk.live=false; break;
    case 13: disk.capacity--; break;
    case 14: data.bd_meta_info=NULL; break;
    case 15: data.partno=33; break;
    case 16: data.bd_disk=&other; break;
    case 17: strcpy((char *)meta.volname,"other"); break;
    case 18: meta.uuid[0]=0; break;
    case 19: strcpy(meta.uuid,"00000000-0000-0000-0000-000000000000"); break;
    case 20: data.start--; break;
    case 21: data.size=67108864; break;
    case 22: (void)shiba_ufs_gpt_set_write(true); break;
    case 23: (void)shiba_ufs_gpt_set_write(false); break;
    case 24: request="0\n"; disk.capacity=0; root_exists=1; break;
    case 25: request="1\0garbage"; count=9; break;
    case 26: request="1x"; break;
    case 27: request="1"; count=1; break;
    case 28: request="1\n"; count=0; break;
    }
    r->result=shiba_gpt_write_store(&device,NULL,request,count);
    r->armed=grant.armed; r->used=grant.used; r->ro=disk.ro;
    r->opens=opens; r->locks=disk.open_mutex.depth;
}
'''
        cls.temporary = tempfile.TemporaryDirectory(prefix='shiba-gpt-grant-')
        cls.addClassCleanup(cls.temporary.cleanup)
        home = Path(cls.temporary.name)
        source = home / 'grant.c'
        source.write_text(prefix + policy + helpers + middle + userdata + store + export)
        library = home / 'grant.so'
        compiled = subprocess.run(['rtk', 'proxy', 'cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-shared', '-fPIC',
                        '-fsanitize=undefined', '-fno-sanitize-recover=undefined',
                        str(source), '-o', str(library)], capture_output=True, text=True, timeout=30)
        if compiled.returncode:
            raise AssertionError(compiled.stderr)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.run_case.argtypes = [ctypes.c_int, ctypes.POINTER(Result)]

    def run_case(self, scenario):
        result = Result()
        self.lib.run_case(scenario, ctypes.byref(result))
        self.assertEqual(result.opens, 0)
        self.assertEqual(result.locks, 0)
        self.assertEqual(result.ro, 0 if scenario == 8 else 1)
        return result

    def test_original_geometry_can_arm_without_clearing_readonly(self):
        for scenario, size in ((0, 2), (27, 1)):
            result = self.run_case(scenario)
            self.assertEqual(result.result, size)
            self.assertEqual((result.armed, result.used), (1, 1))

    def test_incorrect_identity_capability_geometry_and_requests_do_not_arm(self):
        for scenario in (*range(1, 22), 25, 26, 28):
            with self.subTest(scenario=scenario):
                result = self.run_case(scenario)
                self.assertLess(result.result, 0)
                self.assertEqual((result.armed, result.used), (0, 0))

    def test_repeat_enable_and_reenable_are_rejected_without_refill(self):
        armed = self.run_case(22)
        self.assertLess(armed.result, 0)
        self.assertEqual((armed.armed, armed.used), (1, 1))
        closed = self.run_case(23)
        self.assertLess(closed.result, 0)
        self.assertEqual((closed.armed, closed.used), (0, 1))

    def test_disabling_consumes_admission_even_after_geometry_changes(self):
        result = self.run_case(24)
        self.assertEqual(result.result, 2)
        self.assertEqual((result.armed, result.used), (0, 1))


if __name__ == '__main__':
    unittest.main()

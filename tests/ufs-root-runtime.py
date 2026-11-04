"""Run the actual sd root grant with modeled kernel adapters and no device I/O."""

import ctypes
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

KERNEL = Path(sys.argv.pop(1))


class Result(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int) for name in ('result', 'armed', 'ro', 'opens', 'locks', 'sense_calls')]


class RootGrantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        header = (KERNEL / 'include/linux/soc/samsung/shiba-ufs.h').read_text()
        sd = (KERNEL / 'drivers/scsi/sd.c').read_text()
        def extract(text, pattern, message):
            found = re.search(pattern + r'\([^;{}]*\)\s*\{.*?\n\}', text, re.S)
            if found is None:
                raise AssertionError(message)
            return found.group()
        store = extract(sd, r'static ssize_t\s+shiba_root_write_store', 'Missing runtime root write grant')
        getter = extract(sd, r'bool shiba_ufs_root_write_enabled', 'Missing shared grant state')
        helpers = [extract(header, r'static inline bool\s+' + name, 'Missing ' + name)
                   for name in ('shiba_ufs_data_guard_active', 'shiba_ufs_controller_matches',
                                'shiba_ufs_block_lun_writable', 'shiba_ufs_root_geometry_valid')]
        partition = extract(sd, r'static bool\s+sd_shiba_root_partition', 'Missing kernel partition check')
        wp = extract(sd, r'static void\s+sd_read_write_protect_flag', 'Missing physical write-protect probe')
        constants = '\n'.join(re.findall(r'^#define SHIBA_UFS_ROOT_.*$', header, re.M))
        prefix = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <sys/types.h>
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define CONFIG_SHIBA_UFS_HANDOFF 1
#define CONFIG_SHIBA_UFS_ROOT_WRITE 1
#define CONFIG_SHIBA_UFS_BLOCK_WRITE_TEST 0
#define CONFIG_SHIBA_UFS_FILESYSTEM_TEST 0
#define BLK_OPEN_READ 1
#define CAP_SYS_ADMIN 21
#define SD_BUF_SIZE 512
#define KERN_NOTICE ""
#define KERN_WARNING ""
#define KERN_DEBUG ""
#define sd_first_printk(...) do {} while (0)
#define sd_printk(...) do {} while (0)
#define READ_ONCE(value) (value)
#define WRITE_ONCE(value,new_value) ((value) = (new_value))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((long)(p))
struct mutex { int depth; };
static struct mutex shiba_root_lock;
static bool shiba_root_armed;
static void mutex_lock(struct mutex *m) { m->depth++; }
static void mutex_unlock(struct mutex *m) { m->depth--; }
struct device_node { const char *path, *compatible; };
struct device { struct device_node *of_node; void *disk; };
struct Scsi_Host { struct device *dma_dev; };
struct scsi_device { struct Scsi_Host *host; u64 lun; unsigned sector_size;
    bool skip_ms_page_3f, use_192_bytes_for_3f; };
struct gendisk { int ro; u64 capacity; bool live; struct mutex open_mutex; };
struct scsi_disk { struct scsi_device *device; struct gendisk *disk;
    int write_prot, first_scan; };
struct partition_meta_info { char uuid[37]; unsigned char volname[64]; };
struct block_device { struct gendisk *bd_disk; struct partition_meta_info *bd_meta_info;
    u64 start, size; unsigned partno; };
struct file { struct block_device *bdev; };
struct device_attribute { int unused; };
struct scsi_mode_data { unsigned char device_specific; };
static const char *machine;
static int privileged, physical_wp, sense_calls, opens, root_exists, data_exists, root_error, data_error;
static struct file root_file, data_file;
static bool capable(int capability) { return capability == CAP_SYS_ADMIN && privileged; }
static bool of_machine_is_compatible(const char *value) { return !strcmp(machine, value); }
static bool of_device_is_compatible(const struct device_node *n, const char *value)
{ return n && !strcmp(n->compatible, value); }
static const char *of_node_full_name(const struct device_node *n) { return n->path; }
static struct scsi_disk *to_scsi_disk(struct device *d) { return d->disk; }
static void set_disk_ro(struct gendisk *d, bool ro) { d->ro = ro; }
static int get_disk_ro(struct gendisk *d) { return d->ro; }
static u64 get_capacity(struct gendisk *d) { return d->capacity; }
static bool disk_live(struct gendisk *d) { return d->live; }
static unsigned bdev_partno(struct block_device *b) { return b->partno; }
static u64 get_start_sect(struct block_device *b) { return b->start; }
static u64 bdev_nr_sectors(struct block_device *b) { return b->size; }
static bool uuid_is_valid(const char *s)
{
    if (strlen(s) != 36) return false;
    for (unsigned i = 0; i < 36; i++)
        if ((i == 8 || i == 13 || i == 18 || i == 23) ? s[i] != '-' : !isxdigit((unsigned char)s[i]))
            return false;
    return true;
}
static bool sysfs_streq(const char *a, const char *b)
{ return !strcmp(a,b) || (strlen(a) == strlen(b)+1 && a[strlen(b)] == '\n' && !strncmp(a,b,strlen(b))); }
static unsigned part_devt(struct gendisk *d, unsigned part)
{ (void)d; return part == 35 ? (root_exists ? 35 : 0) : (data_exists ? 34 : 0); }
static struct file *bdev_file_open_by_dev(unsigned dev, unsigned mode, void *holder, void *ops)
{
    if (mode != BLK_OPEN_READ || holder || ops) abort();
    if ((dev == 35 && root_error) || (dev == 34 && data_error)) return (void *)(intptr_t)-EIO;
    opens++; return dev == 35 ? &root_file : &data_file;
}
static struct block_device *file_bdev(struct file *f) { return f->bdev; }
static void fput(struct file *f) { if (f != &root_file && f != &data_file) abort(); opens--; }
static int sd_do_mode_sense(struct scsi_disk *s, int a, int b, unsigned char *p,
    int n, struct scsi_mode_data *data, void *e)
{ (void)s; (void)a; (void)b; (void)p; (void)n; (void)e; sense_calls++;
  data->device_specific = physical_wp ? 0x80 : 0; return 0; }
'''
        export = r'''
struct result { int result, armed, ro, opens, locks, sense_calls; };
void run_case(int scenario, struct result *result)
{
    struct device_node node = { "/shiba-ufs-handoff/ufs@13200000", "google,zumapro-ufs" };
    struct device controller = { .of_node = &node };
    struct Scsi_Host host = { .dma_dev = &controller };
    struct scsi_device sdp = { .host = &host, .sector_size = 4096 };
    struct gendisk disk = { .ro = 1, .capacity = 499490816, .live = true };
    struct gendisk other_disk = { 0 };
    struct scsi_disk sdkp = { .device = &sdp, .disk = &disk, .write_prot = 1, .first_scan = 1 };
    struct device device = { .disk = &sdkp };
    struct partition_meta_info rm = { "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "nixos-root" };
    struct partition_meta_info dm = { "11111111-2222-4333-8444-555555555555", "userdata" };
    struct block_device root = { &disk, &rm, 86708224, 412782552, 35 };
    struct block_device data = { &disk, &dm, 19599152, 67108864, 34 };
    const char *request = "1\n";
    machine = "google,ZUMA SHIBA"; privileged = 1; physical_wp = 0;
    sense_calls = opens = root_error = data_error = 0;
    root_exists = data_exists = 1;
    shiba_root_armed = false; shiba_root_lock.depth = 0;
    root_file.bdev = &root; data_file.bdev = &data;
    switch (scenario) {
    case 1: privileged = 0; break;
    case 2: node.compatible = "samsung,exynos7-ufs"; break;
    case 3: machine = "google,ZUMA HUSKY"; break;
    case 4: sdp.lun = 1; break;
    case 5: sdp.sector_size = 512; break;
    case 6: root_exists = 0; break;
    case 7: data_exists = 0; break;
    case 8: strcpy((char *)rm.volname, "userdata"); break;
    case 9: strcpy((char *)dm.volname, "other"); break;
    case 10: strcpy(rm.uuid, "bad"); break;
    case 11: strcpy(dm.uuid, "bad"); break;
    case 12: root.bd_disk = &other_disk; break;
    case 13: data.bd_disk = &other_disk; break;
    case 14: root.partno = 34; break;
    case 15: data.partno = 33; break;
    case 16: root.start += 8; break;
    case 17: root.size -= 8; break;
    case 18: data.start += 8; break;
    case 19: data.size += 8; break;
    case 20: disk.capacity -= 8; break;
    case 21: root_error = 1; break;
    case 22: data_error = 1; break;
    case 23: disk.live = false; break;
    case 24: physical_wp = 1; break;
    case 25: request = "0\n"; break;
    case 26: shiba_root_armed = true; disk.ro = 0; break;
    case 27: strcpy(rm.uuid, dm.uuid); break;
    case 28: strcpy(rm.uuid, "00000000-0000-0000-0000-000000000000"); break;
    case 29: root.bd_meta_info = NULL; break;
    case 30: shiba_root_armed = true; disk.ro = 0; request = "0\n"; break;
    }
    result->result = shiba_root_write_store(&device, NULL, request, 2);
    result->armed = shiba_root_armed; result->ro = disk.ro; result->opens = opens;
    result->locks = shiba_root_lock.depth + disk.open_mutex.depth; result->sense_calls = sense_calls;
}
'''
        cls.temporary = tempfile.TemporaryDirectory(prefix='shiba-root-runtime-')
        cls.addClassCleanup(cls.temporary.cleanup)
        home = Path(cls.temporary.name)
        source = home / 'grant.c'
        source.write_text(prefix + constants + '\n' + getter + '\n' + '\n'.join(helpers)
                          + '\n' + partition + '\n' + wp + '\n' + store + export)
        library = home / 'grant.so'
        result = subprocess.run(['rtk', 'proxy', 'cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
            '-Wno-unused-parameter', '-shared', '-fPIC', '-fsanitize=undefined',
            '-fno-sanitize-recover=undefined', str(source), '-o', str(library)],
            capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.library = ctypes.CDLL(str(library))
        cls.library.run_case.argtypes = [ctypes.c_int, ctypes.POINTER(Result)]

    def run_case(self, scenario):
        result = Result()
        self.library.run_case(scenario, ctypes.byref(result))
        self.assertEqual(result.opens, 0, 'The grant leaked an open partition')
        self.assertEqual(result.locks, 0, 'The grant leaked a mutex')
        return result

    def test_valid_provisioned_layout_grants_normal_io_and_preserves_physical_wp(self):
        result = self.run_case(0)
        self.assertEqual((result.result, result.armed, result.ro), (2, 1, 0))
        self.assertGreater(result.sense_calls, 0)
        result = self.run_case(24)
        self.assertLess(result.result, 0)
        self.assertEqual(result.ro, 1)
        self.assertGreater(result.sense_calls, 0)

    def test_wrong_or_unprovisioned_layout_cannot_arm(self):
        for scenario in (*range(1, 24), 25, 27, 28, 29):
            with self.subTest(scenario=scenario):
                result = self.run_case(scenario)
                self.assertLess(result.result, 0)
                self.assertEqual((result.armed, result.ro, result.sense_calls), (0, 1, 0))

    def test_valid_repeated_grant_is_idempotent(self):
        result = self.run_case(26)
        self.assertEqual((result.result, result.armed, result.ro), (2, 1, 0))

    def test_an_active_grant_cannot_be_revoked_under_filesystem_io(self):
        result = self.run_case(30)
        self.assertLess(result.result, 0)
        self.assertEqual((result.armed, result.ro, result.sense_calls), (1, 0, 0))


if __name__ == '__main__':
    unittest.main()

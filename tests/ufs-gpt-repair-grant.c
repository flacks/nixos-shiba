/* Kernel metadata/open/lock objects are modeled; no device nodes are opened. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>
#include <sys/types.h>

#define CAP_SYS_ADMIN 21
#define BLK_OPEN_READ 1
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((long)(p))
#define sysfs_emit(buffer, ...) snprintf(buffer, 64, __VA_ARGS__)
struct mutex { unsigned depth; };
struct device_node { const char *path, *compatible; };
struct device { struct device_node *of_node; void *disk; };
struct Scsi_Host { struct device *dma_dev; };
struct scsi_device { struct Scsi_Host *host; uint64_t lun; unsigned sector_size; };
struct gendisk { int ro; uint64_t capacity; bool live; struct mutex open_mutex; };
struct scsi_disk { struct scsi_device *device; struct gendisk *disk; };
struct partition_meta_info { char uuid[37]; unsigned char volname[64]; };
struct block_device {
    struct gendisk *bd_disk;
    struct partition_meta_info *bd_meta_info;
    uint64_t start, size;
    unsigned partno;
};
struct file { struct block_device *bdev; };
struct device_attribute { int unused; };
static const char *machine;
static int privileged, data_exists, root_exists, open_error, scan_changes;
static unsigned opens, open_attempts, arm_calls, close_calls;
static struct file data_file;
static struct gendisk *observed_disk;
static bool capable(int capability) { return capability == CAP_SYS_ADMIN && privileged; }
static bool of_machine_is_compatible(const char *value) { return !strcmp(machine, value); }
static bool of_device_is_compatible(const struct device_node *n, const char *value)
{ return n && !strcmp(n->compatible, value); }
static const char *of_node_full_name(const struct device_node *n) { return n->path; }
static struct scsi_disk *to_scsi_disk(struct device *d) { return d->disk; }
static int get_disk_ro(struct gendisk *d) { return d->ro; }
static uint64_t get_capacity(struct gendisk *d) { return d->capacity; }
static bool disk_live(struct gendisk *d) { return d->live; }
static unsigned bdev_partno(struct block_device *b) { return b->partno; }
static uint64_t get_start_sect(struct block_device *b) { return b->start; }
static uint64_t bdev_nr_sectors(struct block_device *b) { return b->size; }
static void mutex_lock(struct mutex *m) { assert(!m->depth); m->depth++; }
static void mutex_unlock(struct mutex *m) { assert(m->depth == 1); m->depth--; }
static bool uuid_is_valid(const char *text)
{
    if (strlen(text) != 36) return false;
    for (unsigned i = 0; i < 36; i++)
        if ((i == 8 || i == 13 || i == 18 || i == 23) ?
            text[i] != '-' : !isxdigit((unsigned char)text[i])) return false;
    return true;
}
static unsigned part_devt(struct gendisk *d, unsigned part)
{
    assert(d == observed_disk && (part == 34 || part == 35));
    return part == 35 ? (root_exists ? 35 : 0) : (data_exists ? 34 : 0);
}
static struct file *bdev_file_open_by_dev(unsigned dev, unsigned mode, void *holder, void *ops)
{
    assert(dev == 34 && mode == BLK_OPEN_READ && !holder && !ops);
    /* A real bdev open takes this mutex internally; never call it under it. */
    assert(!observed_disk->open_mutex.depth);
    open_attempts++;
    if (open_error) return (void *)(intptr_t)-EIO;
    opens++;
    if (scan_changes == 1) root_exists = 1;
    if (scan_changes == 2) observed_disk->live = false;
    if (scan_changes == 3) observed_disk->ro = 0;
    return &data_file;
}
static struct block_device *file_bdev(struct file *f) { return f->bdev; }
static void fput(struct file *f)
{ assert(f == &data_file && opens == 1 && !observed_disk->open_mutex.depth); opens--; }
#include "under-test.h"

static struct shiba_ufs_gpt_repair_state repair;
static struct shiba_ufs_gpt_state old;
static int arm_error, reported_role = -1;
enum shiba_ufs_gpt_repair_role shiba_ufs_gpt_repair_get_role(void)
{
    if (reported_role >= 0) return reported_role;
    return repair.armed ? repair.role : SHIBA_UFS_GPT_REPAIR_NONE;
}
int shiba_ufs_gpt_repair_set_role(enum shiba_ufs_gpt_repair_role role)
{
    if (role == SHIBA_UFS_GPT_REPAIR_NONE) {
        assert(!observed_disk->open_mutex.depth);
        close_calls++;
        shiba_ufs_gpt_repair_close_state(&repair);
        return 0;
    }
    assert(observed_disk->open_mutex.depth == 1 && opens == 1);
    arm_calls++;
    if (arm_error) return -EIO;
    return shiba_ufs_gpt_repair_arm_state(&repair, role) ? 0 : -EALREADY;
}
static int shiba_ufs_gpt_set_write(bool enable)
{
    if (!enable) { shiba_ufs_gpt_close_state(&old); return 0; }
    return shiba_ufs_gpt_arm_state(&old) ? 0 : -EALREADY;
}
#include "sd-under-test.h"

struct fixture {
    struct device_node node;
    struct device controller;
    struct Scsi_Host host;
    struct scsi_device sdev;
    struct gendisk disk, other;
    struct scsi_disk sdkp;
    struct device device;
    struct partition_meta_info meta;
    struct block_device data;
};
static void reset(struct fixture *f)
{
    memset(f, 0, sizeof(*f));
    memset(&repair, 0, sizeof(repair));
    memset(&old, 0, sizeof(old));
    f->node = (struct device_node){"/shiba-ufs-handoff/ufs@13200000", "google,zumapro-ufs"};
    f->controller.of_node = &f->node;
    f->host.dma_dev = &f->controller;
    f->sdev = (struct scsi_device){.host = &f->host, .sector_size = 4096};
    f->disk = (struct gendisk){.ro = 1, .capacity = 499490816, .live = true};
    f->other = f->disk;
    f->sdkp = (struct scsi_disk){.device = &f->sdev, .disk = &f->disk};
    f->device.disk = &f->sdkp;
    strcpy(f->meta.uuid, "11111111-2222-3333-4444-555555555555");
    strcpy((char *)f->meta.volname, "userdata");
    f->data = (struct block_device){.bd_disk = &f->disk, .bd_meta_info = &f->meta,
        .start = 19599152, .size = 479891624, .partno = 34};
    data_file.bdev = &f->data;
    observed_disk = &f->disk;
    machine = "google,ZUMA SHIBA";
    privileged = data_exists = 1;
    root_exists = open_error = scan_changes = arm_error = 0;
    opens = open_attempts = arm_calls = close_calls = 0;
    reported_role = -1;
}

#if HAVE_GRANT
static ssize_t request(struct fixture *f, const char *value, size_t bytes)
{
    ssize_t result = shiba_gpt_repair_store(&f->device, NULL, value, bytes);
    assert(!opens && !f->disk.open_mutex.depth);
    return result;
}
#endif

int main(void)
{
    struct fixture f;
    reset(&f);
#if HAVE_GRANT
    assert(!!shiba_ufs_gpt_repair_profile_active() == IS_ENABLED(CONFIG_REPAIR_EXPECT_ACTIVE));
    if (!shiba_ufs_gpt_repair_profile_active()) {
        assert(request(&f, "primary\n", 8) == -EOPNOTSUPP);
        assert(request(&f, "backup\n", 7) == -EOPNOTSUPP);
        assert(!repair.used && !arm_calls && !open_attempts);
        assert(request(&f, "0\n", 2) == 2 && repair.used && !repair.armed);
        assert(!arm_calls && !open_attempts);
        puts("{\"repair_grant\":\"inactive profile refused before open\",\"device_actions\":0}");
        return 0;
    }
    unsigned cases = 0;
    const struct { const char *text; size_t bytes; unsigned role; } valid[] = {
        {"primary", 7, 1}, {"primary\n", 8, 1}, {"backup", 6, 2}, {"backup\n", 7, 2},
        {"0", 1, 0}, {"0\n", 2, 0},
    };
    char status[64];
    for (unsigned i = 0; i < sizeof(valid) / sizeof(valid[0]); i++) {
        reset(&f);
        assert(request(&f, valid[i].text, valid[i].bytes) == (ssize_t)valid[i].bytes);
        assert(repair.used && repair.armed == (valid[i].role != 0));
        assert(repair.role == (enum shiba_ufs_gpt_repair_role)valid[i].role);
        assert(arm_calls == (valid[i].role != 0) && close_calls == (valid[i].role == 0));
        ssize_t length = shiba_gpt_repair_show(&f.device, NULL, status);
        const char *expected = valid[i].role == 1 ? "primary\n" : valid[i].role == 2 ? "backup\n" : "0\n";
        assert(length == (ssize_t)strlen(expected) && !memcmp(status, expected, length));
        assert(request(&f, "primary", 7) == -EALREADY);
        assert(request(&f, "backup", 6) == -EALREADY);
        cases++;
    }
    const struct { const char *text; size_t bytes; } invalid[] = {
        {"", 0}, {"1", 1}, {"1\n", 2}, {"primary\n\n", 9}, {"backup\n\n", 8},
        {" primary", 8}, {"primary ", 8}, {"PRIMARY", 7}, {"primary\t", 8},
        {"primary\0", 8}, {"backup\0", 7}, {"0\0", 2}, {"0\nx", 3},
        {"primary\0garbage", 15}, {"primary", SIZE_MAX},
    };
    for (unsigned i = 0; i < sizeof(invalid) / sizeof(invalid[0]); i++) {
        reset(&f);
        assert(request(&f, invalid[i].text, invalid[i].bytes) == -EINVAL);
        assert(!repair.used && !open_attempts && !arm_calls && !close_calls);
        cases++;
    }
    for (unsigned bad = 0; bad < 28; bad++) {
        reset(&f);
        switch (bad) {
        case 0: privileged = 0; break;
        case 1: machine = "other"; break;
        case 2: f.node.compatible = "other"; break;
        case 3: f.node.path = "/other/ufs@13200000"; break;
        case 4: f.sdev.lun = 1; break;
        case 5: f.sdev.sector_size = 512; break;
        case 6: f.disk.ro = 0; break;
        case 7: data_exists = 0; break;
        case 8: root_exists = 1; break;
        case 9: open_error = 1; break;
        case 10: f.disk.live = false; break;
        case 11: f.disk.capacity--; break;
        case 12: f.data.bd_meta_info = NULL; break;
        case 13: f.data.partno = 33; break;
        case 14: f.data.bd_disk = &f.other; break;
        case 15: strcpy((char *)f.meta.volname, "other"); break;
        case 16: f.meta.uuid[0] = 0; break;
        case 17: strcpy(f.meta.uuid, "00000000-0000-0000-0000-000000000000"); break;
        case 18: f.data.start--; break;
        case 19: f.data.size = 67108864; break;
        case 20: repair.used = repair.armed = true; repair.role = 2; break;
        case 21: shiba_ufs_gpt_repair_close_state(&repair); break;
        case 22: scan_changes = 1; break;
        case 23: scan_changes = 2; break;
        case 24: scan_changes = 3; break;
        case 25: arm_error = 1; break;
        case 26: f.host.dma_dev = NULL; break;
        case 27: f.data.size++; break;
        }
        assert(request(&f, "primary\n", 8) < 0);
        assert(repair.used == (bad == 20 || bad == 21));
        if (bad <= 5 || bad == 7 || bad == 8 || bad == 26) assert(!open_attempts);
        cases++;
    }
    reset(&f);
    assert(request(&f, "backup\n", 7) == 7);
    repair.writes[0] = 4;
    repair.flushes[0] = 1;
    repair.step = 1;
    f.disk.capacity = 0;
    f.disk.ro = 0;
    f.disk.live = false;
    data_exists = 0;
    root_exists = 1;
    unsigned attempts = open_attempts;
    assert(request(&f, "0\n", 2) == 2 && open_attempts == attempts);
    assert(repair.used && !repair.armed && repair.role == 2 && repair.step == 1);
    assert(repair.writes[0] == 4 && repair.flushes[0] == 1);
    cases++;
    for (unsigned bad = 0; bad < 5; bad++) {
        reset(&f);
        if (bad == 0) machine = "other";
        if (bad == 1) f.node.path = "/other";
        if (bad == 2) f.sdev.lun = 1;
        if (bad == 3) f.sdev.sector_size = 512;
        if (bad == 4) reported_role = 3;
        assert(shiba_gpt_repair_show(&f.device, NULL, status) < 0);
        cases++;
    }
    /* Compile and call the original store against the same modeled objects. */
    reset(&f);
    assert(shiba_gpt_write_store(&f.device, NULL, "primary", 7) == -EINVAL);
    assert(shiba_gpt_write_store(&f.device, NULL, "0\n", 2) == 2);
    assert(old.used && !old.armed && !repair.used);
    printf("{\"repair_grant\":\"passed\",\"cases\":%u,\"device_actions\":0}\n", cases);
#else
    ssize_t result = shiba_gpt_write_store(&f.device, NULL, "primary\n", 8);
    printf("{\"actual_old_sysfs_primary_token_result\":%ld,\"opens\":%u}\n", (long)result, opens);
    fflush(stdout);
    assert(result == 8 && "explicit repair sysfs role is absent");
#endif
    return 0;
}

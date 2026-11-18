/* Public synthetic partition metadata; block opens/OF/locks are modeled. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <ctype.h>
#include <errno.h>
#include <sys/types.h>
#include "kernel-kconfig.h"

static unsigned checks, cases;
#define CHECK(value) do { checks++; if (!(value)) { \
    fprintf(stderr, "check failed at line %u: %s\n", __LINE__, #value); exit(1); \
} } while (0)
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
struct partition_table { void *entry[36]; };
#define xa_load(table, number) ((table)->entry[number])
struct gendisk { int ro; uint64_t capacity; bool live; struct mutex open_mutex; struct partition_table part_tbl; };
struct scsi_disk { struct scsi_device *device; struct gendisk *disk; };
struct partition_meta_info { char uuid[37]; unsigned char volname[64]; };
struct block_device { struct gendisk *bd_disk; struct partition_meta_info *bd_meta_info; uint64_t start, size; unsigned partno; };
struct file { struct block_device *bdev; unsigned refs; };
struct device_attribute { int unused; };
struct attribute { const char *name; };
struct modeled_attribute { struct attribute attr; };
struct modeled_attribute dev_attr_shiba_gpt_repair = { { "shiba_gpt_repair" } };
struct modeled_attribute dev_attr_shiba_gpt_rollback = { { "shiba_gpt_rollback" } };
static struct attribute *published_attrs[] = {
#include "sd-attrs-under-test.h"
    NULL
};
static const char *machine;
static bool privileged, data_exists, root_exists;
static unsigned open_error, scan_changes, open_attempts, arm_calls, close_calls;
static struct file data_file, root_file;
static struct gendisk *observed_disk;
static struct block_device replacement_data, replacement_root;
static bool capable(int value) { return value == CAP_SYS_ADMIN && privileged; }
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
static void mutex_lock(struct mutex *m) { CHECK(!m->depth); m->depth++; }
static void mutex_unlock(struct mutex *m) { CHECK(m->depth == 1); m->depth--; }
static bool uuid_is_valid(const char *text)
{
    if (strlen(text) != 36) return false;
    for (unsigned i = 0; i < 36; i++)
        if ((i == 8 || i == 13 || i == 18 || i == 23) ? text[i] != '-' : !isxdigit((unsigned char)text[i])) return false;
    return true;
}
static dev_t part_devt(struct gendisk *d, unsigned part)
{
    CHECK(d == observed_disk && (part == 34 || part == 35));
    return part == 34 ? (data_exists ? 34 : 0) : (root_exists ? 35 : 0);
}
static struct file *bdev_file_open_by_dev(dev_t dev, unsigned mode, void *holder, void *ops)
{
    CHECK((dev == 34 || dev == 35) && mode == BLK_OPEN_READ && !holder && !ops);
    CHECK(!observed_disk->open_mutex.depth);
    open_attempts++;
    if (open_error == dev) return (void *)(intptr_t)-EIO;
    if (scan_changes == 1) { root_exists = true; observed_disk->part_tbl.entry[35] = root_file.bdev; }
    if (scan_changes == 2) observed_disk->live = false;
    if (scan_changes == 3) observed_disk->ro = 0;
    if (scan_changes == 4) observed_disk->part_tbl.entry[34] = &replacement_data;
    if (scan_changes == 5) observed_disk->part_tbl.entry[35] = &replacement_root;
    struct file *file = dev == 34 ? &data_file : &root_file;
    file->refs++;
    return file;
}
static struct block_device *file_bdev(struct file *f) { return f->bdev; }
static void fput(struct file *f)
{ CHECK((f == &data_file || f == &root_file) && f->refs == 1 && !observed_disk->open_mutex.depth); f->refs--; }
#include "under-test.h"
static struct shiba_ufs_gpt_repair_state grant;
static int arm_error;
enum shiba_ufs_gpt_repair_role shiba_ufs_gpt_repair_get_role(void)
{ return grant.armed ? grant.role : SHIBA_UFS_GPT_REPAIR_NONE; }
int shiba_ufs_gpt_repair_set_role(enum shiba_ufs_gpt_repair_role role)
{
    if (role == SHIBA_UFS_GPT_REPAIR_NONE) {
        CHECK(!observed_disk->open_mutex.depth); close_calls++;
        shiba_ufs_gpt_repair_close_state(&grant); return 0;
    }
    CHECK(observed_disk->open_mutex.depth == 1 && data_file.refs == 1);
    CHECK(root_file.refs == (unsigned)(IS_ENABLED(CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST) && root_exists));
    arm_calls++;
    if (arm_error) return -EIO;
    return shiba_ufs_gpt_repair_arm_state(&grant, role) ? 0 : -EALREADY;
}
#include "sd-under-test.h"

struct fixture {
    struct device_node node;
    struct device controller, device;
    struct Scsi_Host host;
    struct scsi_device sdev;
    struct gendisk disk, other;
    struct scsi_disk sdkp;
    struct partition_meta_info data_meta, root_meta;
    struct block_device data, root;
};
static void reset(struct fixture *f, bool expanded)
{
    memset(f, 0, sizeof(*f)); memset(&grant, 0, sizeof(grant));
    f->node = (struct device_node){ "/shiba-ufs-handoff/ufs@13200000", "google,zumapro-ufs" };
    f->controller.of_node = &f->node; f->host.dma_dev = &f->controller;
    f->sdev = (struct scsi_device){ .host = &f->host, .sector_size = 4096 };
    f->disk = (struct gendisk){ .ro = 1, .capacity = 499490816, .live = true };
    f->other = f->disk; f->sdkp = (struct scsi_disk){ .device = &f->sdev, .disk = &f->disk };
    f->device.disk = &f->sdkp;
    strcpy(f->data_meta.uuid, "11111111-2222-3333-4444-555555555555");
    strcpy(f->root_meta.uuid, "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee");
    strcpy((char *)f->data_meta.volname, "userdata"); strcpy((char *)f->root_meta.volname, "nixos-root");
    f->data = (struct block_device){ .bd_disk = &f->disk, .bd_meta_info = &f->data_meta,
        .start = 19599152, .size = expanded ? 67108864 : 479891624, .partno = 34 };
    f->root = (struct block_device){ .bd_disk = &f->disk, .bd_meta_info = &f->root_meta,
        .start = 10838528ULL * 8, .size = (62436347ULL - 10838528ULL) * 8, .partno = 35 };
    f->disk.part_tbl.entry[34] = &f->data;
    f->disk.part_tbl.entry[35] = expanded ? &f->root : NULL;
    replacement_data = f->data; replacement_root = f->root;
    data_file = (struct file){ .bdev = &f->data }; root_file = (struct file){ .bdev = &f->root };
    observed_disk = &f->disk; machine = "google,ZUMA SHIBA"; privileged = data_exists = true;
    root_exists = expanded; open_error = scan_changes = arm_error = 0;
    open_attempts = arm_calls = close_calls = 0;
}
static ssize_t request(struct fixture *f, const char *text, size_t bytes)
{
#if HAVE_ROLLBACK_GRANT
    ssize_t result = IS_ENABLED(CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST) ?
        shiba_gpt_rollback_store(&f->device, NULL, text, bytes) : shiba_gpt_repair_store(&f->device, NULL, text, bytes);
#else
    ssize_t result = shiba_gpt_repair_store(&f->device, NULL, text, bytes);
#endif
    CHECK(!data_file.refs && !root_file.refs && !f->disk.open_mutex.depth);
    return result;
}
static ssize_t read_role(struct fixture *f, char *role)
{
#if HAVE_ROLLBACK_GRANT
    return IS_ENABLED(CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST) ?
        shiba_gpt_rollback_show(&f->device, NULL, role) : shiba_gpt_repair_show(&f->device, NULL, role);
#else
    return shiba_gpt_repair_show(&f->device, NULL, role);
#endif
}
int main(void)
{
    struct fixture f;
    bool rollback = IS_ENABLED(CONFIG_SHIBA_UFS_GPT_ROLLBACK_TEST);
    bool active = IS_ENABLED(CONFIG_ROLLBACK_EXPECT_ACTIVE);
    CHECK(published_attrs[0] && !published_attrs[1]);
    CHECK(!strcmp(published_attrs[0]->name, rollback ? "shiba_gpt_rollback" : "shiba_gpt_repair"));
    reset(&f, rollback);
    CHECK(shiba_ufs_gpt_repair_profile_active() == active);
    if (!active) {
        CHECK(request(&f, "primary", 7) < 0 && !grant.used && !open_attempts);
        puts("{\"inactive\":true,\"device_actions\":0}");
        return 0;
    }
    char role[64];
    for (unsigned expanded = 0; expanded <= 1; expanded++) {
        for (unsigned victim = 1; victim <= 2; victim++) {
            const char *name = victim == 1 ? "primary\n" : "backup\n";
            reset(&f, expanded);
            if (expanded && !rollback) {
                CHECK(request(&f, name, strlen(name)) == -EINVAL && !grant.used && !open_attempts);
                cases++; continue;
            }
            CHECK(request(&f, name, strlen(name)) == (ssize_t)strlen(name));
            CHECK(grant.used && grant.armed && grant.role == (enum shiba_ufs_gpt_repair_role)victim);
            CHECK(arm_calls == 1 && f.disk.ro == 1);
            CHECK(read_role(&f, role) == (ssize_t)strlen(name) && !strcmp(role, name));
            CHECK(request(&f, "primary", 7) == -EALREADY);
            CHECK(request(&f, "backup", 6) == -EALREADY);
            grant.writes[0] = 4; grant.flushes[0] = 2;
            f.disk.capacity = 0; f.disk.ro = 0; data_exists = root_exists = false;
            CHECK(request(&f, "0\n", 2) == 2 && !grant.armed && grant.used);
            CHECK(grant.writes[0] == 4 && grant.flushes[0] == 2 && grant.role == (enum shiba_ufs_gpt_repair_role)victim);
            CHECK(read_role(&f, role) == 2 && !strcmp(role, "0\n"));
            cases++;
        }
    }
    const struct { const char *value; size_t length; } invalid[] = {
        {"",0},{"1",1},{"primary\n\n",9},{"backup\n\n",8},{" PRIMARY",8},
        {"primary ",8},{"primary\t",8},{"primary\0",8},{"backup\0",7},{"0\0",2},
        {"0\nx",3},{"primary\0garbage",15},{"primary",SIZE_MAX},
    };
    for (unsigned i = 0; i < sizeof(invalid)/sizeof(invalid[0]); i++) {
        reset(&f, rollback);
        CHECK(request(&f, invalid[i].value, invalid[i].length) == -EINVAL);
        CHECK(!grant.used && !open_attempts && !arm_calls && !close_calls); cases++;
    }
    for (unsigned bad = 0; bad < (rollback ? 40 : 17); bad++) {
        reset(&f, rollback);
        switch (bad) {
        case 0: privileged = false; break;
        case 1: machine = "google,other"; break;
        case 2: f.node.path = "ufs@13200000"; break;
        case 3: f.node.compatible = "google,other-ufs"; break;
        case 4: f.sdev.lun = 1; break;
        case 5: f.sdev.sector_size = 512; break;
        case 6: f.host.dma_dev = NULL; break;
        case 7: data_exists = false; break;
        case 8: open_error = 34; break;
        case 9: f.disk.live = false; break;
        case 10: f.disk.ro = 0; break;
        case 11: f.disk.capacity--; break;
        case 12: f.data.partno = 33; break;
        case 13: f.data.bd_disk = &f.other; break;
        case 14: f.data.bd_meta_info = NULL; break;
        case 15: strcpy((char *)f.data_meta.volname, "wrong"); break;
        case 16: strcpy(f.data_meta.uuid, "00000000-0000-0000-0000-000000000000"); break;
        case 17: strcpy(f.data_meta.uuid, "not-a-uuid"); break;
        case 18: f.data.start--; break;
        case 19: f.data.size--; break;
        case 20: root_exists = false; f.disk.part_tbl.entry[35] = NULL; break;
        case 21: open_error = 35; break;
        case 22: f.root.partno = 34; break;
        case 23: f.root.bd_disk = &f.other; break;
        case 24: f.root.bd_meta_info = NULL; break;
        case 25: strcpy((char *)f.root_meta.volname, "other-root"); break;
        case 26: strcpy(f.root_meta.uuid, "00000000-0000-0000-0000-000000000000"); break;
        case 27: strcpy(f.root_meta.uuid, f.data_meta.uuid); break;
        case 28: strcpy(f.data_meta.uuid,"abcdefab-cdef-abcd-efab-cdefabcdefab");
                 strcpy(f.root_meta.uuid,"ABCDEFAB-CDEF-ABCD-EFAB-CDEFABCDEFAB"); break;
        case 29: f.root.start--; break;
        case 30: f.root.size++; break;
        case 31: scan_changes = 2; break;
        case 32: scan_changes = 3; break;
        case 33: scan_changes = 4; break;
        case 34: scan_changes = 5; break;
        case 35: memset(f.root_meta.volname, 'x', sizeof(f.root_meta.volname)); break;
        case 36: f.root_meta.uuid[36] = 'x'; break;
        case 37: f.data.size = 479891624; break;
        case 38: arm_error = 1; break;
        case 39: f.root.start = 10838528; break;
        }
        CHECK(request(&f, "primary", 7) < 0);
        CHECK(!grant.used && !data_file.refs && !root_file.refs); cases++;
    }
    reset(&f, false); scan_changes = 1;
    CHECK(request(&f, "primary", 7) < 0 && !grant.used); cases++;
    for (unsigned i = 0; i < 2; i++) {
        reset(&f, rollback);
        CHECK(request(&f, "0\n", i ? 2 : 1) == (i ? 2 : 1) && grant.used && !grant.armed);
        CHECK(!open_attempts && !arm_calls && close_calls == 1); cases++;
    }
    printf("{\"checks\":%u,\"cases\":%u,\"primary_on_expanded\":%s}\n", checks, cases,
           rollback ? "true" : "false");
    return 0;
}

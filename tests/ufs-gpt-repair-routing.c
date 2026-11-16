/* Kernel objects and DMA/host-state effects are modeled; actual C is included. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdarg.h>
#include <string.h>

struct device_node { const char *path, *compatible; };
struct device { struct device_node *of_node; };
struct ufs_hba { struct device *dev; bool busy; };
struct request { bool passthrough; };
struct scsi_device { uint64_t lun; unsigned sector_size; };
struct scsi_cmnd {
    const unsigned char *cmnd;
    unsigned cmd_len;
    int sc_data_direction;
    struct scsi_device *device;
    unsigned bytes;
    struct request request;
};
struct fake_lock { unsigned depth; };
static unsigned logs, sense_calls, done_calls, maps;
static const char *machine = "google,ZUMA SHIBA";
#define DEFINE_SPINLOCK(name) struct fake_lock name
#define spin_lock_irqsave(lock, flags) do { assert(!(lock)->depth); (flags) = 0; (lock)->depth++; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(flags); assert((lock)->depth == 1); (lock)->depth--; } while (0)
static void record_log(const char *format, ...) { (void)format; logs++; }
#define pr_info(...) record_log(__VA_ARGS__)
static bool of_machine_is_compatible(const char *value) { return !strcmp(machine, value); }
static bool of_device_is_compatible(const struct device_node *n, const char *value)
{ return n && !strcmp(n->compatible, value); }
static const char *of_node_full_name(const struct device_node *n) { return n->path; }
static bool blk_rq_is_passthrough(struct request *r) { return r->passthrough; }
#define scsi_cmd_to_rq(c) (&(c)->request)
#define scsi_bufflen(c) ((c)->bytes)
static bool ufshcd_shiba_prefix_write_allowed(struct ufs_hba *h, struct scsi_cmnd *c)
{ (void)h; (void)c; return false; }
static bool ufshcd_shiba_block_write_allowed(struct ufs_hba *h, struct scsi_cmnd *c)
{ (void)h; (void)c; return false; }
static bool ufshcd_shiba_extent_write_allowed(struct ufs_hba *h, struct scsi_cmnd *c)
{ (void)h; (void)c; return false; }
static bool ufshcd_shiba_root_write_allowed(struct ufs_hba *h, struct scsi_cmnd *c)
{ (void)h; (void)c; return false; }
static void scsi_build_sense(struct scsi_cmnd *c, int a, int b, int d, int e)
{ (void)c; assert(a == 0 && b == 7 && d == 0x27 && e == 0); sense_calls++; }
static void scsi_done(struct scsi_cmnd *c) { (void)c; done_calls++; }
#include "under-test.h"

static void cdb_write(unsigned char *cdb, uint64_t lba)
{
    memset(cdb, 0, 16);
    cdb[0] = WRITE_16;
    for (unsigned i = 0; i < 8; i++) cdb[9 - i] = (unsigned char)(lba >> (i * 8));
    cdb[13] = 1;
}

int main(void)
{
    struct device_node node = {"/shiba-ufs-handoff/ufs@13200000", "google,zumapro-ufs"};
    struct device dev = {.of_node = &node};
    struct ufs_hba hba = {.dev = &dev};
    struct scsi_device sdev = {.sector_size = 4096};
    unsigned char cdb[16];
    struct scsi_cmnd cmd = {.cmnd = cdb, .cmd_len = 16, .sc_data_direction = DMA_TO_DEVICE,
        .device = &sdev, .bytes = 4096, .request = {.passthrough = true}};
    cdb_write(cdb, 2);
#if HAVE_TRANSPORT
    assert(!!shiba_ufs_gpt_repair_profile_active() == IS_ENABLED(CONFIG_REPAIR_EXPECT_ACTIVE));
    if (!shiba_ufs_gpt_repair_profile_active()) {
        assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_PRIMARY) == -EOPNOTSUPP);
        assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_BACKUP) == -EOPNOTSUPP);
        assert(!shiba_gpt_repair_state.used && !shiba_gpt_repair_lock.depth);
        assert(!ufshcd_shiba_gpt_write_allowed(&hba, &cmd));
        assert(!ufshcd_shiba_gpt_repair_allowed(&hba, &cmd));
        assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_NONE) == 0);
        assert(shiba_gpt_repair_state.used && !shiba_gpt_repair_state.armed);
        assert(!logs && !maps);
        puts("{\"repair_routing\":\"inactive profile refused\",\"device_actions\":0}");
        return 0;
    }
    assert(!ufshcd_shiba_gpt_write_allowed(&hba, &cmd));
    assert(shiba_ufs_gpt_repair_get_role() == SHIBA_UFS_GPT_REPAIR_NONE);
    assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_PRIMARY) == 0);
    assert(shiba_ufs_gpt_repair_get_role() == SHIBA_UFS_GPT_REPAIR_PRIMARY);
    assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_BACKUP) == -EALREADY);
    assert(shiba_ufs_gpt_repair_set_role(3) == -EINVAL);
    for (unsigned bad = 0; bad < 7; bad++) {
        struct shiba_ufs_gpt_repair_state before = shiba_gpt_repair_state;
        switch (bad) {
        case 0: node.path = "/wrong/ufs@13200000"; break;
        case 1: node.compatible = "other"; break;
        case 2: sdev.lun = 1; break;
        case 3: sdev.sector_size = 512; break;
        case 4: cmd.bytes = 8192; break;
        case 5: cmd.request.passthrough = false; break;
        case 6: cdb[0] = 0x42; break;
        }
        sense_calls = done_calls = maps = 0;
        assert(queue_prefix(&hba, &cmd) == 0);
        assert(sense_calls == 1 && done_calls == 1 && !maps);
        assert(!memcmp(&before, &shiba_gpt_repair_state, sizeof(before)));
        node.path = "/shiba-ufs-handoff/ufs@13200000";
        node.compatible = "google,zumapro-ufs";
        sdev.lun = 0;
        sdev.sector_size = cmd.bytes = 4096;
        cmd.request.passthrough = true;
        cdb_write(cdb, 2);
    }
    /* Admission precedes HOST_BUSY: no DMA, but every dispatch is charged. */
    hba.busy = true;
    sense_calls = done_calls = maps = 0;
    for (unsigned i = 0; i < 4; i++) assert(queue_prefix(&hba, &cmd) == 1);
    assert(!maps && !sense_calls && !done_calls && logs == 4);
    assert(shiba_gpt_repair_state.writes[0] == 4);
    struct ufs_hba replacement = {.dev = &dev};
    assert(queue_prefix(&replacement, &cmd) == 0);
    assert(sense_calls == 1 && done_calls == 1 && !maps);
    assert(!shiba_gpt_repair_lock.depth);
    assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_NONE) == 0);
    assert(shiba_ufs_gpt_repair_get_role() == SHIBA_UFS_GPT_REPAIR_NONE);
    assert(shiba_gpt_repair_state.used && shiba_gpt_repair_state.role == SHIBA_UFS_GPT_REPAIR_PRIMARY);
    assert(shiba_gpt_repair_state.writes[0] == 4);
    assert(shiba_ufs_gpt_repair_set_role(SHIBA_UFS_GPT_REPAIR_BACKUP) == -EALREADY);
    assert(!ufshcd_shiba_gpt_repair_allowed(&replacement, &cmd));
    assert(!shiba_gpt_repair_lock.depth);
    puts("{\"repair_routing\":\"passed\",\"admission_before_modeled_HOST_BUSY\":true,\"device_actions\":0}");
#else
    assert(shiba_ufs_gpt_set_write(true) == 0);
    assert(queue_prefix(&hba, &cmd) == 0 && sense_calls == 1 && done_calls == 1 && !maps);
    int allowed = ufshcd_shiba_gpt_write_allowed(&hba, &cmd);
    printf("{\"actual_old_transport_first_primary_lba2_allowed\":%d}\n", allowed);
    fflush(stdout);
    assert(allowed && "role-directed pre-DMA binding is absent");
#endif
    return 0;
}

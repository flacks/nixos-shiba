/* Actual repair core and extracted kernel C; only public edge spans exist in RAM.
 * Locks, SCSI/kernel objects and synchronous I/O completion are modeled here.
 * A test reset represents a new kernel boot, never a production reset API.
 */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "../tools/shiba-ufs-gpt-repair-core.h"
#include "repair-pair.h"

typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define IS_BUILTIN(x) ((x) == 1)
#define DMA_TO_DEVICE 1
#define DMA_FROM_DEVICE 2
#define DMA_NONE 3
#define DMA_BIDIRECTIONAL 0
#define WRITE_16 0x8a
#define SYNCHRONIZE_CACHE 0x35

static unsigned held_locks, lock_entries, log_calls;
struct test_lock { unsigned depth; };
#define DEFINE_SPINLOCK(name) struct test_lock name
#define spin_lock_irqsave(lock, flags) do { \
    (flags) = 0; assert(!(lock)->depth && !held_locks); \
    (lock)->depth++; held_locks++; lock_entries++; \
} while (0)
#define spin_unlock_irqrestore(lock, flags) do { \
    (void)(flags); assert((lock)->depth == 1 && held_locks == 1); \
    (lock)->depth--; held_locks--; \
} while (0)
static void record_log(const char *format, ...)
{
    (void)format;
    assert(!held_locks);
    log_calls++;
}
#define pr_info(...) record_log(__VA_ARGS__)
struct device { bool matches; };
struct ufs_hba { struct device *dev; };
struct request { bool passthrough; };
struct scsi_device { u64 lun; unsigned sector_size; };
struct scsi_cmnd {
    const unsigned char *cmnd;
    unsigned cmd_len;
    int sc_data_direction;
    struct scsi_device *device;
    unsigned bytes;
    struct request request;
};
static bool shiba_ufs_controller_matches(const struct device *dev) { return dev->matches; }
static bool blk_rq_is_passthrough(const struct request *request) { return request->passthrough; }
static struct request *scsi_cmd_to_rq(struct scsi_cmnd *cmd) { return &cmd->request; }
static unsigned scsi_bufflen(const struct scsi_cmnd *cmd) { return cmd->bytes; }

/* This generated header contains complete, unmodified marked kernel regions. */
#include "kernel-policy-under-test.h"

#if TEST_LEGACY
#define POLICY_STATE shiba_gpt_state
#define POLICY_LOCK shiba_gpt_lock
#define POLICY_ALLOWED ufshcd_shiba_gpt_write_allowed
#else
#define POLICY_STATE shiba_gpt_repair_state
#define POLICY_LOCK shiba_gpt_repair_lock
#define POLICY_ALLOWED ufshcd_shiba_gpt_repair_allowed
#endif

enum boundary_fault {
    FAULT_NONE, FAULT_DATA_LBA, FAULT_SURVIVOR_LBA, FAULT_OTHER_ROLE,
    FAULT_WRITE_FLAGS, FAULT_LUN, FAULT_CONTROLLER, FAULT_PASSTHROUGH,
    FAULT_BLOCK_SIZE, FAULT_FLUSH_FLAGS
};

static int policy_set(unsigned role, int on)
{
#if TEST_LEGACY
    (void)role;
    return shiba_ufs_gpt_set_write(on);
#else
    return shiba_ufs_gpt_repair_set_role(on ? (enum shiba_ufs_gpt_repair_role)role :
                                       SHIBA_UFS_GPT_REPAIR_NONE);
#endif
}

static unsigned policy_role(void)
{
#if TEST_LEGACY
    return shiba_ufs_gpt_write_enabled() ? 1 : 0;
#else
    return shiba_ufs_gpt_repair_get_role();
#endif
}

struct model {
    unsigned char primary[GPT_PRIMARY_BYTES], backup[GPT_BACKUP_BYTES];
    unsigned char survivor[GPT_PRIMARY_BYTES];
    unsigned role, calls, writes, flushes, arms, closes, preflights;
    unsigned policy_calls, admissions, denials;
    uint64_t denied_lba;
    enum boundary_fault fault;
    unsigned fail_call, cancel_call;
    int failed, cancelled, partial_write, arm_error, close_error, close_ack_error;
};

static void survivor_unchanged(const struct model *m)
{
    assert(!memcmp(m->role == GPT_REPAIR_PRIMARY ? m->backup : m->primary,
                   m->survivor, m->role == GPT_REPAIR_PRIMARY ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES));
    assert(!held_locks && !POLICY_LOCK.depth);
}

static uint64_t cdb_lba(const unsigned char *cdb)
{
    uint64_t value = 0;
    for (unsigned i = 2; i < 10; i++) value = (value << 8) | cdb[i];
    return value;
}

static uint64_t victim_lba(const struct model *m, unsigned step)
{
    assert(step < 5);
    if (m->role == GPT_REPAIR_PRIMARY) return step < 4 ? 2 + step : 1;
    return step < 4 ? GPT_REPAIR_BACKUP_LBA + step : GPT_REPAIR_TOTAL_BLOCKS - 1;
}

static int stopped(void *context)
{
    struct model *m = context;
    survivor_unchanged(m);
    return m->cancelled;
}

static int ready(void *context)
{
    struct model *m = context;
    survivor_unchanged(m);
    assert(!m->failed && !m->cancelled);
    m->preflights++;
    return 1;
}

static int grant(void *context, enum gpt_repair_role role, int on)
{
    struct model *m = context;
    survivor_unchanged(m);
    assert((unsigned)role == m->role);
    if (on) {
        assert(!m->arms && !m->closes && m->calls == 4 && m->preflights == 2);
        m->arms++;
    } else {
        assert(m->arms == 1 && !m->closes);
        m->closes++;
    }
    unsigned latched = m->fault == FAULT_OTHER_ROLE ? 3 - (unsigned)role : (unsigned)role;
    int result = !on && m->close_error ? -1 : policy_set(latched, on);
    assert(policy_role() == (on || m->close_error ? latched : 0));
    survivor_unchanged(m);
    /* Simulate an acknowledgement error after the actual state took effect. */
    if ((on && m->arm_error) || (!on && m->close_ack_error)) return -1;
    return result;
}

static bool admitted(struct model *m, const unsigned char *cdb, unsigned length,
                     int direction, unsigned bytes)
{
    unsigned char candidate[16] = {0};
    memcpy(candidate, cdb, length);
    struct device dev = {.matches = true};
    struct ufs_hba hba = {.dev = &dev};
    struct scsi_device disk = {.lun = 0, .sector_size = 4096};
    struct scsi_cmnd cmd = {.cmnd = candidate, .cmd_len = length, .device = &disk,
        .sc_data_direction = direction == SG_DXFER_TO_DEV ? DMA_TO_DEVICE :
            direction == SG_DXFER_NONE ? DMA_NONE :
            direction == SG_DXFER_FROM_DEV ? DMA_FROM_DEVICE : DMA_BIDIRECTIONAL,
        .bytes = bytes, .request = {.passthrough = true}};
    /* Corrupt only the admission boundary, before any RAM data mutation. */
    if (m->calls == 5) {
        if (m->fault == FAULT_DATA_LBA || m->fault == FAULT_SURVIVOR_LBA) {
            uint64_t lba = m->fault == FAULT_DATA_LBA ? 6 :
                m->role == GPT_REPAIR_PRIMARY ? GPT_REPAIR_BACKUP_LBA : 2;
            for (unsigned i = 0; i < 8; i++) candidate[9 - i] = (unsigned char)(lba >> (8 * i));
        }
        if (m->fault == FAULT_WRITE_FLAGS) candidate[1] = 8;
        if (m->fault == FAULT_LUN) disk.lun = 1;
        if (m->fault == FAULT_CONTROLLER) dev.matches = false;
        if (m->fault == FAULT_PASSTHROUGH) cmd.request.passthrough = false;
        if (m->fault == FAULT_BLOCK_SIZE) disk.sector_size = 512;
    }
    if (m->fault == FAULT_FLUSH_FLAGS && m->calls == 6) candidate[1] = 2;
    unsigned char before[sizeof(POLICY_STATE)];
    memcpy(before, &POLICY_STATE, sizeof(before));
    m->policy_calls++;
    bool allowed = POLICY_ALLOWED(&hba, &cmd);
    if (allowed) m->admissions++;
    else {
        m->denials++;
        m->denied_lba = candidate[0] == WRITE_16 ? cdb_lba(candidate) : 0;
        assert(!memcmp(before, &POLICY_STATE, sizeof(before)));
    }
    assert(!held_locks);
#if TEST_IGNORE_DENIAL
    return true;
#else
    return allowed;
#endif
}

static int submit(void *context, const char *phase, const unsigned char *cdb,
                  unsigned length, int direction, void *data, unsigned bytes)
{
    struct model *m = context;
    unsigned char *media;
    unsigned offset;
    (void)phase;
    survivor_unchanged(m);
    assert(!m->failed && !m->cancelled && ++m->calls <= 26);
    if (cdb[0] == SYNCHRONIZE_CACHE) {
        assert(length == 10 && direction == SG_DXFER_NONE && !data && !bytes);
        for (unsigned i = 1; i < length; i++) assert(!cdb[i]);
        assert(m->calls == 6 + 4 * m->flushes && m->writes == m->flushes + 1);
        if (!admitted(m, cdb, length, direction, bytes)) goto denied;
        m->flushes++;
    } else {
        assert(length == 16 && data && !cdb[1] && !cdb[14] && !cdb[15]);
        assert((uintptr_t)data % 4096 == 0);
        uint64_t lba = cdb_lba(cdb);
        unsigned blocks = 0;
        for (unsigned i = 10; i < 14; i++) blocks = (blocks << 8) | cdb[i];
        assert(blocks && bytes == blocks * 4096);
        if (lba < 6) {
            assert(lba + blocks <= 6);
            media = m->primary; offset = (unsigned)lba * 4096;
        } else {
            assert(lba >= GPT_REPAIR_BACKUP_LBA && lba + blocks <= GPT_REPAIR_TOTAL_BLOCKS);
            media = m->backup; offset = (unsigned)(lba - GPT_REPAIR_BACKUP_LBA) * 4096;
        }
        if (cdb[0] == 0x88) {
            assert(direction == SG_DXFER_FROM_DEV);
            if (m->calls <= 4 || m->calls >= 25) {
                assert(lba == (m->calls % 2 ? 0 : GPT_REPAIR_BACKUP_LBA));
                assert(bytes == (m->calls % 2 ? GPT_PRIMARY_BYTES : GPT_BACKUP_BYTES));
            } else if ((m->calls - 7) % 4 == 0) {
                assert(lba == victim_lba(m, (m->calls - 7) / 4) && bytes == 4096);
            } else {
                assert((m->calls - 8) % 4 == 0);
                assert(lba == (m->role == GPT_REPAIR_PRIMARY ? GPT_REPAIR_BACKUP_LBA : 0));
                assert(bytes == (m->role == GPT_REPAIR_PRIMARY ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES));
            }
            if (m->fail_call != m->calls) memcpy(data, media + offset, bytes);
        } else {
            assert(cdb[0] == WRITE_16 && direction == SG_DXFER_TO_DEV && bytes == 4096);
            assert(m->calls == 5 + 4 * m->writes && lba == victim_lba(m, m->writes));
            assert(!memcmp(data, (m->role == GPT_REPAIR_PRIMARY ? base_primary : base_backup) + offset, bytes));
            if (!admitted(m, cdb, length, direction, bytes)) goto denied;
            m->writes++;
            if (m->fail_call != m->calls) memcpy(media + offset, data, bytes);
            else if (m->partial_write) memcpy(media + offset, data, bytes / 2);
        }
    }
    if (m->fail_call == m->calls) goto denied;
    if (m->cancel_call == m->calls) m->cancelled = 1;
    survivor_unchanged(m);
    return 0;
denied:
    m->failed = 1;
    survivor_unchanged(m);
    return -1;
}

static void reset(struct model *m, unsigned role)
{
    assert(!held_locks && !POLICY_LOCK.depth);
    memset(&POLICY_STATE, 0, sizeof(POLICY_STATE));
    lock_entries = log_calls = 0;
    memset(m, 0, sizeof(*m));
    m->role = role;
    memcpy(m->primary, base_primary, GPT_PRIMARY_BYTES);
    memcpy(m->backup, base_backup, GPT_BACKUP_BYTES);
    /* Public declared table damage, with an intact exact original survivor. */
    (role == GPT_REPAIR_PRIMARY ? m->primary + 8192 : m->backup)[0] ^= 1;
    memcpy(m->survivor, role == GPT_REPAIR_PRIMARY ? m->backup : m->primary,
           role == GPT_REPAIR_PRIMARY ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES);
}

static struct gpt_repair_result run(struct model *m)
{
    struct gpt_repair_archive archive = {.primary = base_primary, .primary_bytes = GPT_PRIMARY_BYTES,
        .backup = base_backup, .backup_bytes = GPT_BACKUP_BYTES};
    memcpy(archive.primary_sha256, primary_sha256, 32);
    memcpy(archive.backup_sha256, backup_sha256, 32);
    struct gpt_repair_transport transport = {.io = {.submit = submit, .can_begin = ready,
        .stop_requested = stopped, .context = m}, .set_repair_grant = grant};
    struct gpt_repair_result result;
    gpt_repair_transaction(&transport, m->role, &archive, &result);
    survivor_unchanged(m);
    assert(result.archives_valid && result.stable_pair && result.io.grant_attempted);
    assert(m->arms == 1 && m->closes == 1 && POLICY_STATE.used);
    assert(result.io.grant_closed == !(m->close_error || m->close_ack_error));
    assert(!!policy_role() == !!m->close_error);
    assert(log_calls == m->admissions && m->policy_calls == m->admissions + m->denials);
    return result;
}

static void success(struct model *m, const struct gpt_repair_result *result)
{
    assert(result->io.accepted);
    assert(m->calls == 26 && m->writes == 5 && m->flushes == 5 && m->policy_calls == 10);
    assert(m->admissions == 10 && !m->denials && log_calls == 10 && lock_entries);
    assert(result->io.completed_steps == 5 && result->io.read_calls == 16 && result->io.final_matches);
    assert(!result->io.needs_recovery && !result->quarantine_required);
    assert(!memcmp(m->primary, base_primary, GPT_PRIMARY_BYTES));
    assert(!memcmp(m->backup, base_backup, GPT_BACKUP_BYTES));
#if !TEST_LEGACY
    assert(POLICY_STATE.role == (enum shiba_ufs_gpt_repair_role)m->role && POLICY_STATE.step == 4);
    for (unsigned i = 0; i < 5; i++) assert(POLICY_STATE.writes[i] == 1 && POLICY_STATE.flushes[i] == 1);
    unsigned char before[sizeof(POLICY_STATE)];
    memcpy(before, &POLICY_STATE, sizeof(before));
    assert(policy_set(3 - m->role, 1) == -EALREADY);
    assert(!memcmp(before, &POLICY_STATE, sizeof(before)));
    assert(!policy_set(m->role, 0));
    assert(!memcmp(before, &POLICY_STATE, sizeof(before)));
#endif
}

#if !TEST_LEGACY
static void refused(const struct model *m, const struct gpt_repair_result *result)
{
    survivor_unchanged(m);
    assert(!result->io.accepted && result->io.needs_recovery && result->quarantine_required);
    assert(!policy_role() || m->close_error);
    assert(policy_set(m->role, 1) == -EALREADY);
}
#endif

static void print_success(const struct model *m, const struct gpt_repair_result *result)
{
    printf("{\"role\":%u,\"accepted\":%d,"
           "\"commands\":%u,\"writes\":%u,\"flushes\":%u,\"policy_calls\":%u,"
           "\"denials\":%u,\"denied_lba\":%llu}\n", m->role, result->io.accepted,
           m->calls, m->writes, m->flushes, m->policy_calls, m->denials,
           (unsigned long long)m->denied_lba);
}

int main(void)
{
    struct model m;
    unsigned cases = 0;
    setvbuf(stdout, NULL, _IONBF, 0);
    reset(&m, GPT_REPAIR_PRIMARY);
    struct gpt_repair_result result = run(&m);
    print_success(&m, &result);
    if (!result.io.accepted) {
        fputs("Expected the actual repair core to complete primary repair through kernel admission.\n", stderr);
        return 1;
    }
    success(&m, &result);
    cases++;
#if !TEST_LEGACY
    reset(&m, GPT_REPAIR_BACKUP);
    result = run(&m);
    success(&m, &result);
    print_success(&m, &result);
    cases++;
    for (unsigned role = GPT_REPAIR_PRIMARY; role <= GPT_REPAIR_BACKUP; role++) {
        for (enum boundary_fault fault = FAULT_DATA_LBA; fault <= FAULT_FLUSH_FLAGS; fault++) {
            reset(&m, role);
            unsigned char primary_before[GPT_PRIMARY_BYTES], backup_before[GPT_BACKUP_BYTES];
            memcpy(primary_before, m.primary, sizeof(primary_before));
            memcpy(backup_before, m.backup, sizeof(backup_before));
            m.fault = fault;
            result = run(&m);
            refused(&m, &result);
            assert(m.denials == 1);
            assert(m.calls == (fault == FAULT_FLUSH_FLAGS ? 6U : 5U));
            assert(m.writes == (fault == FAULT_FLUSH_FLAGS ? 1U : 0U) && !m.flushes);
            if (fault != FAULT_FLUSH_FLAGS) {
                assert(!memcmp(primary_before, m.primary, sizeof(primary_before)));
                assert(!memcmp(backup_before, m.backup, sizeof(backup_before)));
                assert(!m.admissions);
            }
            cases++;
        }
        /* First and final step: write, flush, victim/survivor readback; then
         * both final comparisons. Admissions cannot prove completion. */
        static const unsigned boundaries[] = {5, 6, 7, 8, 21, 22, 25, 26};
        for (unsigned i = 0; i < sizeof(boundaries) / sizeof(boundaries[0]); i++) {
            reset(&m, role);
            m.fail_call = boundaries[i];
            result = run(&m);
            refused(&m, &result);
            assert(m.calls == boundaries[i] && m.failed && !m.denials);
            cases++;

            reset(&m, role);
            m.cancel_call = boundaries[i];
            result = run(&m);
            refused(&m, &result);
            assert(m.calls == boundaries[i] && result.io.interrupted && !m.denials);
            cases++;
        }
        reset(&m, role);
        m.fail_call = 5; m.partial_write = 1;
        unsigned char *first = role == GPT_REPAIR_PRIMARY ? m.primary + 8192 : m.backup;
        unsigned char original = role == GPT_REPAIR_PRIMARY ? base_primary[8192] : base_backup[0];
        unsigned char before = *first;
        assert(before == (unsigned char)(original ^ 1));
        result = run(&m);
        refused(&m, &result);
        assert(m.calls == 5 && m.writes == 1 && !m.flushes && m.admissions == 1);
        assert(*first == original && *first != before);
        cases++;

        reset(&m, role);
        m.arm_error = 1;
        result = run(&m);
        refused(&m, &result);
        assert(m.calls == 4 && !result.io.granted && !m.policy_calls && result.io.grant_closed);
        cases++;

        for (unsigned acknowledged = 0; acknowledged < 2; acknowledged++) {
            reset(&m, role);
            m.close_error = !acknowledged; m.close_ack_error = acknowledged;
            result = run(&m);
            refused(&m, &result);
            assert(m.calls == 26 && result.io.final_matches && !result.io.grant_closed);
            assert(m.admissions == 10 && !m.denials);
            /* Harness retirement only: production core never retries close. */
            assert(!policy_set(role, 0) && !policy_role());
            cases++;
        }
    }
#endif
    printf("{\"integration_model\":\"passed\",\"cases\":%u,\"device_actions\":0}\n", cases);
    return 0;
}

/* Exercise the checked forward transaction against disposable GPT spans. */
#include <assert.h>
#include <stdio.h>
#include "forward-policy.h"
#include "../tools/shiba-ufs-gpt-forward-core.h"

#define PAIR_BYTES (GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES)

static unsigned char original[PAIR_BYTES], proposed[PAIR_BYTES], different_crc[PAIR_BYTES];
static struct gpt_repair_archive original_archive, proposed_archive;

static const struct {
    uint64_t lba;
    unsigned int offset;
} writes[] = {
#ifdef GPT_FORWARD_PRIMARY_HEADER_PILOT
    {1, 4096},
#else
    {62436351, PAIR_BYTES - 4096}, {1, 4096},
    {62436348, GPT_PRIMARY_BYTES + 4096}, {3, 12288},
#endif
};

enum { STEPS = sizeof(writes) / sizeof(writes[0]), COMMANDS = 4 + 4 * STEPS };

struct model {
    unsigned char live[PAIR_BYTES];
    struct shiba_ufs_gpt_state policy;
    unsigned int calls, preflights, arms, closes, writes, flushes, reads;
    unsigned int fail_at, corrupt_at, stop_at, reject_preflight;
    int stopped, lose_arm_reply, lose_close_reply;
};

static int stopped(void *context)
{
    return ((struct model *)context)->stopped;
}

static int ready(void *context)
{
    struct model *m = context;
    assert(!m->policy.armed);
    return ++m->preflights != m->reject_preflight;
}

static int grant(void *context, int enabled)
{
    struct model *m = context;
    if (enabled) {
        assert(m->calls == 4 && m->preflights == 2 && !m->arms && !m->closes);
        m->arms++;
        assert(shiba_ufs_gpt_arm_state(&m->policy));
        return m->lose_arm_reply ? -1 : 0;
    }
    assert(m->arms == 1 && !m->closes);
    m->closes++;
    shiba_ufs_gpt_close_state(&m->policy);
    assert(!shiba_ufs_gpt_arm_state(&m->policy));
    return m->lose_close_reply ? -1 : 0;
}

static int submit(void *context, const char *phase, const unsigned char *cdb,
                  unsigned int length, int direction, void *buffer, unsigned int bytes)
{
    struct model *m = context;
    uint64_t lba = 0;

    (void)phase;
    assert(!m->stopped && !m->closes && ++m->calls <= COMMANDS);
    if (direction != SG_DXFER_FROM_DEV &&
        !shiba_ufs_gpt_command_allowed(&m->policy, cdb, length,
                direction == SG_DXFER_TO_DEV ? DMA_TO_DEVICE : DMA_NONE,
                0, 4096, bytes, true, true))
        return -1;

    if (cdb[0] == 0x35) {
        assert((m->calls - 6) % 4 == 0 && length == 10 && direction == SG_DXFER_NONE &&
               !buffer && !bytes);
        assert(++m->flushes == m->writes);
    } else {
        assert(length == 16 && buffer && !cdb[1] && !cdb[10] && !cdb[11] &&
               !cdb[12] && cdb[13] == bytes / 4096 && !cdb[14] && !cdb[15]);
        for (unsigned int i = 2; i < 10; i++)
            lba = lba * 256 + cdb[i];
        if (cdb[0] == 0x8a) {
            assert(m->calls == 5 + 4 * m->writes && direction == SG_DXFER_TO_DEV &&
                   m->writes < STEPS && bytes == 4096 && lba == writes[m->writes].lba);
            const unsigned int step = m->writes++;
            const unsigned int offset = writes[step].offset;
            const unsigned int partial = step < 2 ? 83 : 235;
            assert(!memcmp(buffer, proposed + offset, bytes));
            /* A failed command can have transferred part of the payload. */
            memcpy(m->live + offset, buffer, m->calls == m->fail_at ? partial : bytes);
        } else {
            assert(cdb[0] == 0x88 && direction == SG_DXFER_FROM_DEV);
            const int backup = m->reads++ % 2;
            assert(lba == (backup ? 62436347 : 0));
            assert(bytes == (backup ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES));
            memcpy(buffer, m->live + (backup ? GPT_PRIMARY_BYTES : 0), bytes);
            if (m->calls == m->corrupt_at)
                ((unsigned char *)buffer)[0] ^= 1;
        }
    }
    if (m->calls == m->stop_at)
        m->stopped = 1;
    return m->calls == m->fail_at ? -1 : 0;
}

static struct gpt_repair_archive archive(const unsigned char *pair)
{
    struct gpt_repair_archive a = {
        .primary = pair, .primary_bytes = GPT_PRIMARY_BYTES,
        .backup = pair + GPT_PRIMARY_BYTES, .backup_bytes = GPT_BACKUP_BYTES,
    };
    unsigned int count;
    assert(EVP_Digest(a.primary, a.primary_bytes, a.primary_sha256,
                      &count, EVP_sha256(), NULL) == 1 && count == 32);
    assert(EVP_Digest(a.backup, a.backup_bytes, a.backup_sha256,
                      &count, EVP_sha256(), NULL) == 1 && count == 32);
    return a;
}

static struct gpt_result run(struct model *m, const struct gpt_repair_archive *target)
{
    const struct gpt_transport transport = {
        .context = m, .can_begin = ready, .set_grant = grant,
        .stop_requested = stopped, .submit = submit,
    };
    struct gpt_result r;
    memcpy(m->live, original, sizeof(m->live));
    gpt_forward_transaction(&transport, &original_archive, target, &r);
    assert(!m->policy.armed && m->arms == m->closes);
    return r;
}

#ifdef GPT_FORWARD_PRIMARY_HEADER_PILOT
static void primary_header_policy(void)
{
    static const uint64_t other_blocks[] = {0, 2, 3, 62436348, 62436351};
    struct shiba_ufs_gpt_state state = {0};
    unsigned char write[16] = {WRITE_16}, flush[10] = {SYNCHRONIZE_CACHE};

    write[13] = 1;
    assert(shiba_ufs_gpt_arm_state(&state));
    assert(!shiba_ufs_gpt_command_allowed(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true));
    for (unsigned int i = 0; i < sizeof(other_blocks) / sizeof(other_blocks[0]); i++) {
        for (unsigned int j = 0; j < 8; j++)
            write[9 - j] = (unsigned char)(other_blocks[i] >> (j * 8));
        if (shiba_ufs_gpt_command_allowed(&state, write, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true)) {
            fprintf(stderr, "Primary-header policy admitted another LBA\n");
            abort();
        }
    }
    memset(write + 2, 0, 8);
    write[9] = 1;
    for (unsigned int retry = 0; retry < 4; retry++)
        assert(shiba_ufs_gpt_command_allowed(&state, write, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true));
    assert(!shiba_ufs_gpt_command_allowed(&state, write, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true));
    for (unsigned int retry = 0; retry < 4; retry++)
        assert(shiba_ufs_gpt_command_allowed(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true));
    assert(!shiba_ufs_gpt_command_allowed(&state, flush, 10, DMA_NONE, 0, 4096, 0, true, true));
    assert(!shiba_ufs_gpt_command_allowed(&state, write, 16, DMA_TO_DEVICE, 0, 4096, 4096, true, true));
    shiba_ufs_gpt_close_state(&state);
    assert(!shiba_ufs_gpt_arm_state(&state));
}
#endif

int main(void)
{
#ifdef GPT_FORWARD_PRIMARY_HEADER_PILOT
    primary_header_policy();
#endif
    assert(fread(original, 1, PAIR_BYTES, stdin) == PAIR_BYTES);
    assert(fread(proposed, 1, PAIR_BYTES, stdin) == PAIR_BYTES);
    assert(fread(different_crc, 1, PAIR_BYTES, stdin) == PAIR_BYTES && getchar() == EOF && !ferror(stdin));
    original_archive = archive(original);
    proposed_archive = archive(proposed);

    struct model m = {0};
    struct gpt_result r = run(&m, &proposed_archive);
    if (!r.accepted)
        fprintf(stderr, "Expected header-first transaction, stopped at %s\n", r.gate);
    assert(r.accepted && r.completed_steps == STEPS && r.final_matches &&
           r.grant_closed && !r.needs_recovery);
    assert(m.calls == COMMANDS && m.reads == 4 + 2 * STEPS &&
           m.writes == STEPS && m.flushes == STEPS && m.arms == 1);
    unsigned char expected[PAIR_BYTES];
    memcpy(expected, original, sizeof(expected));
    for (unsigned int i = 0; i < STEPS; i++)
        memcpy(expected + writes[i].offset, proposed + writes[i].offset, GPT_BLOCK_BYTES);
    assert(!memcmp(m.live, expected, sizeof(expected)));
#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
    const unsigned int checksum = 4096 + 16;
    for (unsigned int i = 0; i < sizeof(expected); i++)
        assert((m.live[i] ^ original[i]) == (i == checksum ? 1 : 0));
#endif

    for (unsigned int i = 1; i <= COMMANDS; i++) {
        m = (struct model){.fail_at = i};
        r = run(&m, &proposed_archive);
        assert(!r.accepted && m.calls == i && r.needs_recovery == (m.writes != 0));
        m = (struct model){.stop_at = i};
        r = run(&m, &proposed_archive);
        assert(!r.accepted && r.interrupted && m.calls == i && r.needs_recovery == (m.writes != 0));
        if (i <= 4 || (i - 1) % 4 >= 2) {
            m = (struct model){.corrupt_at = i};
            r = run(&m, &proposed_archive);
            assert(!r.accepted && m.calls == i && r.needs_recovery == (m.writes != 0));
        }
    }
    for (unsigned int i = 1; i <= 2; i++) {
        m = (struct model){.reject_preflight = i};
        r = run(&m, &proposed_archive);
        assert(!r.accepted && m.calls == 4 * (i - 1) && !m.arms && !m.writes);
    }
    m = (struct model){.lose_arm_reply = 1};
    r = run(&m, &proposed_archive);
    assert(!r.accepted && m.calls == 4 && m.arms == 1 && r.grant_closed && !m.writes);
    m = (struct model){.lose_close_reply = 1};
    r = run(&m, &proposed_archive);
    assert(!r.accepted && r.final_matches && r.needs_recovery && !r.grant_closed);

    struct gpt_repair_archive mismatch = archive(different_crc);
    assert(gpt_rollback_expansion_valid(original, different_crc));
    m = (struct model){0};
    r = run(&m, &mismatch);
    assert(!r.accepted && !m.calls && !m.arms && !m.preflights);

#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
    /* Authentic archives with different contents must still fail before I/O. */
    unsigned char refused[PAIR_BYTES];
    for (unsigned int i = 0; i < 3; i++) {
        memcpy(refused, proposed, sizeof(refused));
        if (i == 0)
            refused[checksum] = original[checksum];
        else if (i == 1)
            refused[checksum] ^= 2;
        else
            refused[GPT_PRIMARY_BYTES + 16] ^= 1;
        struct gpt_repair_archive variant = archive(refused);
        m = (struct model){0};
        r = run(&m, &variant);
        assert(!r.accepted && !m.calls && !m.arms && !m.preflights);
    }
#endif

    struct gpt_repair_archive wrong_hash = proposed_archive;
    wrong_hash.backup_sha256[31] ^= 1;
    m = (struct model){0};
    r = run(&m, &wrong_hash);
    assert(!r.accepted && !m.calls && !m.arms && !m.preflights);

#ifdef GPT_FORWARD_PRIMARY_CRC_PILOT
    const unsigned int crc_refusals = 3;
#else
    const unsigned int crc_refusals = 0;
#endif
    printf("{\"passed\":true,\"completed_steps\":%u,\"commands\":%u,\"fault_cases\":%u}\n",
           (unsigned)STEPS, (unsigned)COMMANDS, 2U * COMMANDS + 4U + 2U * STEPS + 6U + crc_refusals);
    return 0;
}

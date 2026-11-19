/* Actual transaction against bounded RAM spans and synchronous modeled I/O. */
#include <assert.h>
#include <stdio.h>
#ifdef TEST_KERNEL_ADMISSION
#include "rollback-policy-under-test.h"
#endif
#ifdef TEST_ORIGINAL_REPAIR
#include "../tools/shiba-ufs-gpt-repair-core.h"
struct gpt_rollback_result {
    struct gpt_result io;
    enum gpt_repair_role role;
    int archives_valid, stable_pair, pair_restored, quarantine_required;
};

static void gpt_rollback_transaction(const struct gpt_repair_transport *transport,
        enum gpt_repair_role role, const struct gpt_repair_archive *original,
        const struct gpt_repair_archive *proposed, struct gpt_rollback_result *result)
{
    struct gpt_repair_result legacy;
    (void)proposed;
    gpt_repair_transaction(transport, role, original, &legacy);
    result->io = legacy.io;
}
#else
#include "../tools/shiba-ufs-gpt-rollback-core.h"
#endif

#define PAIR_BYTES (GPT_PRIMARY_BYTES + GPT_BACKUP_BYTES)
static unsigned char original[PAIR_BYTES], proposed[PAIR_BYTES];
static struct gpt_repair_archive original_archive, proposed_archive;

/* Indexed independently from the implementation under test. */
static const uint64_t lbas[2][2] = {{3, 1}, {62436348, 62436351}};
static const size_t offsets[2][2] = {{3 * 4096, 4096},
                                    {GPT_PRIMARY_BYTES + 4096, PAIR_BYTES - 4096}};

struct model {
    unsigned char *live;
    const unsigned char *peer;
    enum gpt_repair_role role;
    unsigned calls, preflights, writes, flushes, arms, closes;
    unsigned fail_at, cancel_after, corrupt_at;
    int armed, stop, arm_fail, close_fail;
#ifdef TEST_KERNEL_ADMISSION
    struct shiba_ufs_gpt_repair_state kernel;
#endif
};

static void check_peer(const struct model *model)
{
    size_t offset = model->role == GPT_REPAIR_PRIMARY ? GPT_PRIMARY_BYTES : 0;
    size_t bytes = model->role == GPT_REPAIR_PRIMARY ? GPT_BACKUP_BYTES : GPT_PRIMARY_BYTES;
    assert(!memcmp(model->live + offset, model->peer, bytes));
}

static int stopped(void *context)
{
    return ((struct model *)context)->stop;
}

static int ready(void *context)
{
    struct model *model = context;
    assert(!model->armed);
    model->preflights++;
    return 1;
}

static int grant(void *context, enum gpt_repair_role role, int enabled)
{
    struct model *model = context;
    assert(role == model->role);
    check_peer(model);
    if (!enabled) {
        assert(model->arms == 1 && !model->closes);
        model->closes++;
        model->armed = 0;
#ifdef TEST_KERNEL_ADMISSION
        shiba_ufs_gpt_repair_close_state(&model->kernel);
        assert(!shiba_ufs_gpt_repair_arm_state(&model->kernel, SHIBA_UFS_GPT_REPAIR_PRIMARY));
#endif
        return model->close_fail ? -1 : 0;
    }
    assert(!model->arms && !model->armed && model->preflights == 2 && model->calls == 4);
    model->arms++;
    model->armed = 1;
#ifdef TEST_KERNEL_ADMISSION
    assert(shiba_ufs_gpt_repair_arm_state(
        &model->kernel, role == GPT_REPAIR_PRIMARY ? SHIBA_UFS_GPT_REPAIR_PRIMARY :
                                                     SHIBA_UFS_GPT_REPAIR_BACKUP));
#endif
    return model->arm_fail ? -1 : 0;
}

static int submit(void *context, const char *label, const unsigned char *cdb,
                  unsigned length, int direction, void *data, unsigned size)
{
    struct model *model = context;
    uint64_t lba = 0;
    unsigned role_index = (unsigned)model->role - 1;
    unsigned step = model->writes;

    (void)label;
    assert(!model->stop && !model->closes && ++model->calls <= 14);
    check_peer(model);
#ifdef TEST_KERNEL_ADMISSION
    if (direction != SG_DXFER_FROM_DEV)
        assert(shiba_ufs_gpt_repair_command_allowed(
            &model->kernel, cdb, length,
            direction == SG_DXFER_TO_DEV ? DMA_TO_DEVICE : DMA_NONE,
            0, 4096, size, true, true));
#endif
    if (cdb[0] == 0x35) {
        assert(length == 10 && direction == SG_DXFER_NONE && !data && !size);
        assert(model->armed && model->writes == model->flushes + 1);
        for (unsigned i = 1; i < length; i++)
            assert(cdb[i] == 0);
        model->flushes++;
    } else {
        assert(length == 16 && !cdb[1] && !cdb[10] && !cdb[11] &&
               !cdb[12] && cdb[13] == size / 4096 && !cdb[14] && !cdb[15]);
        for (unsigned i = 2; i < 10; i++)
            lba = lba * 256 + cdb[i];
        if (cdb[0] == 0x8a) {
            assert(model->armed && direction == SG_DXFER_TO_DEV && size == 4096);
            assert(step == model->flushes && step < 2 && lba == lbas[role_index][step]);
            size_t offset = offsets[role_index][step];
            assert(!memcmp(data, original + offset, size));
            model->writes++;
            /* An error can follow an effective or partially effective write. */
            size_t transferred = model->calls == model->fail_at ? (step == 0 ? 235 : 55) : size;
            memcpy(model->live + offset, data, transferred);
        } else {
            assert(cdb[0] == 0x88 && direction == SG_DXFER_FROM_DEV);
            if (lba == 0) {
                assert(size == GPT_PRIMARY_BYTES);
                memcpy(data, model->live, size);
            } else if (lba == 62436347) {
                assert(size == GPT_BACKUP_BYTES);
                memcpy(data, model->live + GPT_PRIMARY_BYTES, size);
            } else {
                assert(model->armed && size == 4096 && step > 0 && step == model->flushes &&
                       lba == lbas[role_index][step - 1]);
                memcpy(data, model->live + offsets[role_index][step - 1], size);
            }
            if (model->calls == model->corrupt_at)
                ((unsigned char *)data)[0] ^= 1;
        }
    }
    check_peer(model);
    if (model->calls == model->cancel_after)
        model->stop = 1;
    return model->calls == model->fail_at ? -1 : 0;
}

static struct gpt_repair_archive make_archive(const unsigned char *pair)
{
    struct gpt_repair_archive archive = {
        .primary = pair, .primary_bytes = GPT_PRIMARY_BYTES,
        .backup = pair + GPT_PRIMARY_BYTES, .backup_bytes = GPT_BACKUP_BYTES,
    };
    unsigned digest_size;
    assert(EVP_Digest(archive.primary, archive.primary_bytes, archive.primary_sha256,
                      &digest_size, EVP_sha256(), NULL) == 1 && digest_size == 32);
    assert(EVP_Digest(archive.backup, archive.backup_bytes, archive.backup_sha256,
                      &digest_size, EVP_sha256(), NULL) == 1 && digest_size == 32);
    return archive;
}

static struct gpt_rollback_result run(struct model *model, const struct gpt_repair_archive *target)
{
    struct gpt_repair_transport transport = {
        .io = {.context = model, .submit = submit, .can_begin = ready, .stop_requested = stopped},
        .set_repair_grant = grant,
    };
    struct gpt_rollback_result result = {0};
    unsigned char peer[GPT_PRIMARY_BYTES];
    if (model->role == GPT_REPAIR_PRIMARY)
        memcpy(peer, model->live + GPT_PRIMARY_BYTES, GPT_BACKUP_BYTES);
    else
        memcpy(peer, model->live, GPT_PRIMARY_BYTES);
    model->peer = peer;
    gpt_rollback_transaction(&transport, model->role, &original_archive, target, &result);
    check_peer(model);
    assert(!model->armed && model->arms == model->closes);
    model->peer = NULL;
    return result;
}

static void accepted_pass(unsigned char *live, enum gpt_repair_role role, int no_op)
{
    struct model model = {.live = live, .role = role};
    struct gpt_rollback_result result = run(&model, &proposed_archive);
    if (!result.io.accepted)
        fprintf(stderr, "Expected rollback for role %d at %s\n", role, result.io.gate);
    assert(result.io.accepted && result.quarantine_required && result.archives_valid && result.stable_pair);
    assert(result.pair_restored == !memcmp(live, original, PAIR_BYTES));
    assert(result.io.needs_recovery == !result.pair_restored);
    assert(model.calls == (no_op ? 4 : 14) && model.writes == (no_op ? 0 : 2) &&
           model.flushes == model.writes && model.arms == !no_op);
}

static void final_pair(const unsigned char *state, enum gpt_repair_role first)
{
    unsigned char live[PAIR_BYTES];
    memcpy(live, state, sizeof(live));
    if (!memcmp(live, original, PAIR_BYTES)) {
        accepted_pass(live, GPT_REPAIR_PRIMARY, 1);
        return;
    }
    accepted_pass(live, first, 0);
    if (memcmp(live, original, GPT_PRIMARY_BYTES))
        accepted_pass(live, GPT_REPAIR_PRIMARY, 0);
    if (memcmp(live + GPT_PRIMARY_BYTES, original + GPT_PRIMARY_BYTES, GPT_BACKUP_BYTES))
        accepted_pass(live, GPT_REPAIR_BACKUP, 0);
    assert(!memcmp(live, original, PAIR_BYTES));
}

static unsigned interruption_matrix(int widen_first)
{
    struct forward_write {
        size_t offset;
        enum gpt_repair_role torn_victim, complete_victim;
    };
    static const struct forward_write table_first[] = {
        {GPT_PRIMARY_BYTES + 4096, GPT_REPAIR_BACKUP, GPT_REPAIR_BACKUP},
        {PAIR_BYTES - 4096, GPT_REPAIR_BACKUP, GPT_REPAIR_BACKUP},
        {12288, GPT_REPAIR_PRIMARY, GPT_REPAIR_PRIMARY},
        {4096, GPT_REPAIR_PRIMARY, GPT_REPAIR_PRIMARY},
    };
    static const struct forward_write header_first[] = {
        {PAIR_BYTES - 4096, GPT_REPAIR_BACKUP, GPT_REPAIR_BACKUP},
        {4096, GPT_REPAIR_PRIMARY, GPT_REPAIR_PRIMARY},
        {GPT_PRIMARY_BYTES + 4096, GPT_REPAIR_BACKUP, GPT_REPAIR_PRIMARY},
        {12288, GPT_REPAIR_PRIMARY, GPT_REPAIR_PRIMARY},
    };
    const struct forward_write *sequence = widen_first ? header_first : table_first;
    unsigned char checkpoint[PAIR_BYTES], interrupted[PAIR_BYTES];
    unsigned cases = 1;
    memcpy(checkpoint, original, PAIR_BYTES);
    final_pair(checkpoint, GPT_REPAIR_PRIMARY);
    if (widen_first) {
        memcpy(interrupted, original, PAIR_BYTES);
        memcpy(interrupted + 4096, proposed + 4096, 4096);
        final_pair(interrupted, GPT_REPAIR_PRIMARY);
        cases++;
    }
    for (unsigned write = 0; write < 4; write++) {
        size_t offset = sequence[write].offset;
        for (unsigned split = 1; split < 4096; split++) {
            if (original[offset + split - 1] == proposed[offset + split - 1])
                continue;
            for (int suffix = 0; suffix < 2; suffix++) {
                size_t start = suffix ? split : 0, size = suffix ? 4096 - split : split;
                memcpy(interrupted, checkpoint, PAIR_BYTES);
                memcpy(interrupted + offset + start, proposed + offset + start, size);
                if (!memcmp(interrupted + offset, original + offset, 4096) ||
                    !memcmp(interrupted + offset, proposed + offset, 4096))
                    continue;
                final_pair(interrupted, sequence[write].torn_victim);
                cases++;
            }
        }
        memcpy(interrupted, checkpoint, PAIR_BYTES);
        memset(interrupted + offset, 0, 4096);
        final_pair(interrupted, sequence[write].torn_victim);
        cases++;
        memcpy(checkpoint + offset, proposed + offset, 4096);
        final_pair(checkpoint, sequence[write].complete_victim);
        cases++;
    }
    return cases;
}

static void first_failure_state(unsigned char *live)
{
    memcpy(live, original, GPT_PRIMARY_BYTES);
    memcpy(live + 12288, proposed + 12288, 4096);
    memcpy(live + GPT_PRIMARY_BYTES, proposed + GPT_PRIMARY_BYTES, GPT_BACKUP_BYTES);
}

static void refusal_and_retirement(void)
{
    unsigned char live[PAIR_BYTES], invalid[PAIR_BYTES];
    struct gpt_rollback_result result;
    for (unsigned stop = 1; stop <= 14; stop++) {
        first_failure_state(live);
        struct model error = {.live = live, .role = GPT_REPAIR_PRIMARY, .fail_at = stop};
        result = run(&error, &proposed_archive);
        assert(!result.io.accepted && result.quarantine_required && result.io.needs_recovery);
        assert(error.calls == stop);
        first_failure_state(live);
        struct model cancelled = {.live = live, .role = GPT_REPAIR_PRIMARY, .cancel_after = stop};
        result = run(&cancelled, &proposed_archive);
        assert(!result.io.accepted && result.io.interrupted && cancelled.calls == stop);
    }
    for (unsigned read = 3; read <= 14; read++) {
        if (read == 5 || read == 6 || read == 9 || read == 10)
            continue;
        first_failure_state(live);
        struct model wrong_read = {.live = live, .role = GPT_REPAIR_PRIMARY, .corrupt_at = read};
        result = run(&wrong_read, &proposed_archive);
        assert(!result.io.accepted && wrong_read.calls == read);
    }
    first_failure_state(live);
    struct model wrong_role = {.live = live, .role = GPT_REPAIR_BACKUP};
    result = run(&wrong_role, &proposed_archive);
    assert(!result.io.accepted && !wrong_role.arms && !wrong_role.writes);
    first_failure_state(live);
    struct model lost_arm = {.live = live, .role = GPT_REPAIR_PRIMARY, .arm_fail = 1};
    result = run(&lost_arm, &proposed_archive);
    assert(!result.io.accepted && lost_arm.arms == 1 && lost_arm.closes == 1 && !lost_arm.writes);
    first_failure_state(live);
    struct model lost_close = {.live = live, .role = GPT_REPAIR_PRIMARY, .close_fail = 1};
    result = run(&lost_close, &proposed_archive);
    assert(!result.io.accepted && !result.io.grant_closed && !result.pair_restored);
    first_failure_state(live);
    struct gpt_repair_archive bad_digest = proposed_archive;
    bad_digest.backup_sha256[31] ^= 1;
    struct model bad_archive = {.live = live, .role = GPT_REPAIR_PRIMARY};
    result = run(&bad_archive, &bad_digest);
    assert(!result.io.accepted && !bad_archive.calls);
    memcpy(invalid, proposed, PAIR_BYTES);
    invalid[0] ^= 1;
    struct gpt_repair_archive different_pmbr = make_archive(invalid);
    result = run(&bad_archive, &different_pmbr);
    assert(!result.io.accepted && !bad_archive.calls);
    live[0] ^= 1;
    result = run(&bad_archive, &proposed_archive);
    assert(!result.io.accepted && !bad_archive.arms);
    first_failure_state(live);
    live[4096 + 300] = original[4096 + 300] ^ 1;
    struct model unknown_header = {.live = live, .role = GPT_REPAIR_PRIMARY};
    result = run(&unknown_header, &proposed_archive);
    assert(!result.io.accepted && !unknown_header.arms);
}

static void interrupted_restore(int widen_first)
{
    unsigned char live[PAIR_BYTES];
    const unsigned failures[] = {5, 9};
    for (unsigned i = 0; i < 2; i++) {
        memcpy(live, proposed, PAIR_BYTES);
        struct model model = {.live = live, .role = GPT_REPAIR_PRIMARY, .fail_at = failures[i]};
        struct gpt_rollback_result result = run(&model, &proposed_archive);
        assert(!result.io.accepted && result.io.grant_closed && model.calls == failures[i]);
        assert(memcmp(live, original, GPT_PRIMARY_BYTES) && memcmp(live, proposed, GPT_PRIMARY_BYTES));
        final_pair(live, GPT_REPAIR_PRIMARY);
    }
    first_failure_state(live);
    memset(live + PAIR_BYTES - 4096, 0, 4096);
    struct model no_survivor = {.live = live, .role = GPT_REPAIR_PRIMARY};
    struct gpt_rollback_result result = run(&no_survivor, &proposed_archive);
    assert(!result.io.accepted && !no_survivor.arms && no_survivor.calls == 4);

    if (!widen_first) {
        /* These widened headers have the proposed CRC, which does not
         * match the padded original entries. Neither copy is valid. */
        memcpy(live, original, PAIR_BYTES);
        memcpy(live + 4096, proposed + 4096, 4096);
        memcpy(live + PAIR_BYTES - 4096, proposed + PAIR_BYTES - 4096, 4096);
        struct model wrong_crc = {.live = live, .role = GPT_REPAIR_PRIMARY};
        result = run(&wrong_crc, &proposed_archive);
        assert(!result.io.accepted && !wrong_crc.arms && wrong_crc.calls == 4);
    }
}

int main(int argc, char **argv)
{
    const int widen_first = argc == 2 && !strcmp(argv[1], "--widen-first");
    assert(argc == 1 || widen_first);
    assert(fread(original, 1, PAIR_BYTES, stdin) == PAIR_BYTES);
    assert(fread(proposed, 1, PAIR_BYTES, stdin) == PAIR_BYTES && getchar() == EOF && !ferror(stdin));
    original_archive = make_archive(original);
    proposed_archive = make_archive(proposed);
    unsigned char live[PAIR_BYTES];
    first_failure_state(live);
    final_pair(live, GPT_REPAIR_PRIMARY);
    unsigned cases = interruption_matrix(widen_first);
    refusal_and_retirement();
    interrupted_restore(widen_first);
    printf("{\"interruption_states\":%u,\"passed\":true}\n", cases);
}
